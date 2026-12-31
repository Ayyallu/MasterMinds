import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import 'staff.dart';

/// One exam with its settings (US-83). Never kept on the phone.
typedef ExamKey = ({Staff staff, int id});
typedef QuestionRule = ({
  int count,
  String? type,
  String? difficulty,
  String? bloom,
  String? outcome,
  String? topic,
  int? topicId,
  int? outcomeId,
});

typedef ExamTopic = ({String name, int questions});

/// US-15: the topics of the approved questions that an exam of this offering
/// may use. Empty when the server cannot say: a rule works without one.
final examTopicsProvider = FutureProvider.autoDispose
    .family<List<ExamTopic>, ({Staff staff, int offeringId, bool practice})>((ref, key) async {
      try {
        return readJsonList(
          await ref
              .read(sessionApiProvider)
              .get(
                '/institutions/${key.staff.collegeId}/exams/topics',
                query: {'course_offering_id': '${key.offeringId}', 'practice': '${key.practice}'},
              ),
          (j) => (name: j['name']! as String, questions: j['questions']! as int),
        );
      } on ApiException {
        return const [];
      }
    });

class ExamDetail extends StaffExam {
  ExamDetail.fromJson(this.json)
    : super(
        id: json['id']! as int,
        title: json['title']! as String,
        status: json['status']! as String,
        offering: json['offering_name'] as String? ?? json['class_group_name'] as String?,
        type: json['exam_type'] as String?,
        startAt: readTime(json['start_at']),
        endAt: readTime(json['end_at']),
        offeringId: json['course_offering_id'] as int?,
        originalId: json['original_exam_id'] as int?,
        totalMarks: json['total_marks'] as int?,
      );

  final Map<String, Object?> json;

  late final int? departmentId = json['department_id'] as int?;
  late final num? weightage = json['weightage'] as num?;

  /// US-108: a supplementary exam's original, pass mark and students it reaches.
  late final String? originalTitle = json['original_exam_title'] as String?;
  late final num? passMark = json['pass_mark'] as num?;

  /// US-130: only for a skill test.
  late final String? skill = json['skill_name'] as String?;
  late final int? passPercent = json['pass_percent'] as int?;
  late final int? reaches = json['audience_count'] as int?;
  late final int questions = json['num_questions']! as int;
  late final int minutes = json['duration_minutes']! as int;
  late final int attempts = json['attempt_limit']! as int;
  late final int lateEntry = json['late_entry_minutes'] as int? ?? 0;
  late final bool negativeMarking = json['negative_marking'] as bool? ?? false;
  late final bool randomize = json['randomize']! as bool;
  late final bool releasedAfterClose = json['result_release_rule'] == 'after_close';
  late final String zone = json['timezone']! as String;
  late final String? sentBackBecause = json['rejection_reason'] as String?;
  late final List<QuestionRule> rules = [
    for (final r in (json['distribution'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
      (
        count: r['count']! as int,
        type: r['type'] as String?,
        difficulty: r['difficulty'] as String?,
        bloom: r['bloom_level'] as String?,
        outcome: r['co_code'] as String?,
        topic: r['topic'] as String?,
        topicId: r['topic_id'] as int?,
        outcomeId: r['co_id'] as int?,
      ),
  ];

  /// US-115: how many questions were chosen by hand, on the website.
  late final int chosen = (json['chosen_question_ids'] as List<Object?>? ?? const []).length;

  static ExamDetail parse(Object? json) => readJson(json, (j) {
    final exam = ExamDetail.fromJson(j);
    // Reads every value now, so that a wrong shape is an error here.
    [
      exam.departmentId,
      exam.weightage,
      exam.originalTitle,
      exam.passMark,
      exam.skill,
      exam.passPercent,
      exam.reaches,
      exam.questions,
      exam.minutes,
      exam.attempts,
      exam.lateEntry, //
      exam.negativeMarking, exam.randomize, exam.zone, exam.sentBackBecause, exam.rules, exam.chosen,
    ].length;
    return exam;
  });
}

String examPath(ExamKey key) => '/institutions/${key.staff.collegeId}/exams/${key.id}';

final examDetailProvider = FutureProvider.autoDispose.family<ExamDetail, ExamKey>(
  (ref, key) async => ExamDetail.parse(await ref.read(sessionApiProvider).get(examPath(key))),
);

typedef CoverageRow = ({
  String? code,
  String? level,
  String? description,
  int questions,
  num marks,
  num percent,
});
typedef Coverage = ({num marks, List<CoverageRow> outcomes, List<CoverageRow> bloom});
typedef PreviewQuestion = ({
  int id,
  String text,
  String type,
  String? difficulty,
  num marks,
  String? bloom,
  String? outcome,
  List<String> options,
});
typedef ExamPreview = ({Coverage coverage, List<PreviewQuestion> questions});

/// The chosen questions as students see them: the server sends no keys.
final examPreviewProvider = FutureProvider.autoDispose.family<ExamPreview, ExamKey>((ref, key) async {
  final api = ref.read(sessionApiProvider);
  final (questions, coverage) = await (
    api.get('${examPath(key)}/preview'),
    api.get('${examPath(key)}/coverage'),
  ).wait;
  CoverageRow row(Object? value) {
    final j = value! as Map<String, Object?>;
    return (
      code: j['code'] as String?,
      level: j['level'] as String?,
      description: j['description'] as String?,
      questions: j['questions']! as int,
      marks: j['marks']! as num,
      percent: j['percent']! as num,
    );
  }

  return (
    coverage: readJson(
      coverage,
      (j) => (
        marks: j['total_marks']! as num,
        outcomes: [for (final r in j['by_co']! as List<Object?>) row(r)],
        bloom: [for (final r in j['by_bloom']! as List<Object?>) row(r)],
      ),
    ),
    questions: readJsonList(
      questions,
      (j) => (
        id: j['version_id']! as int,
        text: j['text']! as String,
        type: j['type']! as String,
        difficulty: j['difficulty'] as String?,
        marks: j['marks'] as num? ?? 1,
        bloom: j['bloom_level'] as String?,
        outcome: j['co_code'] as String?,
        options: [
          for (final o in j['options'] as List<Object?>? ?? const [])
            (o! as Map<String, Object?>)['text']! as String,
        ],
      ),
    ),
  );
});
