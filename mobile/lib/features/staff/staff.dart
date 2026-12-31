import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';

/// What the staff screens load (US-82). Nothing of it is kept on the phone.

/// One person in one college, so that nobody sees another's numbers.
typedef Staff = ({int userId, int collegeId});

extension StaffOf on SignedInStaff {
  Staff get staff => (userId: me.id, collegeId: college.id);
}

class StaffExam {
  const StaffExam({
    required this.id,
    required this.title,
    required this.status,
    this.offering,
    this.type,
    this.startAt,
    this.endAt,
    this.offeringId,
    this.originalId,
    this.totalMarks,
  });
  final int id;
  final String title;
  final String status;
  final String? offering;
  final String? type;
  final DateTime? startAt;
  final DateTime? endAt;
  final int? offeringId;

  /// US-108: the exam a supplementary exam is for.
  final int? originalId;

  /// Fixed when the exam is approved.
  final int? totalMarks;

  factory StaffExam.fromJson(Map<String, Object?> j) => StaffExam(
    id: j['id']! as int,
    title: j['title']! as String,
    status: j['status']! as String,
    offering: j['offering_name'] as String? ?? j['class_group_name'] as String?,
    type: j['exam_type'] as String?,
    startAt: readTime(j['start_at']),
    endAt: readTime(j['end_at']),
    offeringId: j['course_offering_id'] as int?,
    originalId: j['original_exam_id'] as int?,
    totalMarks: j['total_marks'] as int?,
  );
}

DateTime? readTime(Object? value) => value is String ? DateTime.tryParse(value) : null;

typedef TaughtCourse = ({String title, String details, int students});
typedef AiUse = ({int jobs, int questions, String spent, int unpriced});
typedef AiBudget = ({String spent, String budget, int percent, bool warning, bool usedUp});

class Dashboard {
  const Dashboard({
    required this.isHod,
    required this.counts,
    required this.toDecide,
    required this.live,
    required this.upcoming,
    required this.questionsInReview,
    required this.courses,
    required this.aiUse,
    this.questionsToReview = 0,
    this.aiFinished = 0,
    this.studentsWaiting,
    this.aiBudget,
  });

  final bool isHod;
  final Map<String, int> counts;

  /// Exams this person may approve or send back.
  final List<StaffExam> toDecide;
  final List<StaffExam> live;
  final List<StaffExam> upcoming;
  final int questionsInReview;

  /// Of a Head of Department: questions they may approve or send back.
  final int questionsToReview;

  /// This person's AI requests that ended since they last looked.
  final int aiFinished;
  final List<TaughtCourse> courses;
  final AiUse aiUse;

  /// For College Admins only.
  final int? studentsWaiting;
  final AiBudget? aiBudget;

  static Dashboard parse(Object? json) => readJson(json, (j) {
    List<StaffExam> exams(String key) => [
      for (final e in j[key]! as List<Object?>) StaffExam.fromJson(e! as Map<String, Object?>),
    ];
    final ai = j['ai_usage']! as Map<String, Object?>;
    final budget = j['ai_budget'] as Map<String, Object?>?;
    return Dashboard(
      isHod: j['is_hod']! as bool,
      counts: (j['exams_by_status']! as Map<String, Object?>).cast<String, int>(),
      toDecide: exams('to_decide'),
      live: exams('live_exams'),
      upcoming: exams('upcoming_exams'),
      questionsInReview: j['questions_in_review']! as int,
      questionsToReview: j['questions_to_review'] as int? ?? 0,
      aiFinished: j['ai_finished'] as int? ?? 0,
      courses: [
        for (final c in (j['offerings']! as List<Object?>).cast<Map<String, Object?>>())
          (
            title: c['course_code'] == null
                ? c['name']! as String
                : '${c['course_code']} ${c['course_name'] ?? ''}',
            details: [?c['term_name'], c['name']].join(' · '),
            students: c['students']! as int,
          ),
      ],
      aiUse: (
        jobs: ai['jobs']! as int,
        questions: ai['questions']! as int,
        spent: ai['spent_inr']! as String,
        unpriced: ai['unpriced_jobs']! as int,
      ),
      studentsWaiting: j['pending_registrations'] as int?,
      aiBudget: budget == null
          ? null
          : (
              spent: '${budget['spent_inr']}',
              budget: '${budget['effective_budget_inr']}',
              percent: (budget['percent_used']! as num).round(),
              warning: budget['warning']! as bool,
              usedUp: budget['used_up']! as bool,
            ),
    );
  });
}

final dashboardProvider = FutureProvider.autoDispose.family<Dashboard, Staff>(
  (ref, staff) async =>
      Dashboard.parse(await ref.read(sessionApiProvider).get('/institutions/${staff.collegeId}/dashboard')),
);

/// Every row of a list that the server gives out in pages, at most 200 at a
/// time (US-24). A server from before that answers with the whole list.
Future<List<T>> getAll<T>(
  SessionApi api,
  String path,
  T Function(Map<String, Object?>) parse, {
  Map<String, String> query = const {},
}) async {
  final all = <T>[];
  int? page = 1;
  while (page != null) {
    final answer = await api.get(path, query: {...query, 'page': '$page', 'page_size': '200'});
    if (answer is List<Object?>) return readJsonList(answer, parse);
    final got = readJson(
      answer,
      (j) => (rows: readJsonList(j['items'], parse), next: j['next_page'] as int?),
    );
    all.addAll(got.rows);
    page = got.next;
  }
  return all;
}

final staffExamsProvider = FutureProvider.autoDispose.family<List<StaffExam>, Staff>(
  (ref, staff) =>
      getAll(ref.read(sessionApiProvider), '/institutions/${staff.collegeId}/exams', StaffExam.fromJson),
);

/// The answer has the answer keys too; they are not read.
/// College Admins see the college's, others their own, as the number on the
/// home screen counts them.
typedef WaitingStudent = ({int id, String name, String? email, String? rollNumber, DateTime? registeredAt});

final studentsWaitingProvider = FutureProvider.autoDispose.family<List<WaitingStudent>, Staff>(
  (ref, staff) => getAll(
    ref.read(sessionApiProvider),
    '/institutions/${staff.collegeId}/members',
    query: {'status': 'pending'},
    (j) => (
      id: j['user_id']! as int,
      name: j['full_name']! as String,
      email: j['email'] as String?,
      rollNumber: j['register_number'] as String?,
      registeredAt: readTime(j['joined_at']),
    ),
  ),
);
