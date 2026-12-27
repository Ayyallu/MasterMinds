import 'dart:async';
import 'dart:convert';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';

import '../../core/storage.dart';
import '../auth/models.dart';
import '../exam/attempt.dart';
import 'exam.dart';

typedef SavedExams = ({List<StudentExam> exams, DateTime loadedAt});
typedef SavedAnswers = ({Map<int, Answer> answers, Set<int> unsent, Set<int> flags});

/// Everything the phone keeps about the signed-in person besides the tokens:
/// who they are, their last exam list, and the questions and answers of an
/// open attempt. It belongs to one person and is encrypted like the tokens
/// (US-102).
///
/// It stays when a session ends by itself, and is deleted on sign-out or when
/// somebody else signs in. Questions and answers go when the attempt ends.
abstract class UserStore {
  static const userPart = 'mm_user';
  static const attemptsPart = 'mm_attempts';
  static const answersPart = 'mm_answers';
  static const eventsPart = 'mm_events';
  static const formsPart = 'mm_forms';
  static const parts = [userPart, attemptsPart, answersPart, eventsPart, formsPart];

  Future<String?> readText(String part);
  Future<void> writeText(String part, String text);
  Future<void> deleteText(String part);

  int? _owner;

  /// The content of each part, as stored. Answers are in a part of their own
  /// because they are written at every tap.
  final Map<String, Map<String, Object?>> _data = {for (final part in parts) part: {}};

  /// Answers that arrived too late, found when the exam list was loaded.
  int lateAnswers = 0;

  /// [me] is signed in. Deletes what an earlier person left.
  Future<void> openFor(Me me, String? collegeCode) async {
    if (_owner != me.id) {
      final saved = {for (final part in parts) part: await _load(part)};
      // Each part names its owner; only this person's are kept.
      _owner = null;
      lateAnswers = 0;
      for (final part in parts) {
        final mine = saved[part]?['user'] == me.id;
        _data[part] = mine ? saved[part]! : {};
        if (!mine) await deleteText(part);
      }
      _owner = me.id;
      for (final part in parts.skip(1)) {
        if (_data[part]!.isNotEmpty) await _write(part);
      }
    }
    final user = _data[userPart]!;
    if (user['college'] != collegeCode) user.clear();
    user.addAll({'college': collegeCode, 'me': me.toJson()});
    await _write(userPart);
  }

  /// Who was signed in last, for a start without a connection.
  Future<({Me me, String college})?> lastUser() async {
    final saved = await _load(userPart);
    if (saved == null) return null;
    try {
      return (me: Me.fromJson(saved['me']! as Map<String, Object?>), college: saved['college']! as String);
    } on Object {
      return null; // written by another version
    }
  }

  // ------------------------------------------------------------- exam list

  Future<void> saveExams(Student student, List<StudentExam> exams, DateTime loadedAt) async {
    if (_owner != student.userId) return; // signed out while the list was loading
    _data[userPart]!.addAll({
      'exams': [for (final e in exams) e.toJson()],
      'exams_college': student.collegeId,
      'loaded_at': loadedAt.toUtc().toIso8601String(),
    });
    await _write(userPart);
  }

  SavedExams? savedExams(Student student) {
    final user = _data[userPart]!;
    if (_owner != student.userId || user['exams'] == null) return null;
    // A list that arrived after the student had switched college.
    if (user['exams_college'] != student.collegeId) return null;
    try {
      return (
        exams: [
          for (final e in user['exams']! as List<Object?>)
            _withOpenAttempt(StudentExam.fromJson(e! as Map<String, Object?>)),
        ],
        loadedAt: DateTime.parse(user['loaded_at']! as String),
      );
    } on Object {
      return null; // written by another version
    }
  }

  /// An attempt started after the list was loaded can be resumed offline too.
  StudentExam _withOpenAttempt(StudentExam exam) {
    for (final id in _data[attemptsPart]!.keys.map(int.tryParse).nonNulls) {
      final attempt = _attempt(id);
      if (attempt?.examId == exam.id && exam.attempts.every((a) => a.id != id)) {
        return exam.withAttempt(ExamAttempt(id: id, number: attempt!.number, status: 'in_progress'));
      }
    }
    return exam;
  }

  /// Deletes attempts that ended while the app was closed, and counts their
  /// answers that the server never got.
  void settle(int userId, List<StudentExam> exams) {
    if (_owner != userId) return;
    for (final attempt in exams.expand((e) => e.attempts)) {
      if (attempt.isOpen) continue;
      final saved = answers(userId, attempt.id);
      lateAnswers += saved?.unsent.where((id) => saved.answers[id]?.isComplete ?? false).length ?? 0;
      removeAttempt(userId, attempt.id);
    }
  }

  // ---------------------------------------------------------- open attempts

  Attempt? attempt(int userId, int id) => _owner == userId ? _attempt(id) : null;

  Attempt? _attempt(int id) {
    try {
      return Attempt.fromJson(_saved(id)!['attempt']! as Map<String, Object?>);
    } on Object {
      return null;
    }
  }

  Map<String, Object?>? _saved(int id) => _data[attemptsPart]!['$id'] as Map<String, Object?>?;

