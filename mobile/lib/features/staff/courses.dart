import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/tick_page.dart';
import '../auth/session.dart';
import 'questions.dart';
import 'staff.dart';

/// Course offerings (US-91) and their internal marks (US-90). Never kept on
/// the phone.
typedef OfferingKey = ({Staff staff, int id});
typedef CourseStudent = ({int id, String name, String? rollNumber, String? section});

String offeringPath(OfferingKey key) => '/institutions/${key.staff.collegeId}/offerings/${key.id}';

CourseStudent _student(Map<String, Object?> j) => (
  id: j['student_user_id']! as int,
  name: j['full_name']! as String,
  rollNumber: j['roll_number'] as String?,
  section: j['section'] as String?,
);

class OfferingDetail {
  OfferingDetail.fromJson(Map<String, Object?> j)
    : id = j['id']! as int,
      name = j['name'] as String? ?? '',
      courseId = j['course_id'] as int?,
      course = [?j['course_code'] as String?, ?j['course_name'] as String?].join(' '),
      term = j['term_name'] as String?,
      isElective = j['registration_mode'] == 'selected',
      isOld = j['is_legacy'] as bool? ?? false,
      sections = [for (final s in _rows(j['sections'])) (s['id']! as int, s['label']! as String)],
      faculty = [for (final f in _rows(j['faculty'])) (f['id']! as int, f['full_name']! as String)],
      students = [for (final s in _rows(j['students'])) _student(s)];

  static Iterable<Map<String, Object?>> _rows(Object? list) => (list as List<Object?>? ?? const []).cast();

  final int id;
  final String name;
  final int? courseId;
  final String course;
  final String? term;

  /// Only chosen students are registered, not whole sections.
  final bool isElective;

  /// Moved from the old records; read only.
  final bool isOld;
  final List<(int, String)> sections;
  final List<(int, String)> faculty;
  final List<CourseStudent> students;

  String get title => course.isEmpty ? name : course;
}

final offeringProvider = FutureProvider.autoDispose.family<OfferingDetail, OfferingKey>(
  (ref, key) async =>
      readJson(await ref.read(sessionApiProvider).get(offeringPath(key)), OfferingDetail.fromJson),
);

/// Students of the sections who are not registered yet. College Admins only.
Future<List<CourseStudent>> eligibleStudents(WidgetRef ref, OfferingKey key) async =>
    readJsonList(await ref.read(sessionApiProvider).get('${offeringPath(key)}/eligible-students'), _student);

typedef OfferingChoices = ({
  List<(int, String)> courses,
  List<(int, String)> terms,
  List<TickItem> sections,
  List<TickItem> faculty,
});

/// What a new offering can be made of.
final offeringChoicesProvider = FutureProvider.autoDispose.family<OfferingChoices, Staff>((ref, staff) async {
  final api = ref.read(sessionApiProvider);
  final [courses, terms, batches, members] = await Future.wait([
    for (final what in const ['courses', 'terms', 'batches', 'members'])
      api.get('/institutions/${staff.collegeId}/$what'),
  ], eagerError: true);
  return (
    courses: readJsonList(courses, (j) => (j['id']! as int, '${j['code'] ?? ''} ${j['name']}'.trim())),
    terms: readJsonList(terms, (j) => (j['id']! as int, j['name']! as String)),
    sections: [
      for (final batch in readJsonList(
        batches,
        (j) => [
          if (j['is_legacy'] != true)
            for (final s in (j['sections']! as List<Object?>).cast<Map<String, Object?>>())
              (
                id: s['id']! as int,
                title: '${j['programme_code'] ?? ''} ${j['name']} ${s['name']}'.trim(),
                details: null as String?,
              ),
        ],
      ))
        ...batch,
    ],
    faculty: [
      for (final m in readJsonList(
        members,
        (j) => (
          id: j['user_id']! as int,
          title: j['full_name']! as String,
          details: j['email'] as String?,
          roles: (j['roles']! as List<Object?>).cast<String>(),
          active: j['status'] == 'active',
        ),
      ))
        if (m.active && (m.roles.contains('teacher') || m.roles.contains('institution_admin')))
          (id: m.id, title: m.title, details: m.details),
    ],
  );
});

/// [supplementary] is set when the better supplementary result counts (US-108).
typedef MarkCell = ({String state, int? marks, String weighted, ({String title, int outOf})? supplementary});
typedef MarkRow = ({String name, String? rollNumber, List<MarkCell> exams, String total, bool complete});
typedef InternalMarks = ({
  String max,
  List<({String type, String title, int outOf, String weightage})> exams,
  List<String> notCounted,
  List<MarkRow> rows,
});

final internalMarksProvider = FutureProvider.autoDispose.family<InternalMarks, OfferingKey>(
  (ref, key) async =>
      readJson(await ref.read(sessionApiProvider).get('${offeringPath(key)}/internal-marks'), (j) {
        Iterable<Map<String, Object?>> rows(Object? list) => (list! as List<Object?>).cast();
        return (
          max: j['internal_max']! as String,
          exams: [
            for (final e in rows(j['exams']))
              (
                type: e['exam_type']! as String,
                title: e['title']! as String,
                outOf: e['out_of']! as int,
                weightage: '${e['weightage']}',
              ),
          ],
          notCounted: [
            for (final n in rows(j['not_counted']))
              '${[?n['exam_type'] as String?, n['title']! as String].join(' ')} (${n['reason']})',
          ],
          rows: [
            for (final r in rows(j['rows']))
              (
                name: r['full_name']! as String,
                rollNumber: r['roll_number'] as String?,
                exams: [
                  for (final c in rows(r['exams']))
                    (
                      state: c['state']! as String,
                      marks: c['marks'] as int?,
                      weighted: '${c['weighted']}',
                      supplementary: switch (c['supplementary']) {
                        final Map<String, Object?> s => (
                          title: s['title']! as String,
                          outOf: s['out_of']! as int,
                        ),
                        _ => null,
                      },
                    ),
                ],
                total: '${r['internal_total']}',
                complete: r['complete']! as bool,
              ),
          ],
        );
      }),
);

/// Reloads what a change of an offering touches.
void reloadOfferings(WidgetRef ref, Staff staff) => ref
  ..invalidate(offeringsProvider(staff))
  ..invalidate(offeringProvider)
  ..invalidate(internalMarksProvider);
