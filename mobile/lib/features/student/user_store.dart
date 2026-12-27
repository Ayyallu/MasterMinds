import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../core/storage.dart';
import '../auth/models.dart';
import 'exam.dart';

typedef SavedExams = ({List<StudentExam> exams, DateTime loadedAt});

/// Everything the phone keeps about the signed-in person besides the tokens:
/// who they are and their last exam list, for opening the app offline. It
/// belongs to one person and is encrypted like the tokens (US-102).
///
/// It stays when a session ends by itself, and is deleted on sign-out or when
/// somebody else signs in.
abstract class UserStore {
  /// Answers that the server does not have yet. US-75 adds them here.
  Future<int> unsavedAnswers() async => 0;

  Future<String?> readText();
  Future<void> writeText(String text);
  Future<void> deleteText();

  int? _owner;
  Map<String, Object?> _data = {};

  /// [me] is signed in. Deletes what an earlier person left.
  Future<void> openFor(Me me, String collegeCode) async {
    final saved = await _load();
    _data = saved != null && saved['user'] == me.id && saved['college'] == collegeCode ? saved : {};
    _owner = me.id;
    _data.addAll({'user': me.id, 'college': collegeCode, 'me': me.toJson()});
    await _write(me.id);
  }

  /// Who was signed in last, for a start without a connection.
  Future<({Me me, String college})?> lastUser() async {
    final saved = await _load();
    if (saved == null) return null;
    try {
      return (me: Me.fromJson(saved['me']! as Map<String, Object?>), college: saved['college']! as String);
    } on Object {
      return null; // written by another version
    }
  }

  Future<void> saveExams(int userId, List<StudentExam> exams, DateTime loadedAt) async {
    if (_owner != userId) return; // signed out while the list was loading
    _data['exams'] = [for (final e in exams) e.toJson()];
    _data['loaded_at'] = loadedAt.toUtc().toIso8601String();
    await _write(userId);
  }

  SavedExams? savedExams(int userId) {
    if (_owner != userId || _data['exams'] == null) return null;
    try {
      return (
        exams: [
          for (final e in _data['exams']! as List<Object?>) StudentExam.fromJson(e! as Map<String, Object?>),
        ],
        loadedAt: DateTime.parse(_data['loaded_at']! as String),
      );
    } on Object {
      return null; // written by another version
    }
  }

  Future<void> delete() async {
    _owner = null;
    _data = {};
    await deleteText();
  }

  Future<void> _write(int userId) async {
    try {
      await writeText(jsonEncode(_data));
    } on Exception {
      await deleteText(); // it may be an earlier person's
    }
    if (_owner != userId) await deleteText(); // signed out while storing
  }

  Future<Map<String, Object?>?> _load() async {
    try {
      final text = await readText();
      return text == null ? null : jsonDecode(text) as Map<String, Object?>;
    } on Object {
      return null; // the phone's key store was reset
    }
  }
}

class SecureUserStore extends UserStore {
  static const _key = 'mm_user';
  final FlutterSecureStorage _storage = privateStorage;

  @override
  Future<String?> readText() => _storage.read(key: _key);

  @override
  Future<void> writeText(String text) => _storage.write(key: _key, value: text);

  @override
  Future<void> deleteText() async {
    try {
      await _storage.delete(key: _key);
    } on Exception {
      /* nothing readable is left to delete */
    }
  }
}
