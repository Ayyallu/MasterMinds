import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../exam/leave_log.dart';
import 'exam.dart';

/// Whose list it is: one person's list can never be shown to another.
typedef Student = ({int userId, int collegeId});

class ExamList {
  const ExamList(this.exams, this.loadedAt, {this.offline = false});
  final List<StudentExam> exams;
  final DateTime loadedAt;

  /// The last list from this phone, because the server is out of reach.
  final bool offline;
}

final examsProvider = FutureProvider.autoDispose.family<ExamList, Student>((ref, student) async {
  final store = ref.read(userStoreProvider);
  try {
    final all = StudentExam.parseList(await ref.read(sessionApiProvider).get('/student/exams'));
    final exams = all.where((e) => e.collegeId == student.collegeId).toList();
    final now = DateTime.now();
    store.settle(student.userId, all);
    unawaited(ref.read(leaveLogProvider).sendAll(student.userId));
    await store.saveExams(student.userId, exams, now);
    return ExamList(exams, now);
  } on SessionEnded {
    rethrow;
  } on ApiException catch (e) {
    final saved = e.isTemporary ? store.savedExams(student.userId) : null;
    if (saved == null) rethrow;
    return ExamList(saved.exams, saved.loadedAt, offline: true);
  }
});