  bool hasAttempt(int userId, int id) => _owner == userId && _saved(id) != null;

  /// By this phone's clock.
  DateTime? attemptSavedAt(int userId, int id) =>
      _owner == userId ? DateTime.tryParse(_saved(id)?['saved_at'] as String? ?? '') : null;

  void saveAttempt(int userId, Attempt attempt, DateTime now) {
    if (_owner != userId) return;
    _data[attemptsPart]!['${attempt.id}'] = {
      'attempt': attempt.toJson(),
      'saved_at': now.toUtc().toIso8601String(),
    };
    unawaited(_write(attemptsPart));
  }

  SavedAnswers? answers(int userId, int attemptId) {
    if (_owner != userId) return null;
    try {
      final j = _data[answersPart]!['$attemptId']! as Map<String, Object?>;
      return (
        answers: {
          for (final MapEntry(:key, :value) in (j['answers']! as Map<String, Object?>).entries)
            int.parse(key): Answer.fromJson(value! as Map<String, Object?>),
        },
        unsent: (j['unsent']! as List<Object?>).cast<int>().toSet(),
        flags: (j['flags']! as List<Object?>).cast<int>().toSet(),
      );
    } on Object {
      return null;
    }
  }

  void saveAnswers(int userId, int attemptId, SavedAnswers saved) {
    if (_owner != userId) return;
    _data[answersPart]!['$attemptId'] = {
      'answers': {for (final e in saved.answers.entries) '${e.key}': e.value.toJson()},
      'unsent': saved.unsent.toList(),
      'flags': saved.flags.toList(),
    };
    unawaited(_write(answersPart));
  }

  /// Answers that the server does not have yet.
  Future<int> unsavedAnswers() async => _owner == null
      ? 0
      : _data[answersPart]!.keys
            .map(int.tryParse)
            .nonNulls
            .fold<int>(0, (n, id) => n + (answers(_owner!, id)?.unsent.length ?? 0));

  void removeAttempt(int userId, int id) {
    if (_owner != userId) return;
    for (final part in [attemptsPart, answersPart]) {
      if (_data[part]!.remove('$id') != null) unawaited(_write(part));
    }
  }

  // ------------------------------------------------- leaving the app (US-77)

  List<int> attemptsWithEvents(int userId) =>
      _owner == userId ? _data[eventsPart]!.keys.map(int.tryParse).nonNulls.toList() : const [];

  List<Map<String, Object?>> events(int userId, int attemptId) =>
      _owner == userId && _data[eventsPart]!['$attemptId'] is List
      ? (_data[eventsPart]!['$attemptId']! as List<Object?>).whereType<Map<String, Object?>>().toList()
      : [];

  void saveEvents(int userId, int attemptId, List<Map<String, Object?>> events) {
    if (_owner != userId) return;
    events.isEmpty ? _data[eventsPart]!.remove('$attemptId') : _data[eventsPart]!['$attemptId'] = events;
    unawaited(_write(eventsPart));
  }

  // ------------------------------------------------ half-filled forms (US-84)

  /// What a person typed and has not saved yet, so that it is still there when
  /// the phone closed the app. Never for forms with answer keys or passwords.
  Map<String, Object?>? form(int userId, String name) =>
      _owner == userId ? _data[formsPart]![name] as Map<String, Object?>? : null;

  void saveForm(int userId, String name, Map<String, Object?>? entries) {
    if (_owner != userId) return;
    entries == null ? _data[formsPart]!.remove(name) : _data[formsPart]![name] = entries;
    unawaited(_write(formsPart));
  }

  // ---------------------------------------------------------------- storage

  Future<void> delete() async {
    _owner = null;
    lateAnswers = 0;
    for (final part in parts) {
      _data[part] = {};
      await deleteText(part);
    }
  }

  final Set<String> _writing = {};
  final Set<String> _again = {};

  /// One write at a time for each part; the last content wins.
  Future<void> _write(String part) async {
    if (!_writing.add(part)) {
      _again.add(part);
      return;
    }
    try {
      for (var more = true; more;) {
        _again.remove(part);
        final owner = _owner;
        if (owner == null) return await deleteText(part); // signed out meanwhile
        try {
          await writeText(part, jsonEncode({..._data[part]!, 'user': owner}));
        } on Exception {
          await deleteText(part); // it may be old, or an earlier person's
        }
        more = _again.contains(part) || _owner != owner;
      }
    } finally {
      _writing.remove(part);
    }
  }

  Future<Map<String, Object?>?> _load(String part) async {
    try {
      final text = await readText(part);
      return text == null ? null : jsonDecode(text) as Map<String, Object?>;
    } on Object {
      return null; // the phone's key store was reset
    }
  }
}

class SecureUserStore extends UserStore {
  final FlutterSecureStorage _storage = privateStorage;

  @override
  Future<String?> readText(String part) => _storage.read(key: part);

  @override
  Future<void> writeText(String part, String text) => _storage.write(key: part, value: text);

  @override
  Future<void> deleteText(String part) async {
    try {
      await _storage.delete(key: part);
    } on Exception {
      /* nothing readable is left to delete */
    }
  }
}
