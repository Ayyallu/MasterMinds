import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import 'exams.dart';
import 'staff.dart';

/// Results of an exam (US-89). Never kept on the phone.
typedef ReportRow = ({
  int attemptId,
  int attemptNo,
  String name,
  String? rollNumber,
  String status,
  int? marks,
  int? total,
  bool corrected,
  int leftApp,
});
typedef Absentee = ({String name, String? rollNumber});

class ExamReport {
  ExamReport.fromJson(Map<String, Object?> j)
    : title = j['exam_title']! as String,
      status = j['exam_status']! as String,
      published = j['results_published']! as bool,
      held = j['held']! as bool,
      completed = j['completed']! as int,
      expected = j['expected']! as int,
      showsIntegrity = j['integrity_visible'] as bool? ?? false,
      rows = [
        for (final r in (j['rows']! as List<Object?>).cast<Map<String, Object?>>())
          (
            attemptId: r['attempt_id']! as int,
            attemptNo: r['attempt_no'] as int? ?? 1,
            name: r['student_name'] as String? ?? '',
            rollNumber: r['register_number'] as String?,
            status: r['status']! as String,
            marks: r['awarded_marks'] as int?,
            total: r['total_marks'] as int?,
            corrected: r['corrected'] as bool? ?? false,
            leftApp: r['integrity_events'] as int? ?? 0,
          ),
      ],
      absentees = [
        for (final a in (j['absentees']! as List<Object?>).cast<Map<String, Object?>>())
          (name: a['student_name'] as String? ?? '', rollNumber: a['register_number'] as String?),
      ];

  final String title;
  final String status;
  final bool published;

  /// Whether the exam is over, so that who is missing was absent.
  final bool held;
  final int completed;
  final int expected;
  final bool showsIntegrity;
  final List<ReportRow> rows;
  final List<Absentee> absentees;

  /// In percent; null when nothing is scored.
  int? get average {
    final scored = [
      for (final r in rows)
        if (r.marks case final marks? when (r.total ?? 0) > 0) marks / r.total!,
    ];
    return scored.isEmpty ? null : (scored.reduce((a, b) => a + b) / scored.length * 100).round();
  }
}

final reportProvider = FutureProvider.autoDispose.family<ExamReport, ExamKey>(
  (ref, key) async =>
      readJson(await ref.read(sessionApiProvider).get('${examPath(key)}/report'), ExamReport.fromJson),
);

typedef AttemptKey = ({Staff staff, int attemptId});
typedef ScoreChange = ({
  bool byHand,
  int? before,
  int marks,
  int total,
  String? reason,
  String? by,
  DateTime at,
});
typedef ScoreHistory = ({String zone, List<ScoreChange> changes});

/// Newest first.
final scoreHistoryProvider = FutureProvider.autoDispose.family<ScoreHistory, AttemptKey>(
  (ref, key) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get('/institutions/${key.staff.collegeId}/attempts/${key.attemptId}/score-history'),
    (j) => (
      zone: j['time_zone']! as String,
      changes: [
        for (final e in (j['entries']! as List<Object?>).reversed.cast<Map<String, Object?>>())
          (
            byHand: e['kind'] == 'correction',
            before: e['previous_marks'] as int?,
            marks: e['awarded_marks']! as int,
            total: e['total_marks']! as int,
            reason: e['reason'] as String?,
            by: e['by_name'] as String?,
            at: readTime(e['at'])!,
          ),
      ],
    ),
  ),
);

typedef IntegrityEvent = ({bool left, DateTime at, int seconds, String device});
typedef IntegrityTimeline = ({
  DateTime started,
  DateTime? submitted,
  int leftCount,
  int leftSeconds,
  int devices,
  List<IntegrityEvent> events,
});

final integrityProvider = FutureProvider.autoDispose.family<IntegrityTimeline, AttemptKey>(
  (ref, key) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get('/institutions/${key.staff.collegeId}/attempts/${key.attemptId}/integrity'),
    (j) => (
      started: readTime(j['started_at'])!,
      submitted: readTime(j['submitted_at']),
      leftCount: j['left_tab_count']! as int,
      leftSeconds: j['left_tab_seconds']! as int,
      devices: j['devices']! as int,
      events: [
        for (final e in (j['events']! as List<Object?>).cast<Map<String, Object?>>())
          (
            left: e['kind'] == 'left_tab',
            at: readTime(e['at'])!,
            seconds: e['duration_seconds'] as int? ?? 0,
            device: [?e['ip'] as String?, ?e['user_agent'] as String?].join(' · '),
          ),
      ],
    ),
  ),
);
