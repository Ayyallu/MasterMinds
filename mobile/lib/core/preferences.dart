import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../features/auth/models.dart';
import '../features/auth/session.dart';
import 'api_client.dart';
import 'strings.dart';

typedef ScreenLanguage = ({String code, List<String> options});

/// The user's own choice when the college has it on, else the college's
/// default, else English (`effectiveLanguage` on the website).
String effectiveLanguage(String? choice, College college) {
  final on = college.languages.where(languageNames.containsKey);
  if (on.contains(choice)) return choice!;
  return on.contains(college.defaultLanguage) ? college.defaultLanguage : 'en';
}

final languageProvider = NotifierProvider<LanguageController, ScreenLanguage>(LanguageController.new);

class LanguageController extends Notifier<ScreenLanguage> {
  int _version = 0;

  @override
  ScreenLanguage build() {
    final saved = ref.read(settingsProvider).language;
    currentLanguage = languageNames.containsKey(saved) ? saved! : 'en';
    return (code: currentLanguage, options: const []);
  }

  void _set(String code, List<String> options) {
    _version++;
    currentLanguage = code;
    state = (code: code, options: options);
    unawaited(ref.read(settingsProvider).setLanguage(code));
  }

  static List<String> _options(College college) => [
    for (final code in languageNames.keys)
      if (college.languages.contains(code)) code,
  ];

  /// Before signing in: the college's default, unless this phone already uses
  /// one of its languages.
  void collegePicked(College college) =>
      _set(effectiveLanguage(ref.read(settingsProvider).language, college), _options(college));

  /// After signing in. Without a connection the language stays as it is.
  Future<void> signedIn(Me me, String? collegeCode) async {
    if (collegeCode == null) {
      // A platform account belongs to no college, so nothing limits its choice.
      return _set(
        languageNames.containsKey(me.language) ? me.language! : currentLanguage,
        languageNames.keys.toList(),
      );
    }
    final version = _version;
    try {
      final college = await ref.read(authRepositoryProvider).college(collegeCode);
      if (version == _version) _set(effectiveLanguage(me.language, college), _options(college));
    } on ApiException {
      /* applied the next time the app opens */
    }
  }

  /// Changes the screen at once and saves the choice on the account.
  Future<void> choose(String code) async {
    _set(code, state.options);
    await ref.read(sessionApiProvider).send('PUT', '/auth/me/language', body: {'language': code});
  }
}

/// Follows the phone until the user chooses.
final themeProvider = NotifierProvider<ThemeController, ThemeMode>(ThemeController.new);

class ThemeController extends Notifier<ThemeMode> {
  @override
  ThemeMode build() => ThemeMode.values.asNameMap()[ref.read(settingsProvider).theme] ?? ThemeMode.system;

  void choose(ThemeMode mode) {
    state = mode;
    unawaited(ref.read(settingsProvider).setTheme(mode == ThemeMode.system ? null : mode.name));
  }
}
