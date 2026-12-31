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
  int needsMarking,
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
      hasWritten = j['has_descriptive'] as bool? ?? false,
      needsMarking = j['needs_marking'] as int? ?? 0,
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
            needsMarking: r['needs_marking'] as int? ?? 0,
          ),
      ],
      absentees = [
        for (final a in (j['absentees']! as List<Object?>).cast<Map<String, Object?>>())
          (name: a['student_name'] as String? ?? '', rollNumber: a['register_number'] as String?),
      ],
      sheet = switch (j['marksheet']) {
        final Map<String, Object?> sheet => MarkSheet.fromJson(sheet),
        _ => null,
      };

  final String title;
  final String status;
  final bool published;

  /// Whether the exam is over, so that who is missing was absent.
  final bool held;
  final int completed;
  final int expected;
  final bool showsIntegrity;

  /// US-11: the paper has short-answer or essay questions, and how many of
  /// their answers still need a mark (marked on the website).
  final bool hasWritten;
  final int needsMarking;
  final List<ReportRow> rows;
  final List<Absentee> absentees;
  final MarkSheet? sheet;

  /// In percent; null when nothing is scored.
  int? get average {
    final scored = [
      for (final r in rows)
        if (r.marks case final marks? when (r.total ?? 0) > 0) marks / r.total!,
    ];
    return scored.isEmpty ? null : (scored.reduce((a, b) => a + b) / scored.length * 100).round();
  }
}

typedef MarkLine = ({String name, String? rollNumber, int? marks, String status});

/// One line per student, as handed in on paper (US-90).
class MarkSheet {
  MarkSheet.fromJson(Map<String, Object?> j)
    : college = j['college_name'] as String? ?? '',
      course = [?j['course_code'] as String?, ?j['course_name'] as String?].join(' '),
      offering = j['offering_name'] as String?,
      examType = j['exam_type'] as String?,
      start = readTime(j['start_at']),
      zone = j['time_zone'] as String?,
      total = j['total_marks'] as int?,
      lines = [
        for (final r in (j['rows']! as List<Object?>).cast<Map<String, Object?>>())
          (
            name: r['student_name'] as String? ?? '',
            rollNumber: r['register_number'] as String?,
            marks: r['awarded_marks'] as int?,
            status: r['status']! as String,
          ),
      ];

  final String college;
  final String course;
  final String? offering;
  final String? examType;
  final DateTime? start;
  final String? zone;
  final int? total;
  final List<MarkLine> lines;
}

typedef Attainment = ({
  String? name,
  String? about,
  int questions,
  num? average,
  int reached,
  int students,
  num? percent,
});
typedef AnalysedOption = ({String text, bool correct, int chosen, num percent});
typedef AnalysedQuestion = ({
  int number,
  String text,
  String? outcome,
  String? bloom,
  int students,
  int correct,
  int blank,
  num? facility,
  num? discrimination,
  List<String> flags,
  List<AnalysedOption> options,
});
typedef Analysis = ({
  int students,
  num target,
  num? average,
  bool hasDiscrimination,
  int discriminationFrom,
  List<AnalysedQuestion> questions,
  List<Attainment> outcomes,
  List<Attainment> bloom,
  List<Attainment> topics,
});

/// Only for staff: it shows the right answers.
final analysisProvider = FutureProvider.autoDispose.family<Analysis, ({ExamKey exam, int target})>((
  ref,
  key,
) async {
  Iterable<Map<String, Object?>> rows(Object? list) => (list! as List<Object?>).cast();
  Attainment attainment(Map<String, Object?> r) => (
    name: (r['code'] ?? r['level'] ?? r['topic']) as String?,
    about: r['description'] as String?,
    questions: r['questions']! as int,
    average: r['average_percent'] as num?,
    reached: r['students_at_target']! as int,
    students: r['students']! as int,
    percent: r['attainment_percent'] as num?,
  );
  return readJson(
    await ref
        .read(sessionApiProvider)
        .get('${examPath(key.exam)}/analysis', query: {'target': '${key.target}'}),
    (j) => (
      students: j['students']! as int,
      target: j['target_percent']! as num,
      average: j['average_percent'] as num?,
      hasDiscrimination: j['discrimination_available']! as bool,
      discriminationFrom: j['min_students_for_discrimination']! as int,
      questions: [
        for (final q in rows(j['items']))
          (
            number: q['no']! as int,
            text: q['text']! as String,
            outcome: q['co_code'] as String?,
            bloom: q['bloom_level'] as String?,
            students: q['students']! as int,
            correct: q['correct']! as int,
            blank: q['omitted']! as int,
            facility: q['facility'] as num?,
            discrimination: q['discrimination'] as num?,
            flags: [...(q['flags']! as List<Object?>).cast<String>()],
            options: [
              for (final o in rows(q['options']))
                (
                  text: o['text']! as String,
                  correct: o['is_correct']! as bool,
                  chosen: o['chosen']! as int,
                  percent: o['percent']! as num,
                ),
            ],
          ),
      ],
      outcomes: [for (final r in rows(j['by_co'])) attainment(r)],
      bloom: [for (final r in rows(j['by_bloom'])) attainment(r)],
      // US-10; an older server does not send them.
      topics: [for (final r in rows(j['by_topic'] ?? const <Object?>[])) attainment(r)],
    ),
  );
});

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
