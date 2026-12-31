import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../features/auth/models.dart';

/// The Keychain or Keystore. Nothing in it is copied to another phone or into
/// a backup.
const privateStorage = FlutterSecureStorage(
  iOptions: IOSOptions(accessibility: KeychainAccessibility.first_unlock_this_device),
);

/// Access and refresh token, only ever in the Keychain or Keystore.
abstract interface class TokenStore {
  Future<Tokens?> read();
  Future<void> write(Tokens tokens);
  Future<void> clear();
}

class SecureTokenStore implements TokenStore {
  const SecureTokenStore([this._storage = privateStorage]);

  static const _key = 'mm_tokens';
  final FlutterSecureStorage _storage;

  @override
  Future<Tokens?> read() async {
    try {
      final raw = await _storage.read(key: _key);
      if (raw == null) return null;
      if (jsonDecode(raw) case {'access': final String access, 'refresh': final String? refresh}) {
        return Tokens(access: access, refresh: refresh);
      }
    } on Exception {
      // The phone's key store was reset: the tokens are gone, sign in again.
    }
    await clear();
    return null;
  }

  @override
  Future<void> write(Tokens tokens) =>
      _storage.write(key: _key, value: jsonEncode({'access': tokens.access, 'refresh': tokens.refresh}));

  @override
  Future<void> clear() async {
    try {
      await _storage.delete(key: _key);
    } on Exception {
      /* nothing readable is left to delete */
    }
  }
}

/// Small settings that are not secret.
abstract interface class LocalSettings {
  College? get lastCollege;
  Future<void> setLastCollege(College? college);

  String? get language;
  Future<void> setLanguage(String code);

  /// `light` or `dark`; null follows the phone.
  String? get theme;
  Future<void> setTheme(String? theme);

  /// Who chose exam reminders on this phone (US-79).
  int? get remindersFor;
  Future<void> setRemindersFor(int? userId);

  /// Who gets which messages on this phone, as JSON (US-104).
  String? get messages;
  Future<void> setMessages(String json);

  /// Who agreed to send questions to which AI company (US-80).
  String? get chatConsent;
  Future<void> setChatConsent(String consent);

  /// The demo exam and the own calendar of one person, as JSON (US-127).
  String? get studyNotes;
  Future<void> setStudyNotes(String json);

  /// True once per installation. iOS keeps Keychain items when an app is
  /// deleted, so a new installation must remove an old session.
  Future<bool> takeFirstRun();
}

class PrefsLocalSettings implements LocalSettings {
  const PrefsLocalSettings(this._prefs);

  static const _college = 'mm_last_college';
  static const _installed = 'mm_installed';
  static const _language = 'mm_lang';
  static const _theme = 'mm_theme';
  static const _reminders = 'mm_reminders';
  static const _messages = 'mm_messages';
  static const _chatConsent = 'mm_chat_consent';
  static const _studyNotes = 'mm_study_notes';
  final SharedPreferencesWithCache _prefs;

  static Future<PrefsLocalSettings> open() async => PrefsLocalSettings(
    await SharedPreferencesWithCache.create(
      cacheOptions: const SharedPreferencesWithCacheOptions(
        allowList: {
          _college,
          _installed,
          _language,
          _theme,
          _reminders,
          _messages,
          _chatConsent,
          _studyNotes,
        },
      ),
    ),
  );

  @override
  College? get lastCollege {
    final raw = _prefs.getString(_college);
    if (raw == null) return null;
    try {
      return College.fromJson(jsonDecode(raw) as Map<String, Object?>);
    } on Object {
      return null; // written by another version
    }
  }

  @override
  Future<void> setLastCollege(College? college) =>
      college == null ? _prefs.remove(_college) : _prefs.setString(_college, jsonEncode(college.toJson()));

  @override
  String? get language => _prefs.getString(_language);

  @override
  Future<void> setLanguage(String code) => _prefs.setString(_language, code);

  @override
  String? get theme => _prefs.getString(_theme);

  @override
  Future<void> setTheme(String? theme) =>
      theme == null ? _prefs.remove(_theme) : _prefs.setString(_theme, theme);

  @override
  int? get remindersFor => _prefs.getInt(_reminders);

  @override
  Future<void> setRemindersFor(int? userId) =>
      userId == null ? _prefs.remove(_reminders) : _prefs.setInt(_reminders, userId);

  @override
  String? get messages => _prefs.getString(_messages);

  @override
  Future<void> setMessages(String json) => _prefs.setString(_messages, json);

  @override
  String? get chatConsent => _prefs.getString(_chatConsent);

  @override
  Future<void> setChatConsent(String consent) => _prefs.setString(_chatConsent, consent);

  @override
  String? get studyNotes => _prefs.getString(_studyNotes);

  @override
  Future<void> setStudyNotes(String json) => _prefs.setString(_studyNotes, json);

  @override
  Future<bool> takeFirstRun() async {
    if (_prefs.getBool(_installed) ?? false) return false;
    await _prefs.setBool(_installed, true);
    return true;
  }
}
