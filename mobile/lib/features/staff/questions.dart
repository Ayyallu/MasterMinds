import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import '../exam/question_image.dart';
import 'staff.dart';

/// The question bank with its answers (US-86). Never kept on the phone.
typedef QuestionOption = ({int id, String text, bool correct, QuestionImageRef? image});

class Question {
  Question.fromJson(Map<String, Object?> j)
    : id = j['question_id']! as int,
      versionId = j['version_id']! as int,
      version = j['version_no']! as int,
      type = j['type']! as String,
      text = j['text']! as String,
      explanation = j['explanation'] as String?,
      difficulty = j['difficulty'] as String?,
      marks = j['marks'] as num? ?? 1,
      status = j['status']! as String,
      bloom = j['bloom_level'] as String?,
      outcomeId = j['co_id'] as int?,
      outcome = j['co_code'] as String?,
      courseId = j['course_id'] as int?,
      source = j['source_section'] as String?,
      reviewNote = j['review_note'] as String?,
      answer = j['numerical_answer'] as String?,
      tolerance = j['numerical_tolerance'] as String?,
      modelAnswer = j['model_answer'] as String?,
      subject = j['subject'] as String?,
      grade = j['grade'] as String?,
      topics = [...(j['topics'] as List<Object?>? ?? const []).cast<String>()],
      byAi = j['ai_generated'] as bool? ?? false,
      canReview = j['can_review'] as bool? ?? false,
      retired = j['retired'] as bool? ?? false,
      practice = j['allowed_in_practice'] as bool? ?? false,
      image = QuestionImageRef.fromJson(j['image']),
      options = [
        for (final o in (j['options'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
          (
            id: o['id']! as int,
            text: o['text']! as String,
            correct: o['is_correct'] as bool? ?? false,
            image: QuestionImageRef.fromJson(o['image']),
          ),
      ];

  final int id;
  final int versionId;
  final int version;
  final String type;
  final String text;
  final String? explanation;
  final String? difficulty;
  final num marks;
  final String status;
  final String? bloom;
  final int? outcomeId;
  final String? outcome;
  final int? courseId;
  final String? source;
  final String? reviewNote;
  final String? answer;
  final String? tolerance;

  /// US-11: of a short-answer or essay question; staff only.
  final String? modelAnswer;
  final String? subject;
  final String? grade;
  final List<String> topics;
  final bool byAi;
  final bool canReview;
  final bool retired;

  /// US-106: the question may be used in practice tests.
  final bool practice;

  /// US-12: an image shown with the question.
  final QuestionImageRef? image;
  final List<QuestionOption> options;
}

typedef QuestionFilter = ({
  String? status,
  String? type,
  String? difficulty,
  String? bloom,
  int? courseId,
  int? outcomeId,
  String topic,
  bool retired,
  bool mine,

  /// Only the questions of one AI request.
  int? jobId,

  /// Only this question, all its versions (US-129).
  int? questionId,
});

final questionsProvider = FutureProvider.autoDispose
    .family<List<Question>, ({Staff staff, QuestionFilter filter})>(
      (ref, key) async => readJsonList(
        await ref
            .read(sessionApiProvider)
            .post(
              '/institutions/${key.staff.collegeId}/questions/search',
              body: {
                'status': ?key.filter.status,
                'type': ?key.filter.type,
                'difficulty': ?key.filter.difficulty,
                'bloom_level': ?key.filter.bloom,
                'course_id': ?key.filter.courseId,
                'co_id': ?key.filter.outcomeId,
                if (key.filter.topic.isNotEmpty) 'topic': key.filter.topic,
                if (key.filter.retired) 'retired': true,
                if (key.filter.mine) 'mine': true,
                'job_id': ?key.filter.jobId,
                'question_id': ?key.filter.questionId,
              },
            ),
        Question.fromJson,
      ),
    );

typedef Offering = ({
  int id,
  String name,
  int courseId,
  String course,
  String details,
  int students,
  bool isElective,
  bool isOld,
});

/// The course offerings this person sees: faculty only those they teach.
final offeringsProvider = FutureProvider.autoDispose.family<List<Offering>, Staff>(
  (ref, staff) async => readJsonList(
    await ref.read(sessionApiProvider).get('/institutions/${staff.collegeId}/offerings'),
    (j) => (
      id: j['id']! as int,
      name: j['name'] as String? ?? '',
      courseId: j['course_id']! as int,
      course: [?j['course_code'] as String?, ?j['course_name'] as String?].join(' '),
      details: [
        ?j['term_name'] as String?,
        for (final s in j['sections'] as List<Object?>? ?? const [])
          (s! as Map<String, Object?>)['label']! as String,
      ].join(' · '),
      students: j['registered_count'] as int? ?? 0,
      isElective: j['registration_mode'] == 'selected',
      isOld: j['is_legacy'] as bool? ?? false,
    ),
  ),
);

/// The courses of those offerings.
final coursesProvider = FutureProvider.autoDispose.family<List<(int, String)>, Staff>((ref, staff) async {
  final rows = await ref.watch(offeringsProvider(staff).future);
  return {for (final o in rows) o.courseId: (o.courseId, o.course)}.values.toList()
    ..sort((a, b) => a.$2.compareTo(b.$2));
});

typedef Outcome = ({int id, String code, String description, int questions});
typedef CourseKey = ({Staff staff, int courseId});
typedef OutcomeList = ({bool canManage, List<Outcome> outcomes});

String coursePath(CourseKey key) => '/institutions/${key.staff.collegeId}/courses/${key.courseId}';

final outcomeListProvider = FutureProvider.autoDispose.family<OutcomeList, CourseKey>(
  (ref, key) async => readJson(
    await ref.read(sessionApiProvider).get('${coursePath(key)}/outcomes'),
    (j) => (
      canManage: j['can_manage'] as bool? ?? false,
      outcomes: [
        for (final o in (j['outcomes']! as List<Object?>).cast<Map<String, Object?>>())
          (
            id: o['id']! as int,
            code: o['code']! as String,
            description: o['description']! as String,
            questions: o['question_count'] as int? ?? 0,
          ),
      ],
    ),
  ),
);

final outcomesProvider = FutureProvider.autoDispose.family<List<Outcome>, CourseKey>(
  (ref, key) async => (await ref.watch(outcomeListProvider(key).future)).outcomes,
);
