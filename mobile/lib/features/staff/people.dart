import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import 'staff.dart';

/// People of the college (US-93). Never kept on the phone.
typedef Student = ({
  int id,
  String name,
  String? rollNumber,
  String? email,
  String status,
  int? programmeId,
  String? programme,
  int? batchId,
  String? batch,
  int? sectionId,
  String? section,
  int? semester,
});
typedef StudentFilter = ({
  String search,
  int? programmeId,
  int? batchId,
  int? sectionId,
  int? semester,
  int page,
});
typedef StudentPage = ({List<Student> students, int total, int pageSize});

final studentsProvider = FutureProvider.autoDispose
    .family<StudentPage, ({Staff staff, StudentFilter filter})>((ref, key) async {
      final f = key.filter;
      return readJson(
        await ref
            .read(sessionApiProvider)
            .get(
              '/institutions/${key.staff.collegeId}/students',
              query: {
                if (f.search.isNotEmpty) 'q': f.search,
                if (f.programmeId case final id?) 'programme_id': '$id',
                if (f.batchId case final id?) 'batch_id': '$id',
                if (f.sectionId case final id?) 'section_id': '$id',
                if (f.semester case final semester?) 'semester': '$semester',
                'page': '${f.page}',
              },
            ),
        (j) => (
          total: j['total']! as int,
          pageSize: j['page_size']! as int,
          students: [
            for (final s in (j['items']! as List<Object?>).cast<Map<String, Object?>>())
              (
                id: s['user_id']! as int,
                name: s['full_name']! as String,
                rollNumber: s['roll_number'] as String?,
                email: s['email'] as String?,
                status: s['status']! as String,
                programmeId: s['programme_id'] as int?,
                programme: s['programme_code'] as String?,
                batchId: s['batch_id'] as int?,
                batch: s['batch'] as String?,
                sectionId: s['section_id'] as int?,
                section: s['section'] as String?,
                semester: s['current_semester'] as int?,
              ),
          ],
        ),
      );
    });

typedef BatchChoice = ({int id, String name, int? semester, List<(int, String)> sections});
typedef ProgrammeChoice = ({int id, String name, int semesters, List<BatchChoice> batches});

/// Where a student can be placed: programme, batch, section.
final placesProvider = FutureProvider.autoDispose.family<List<ProgrammeChoice>, Staff>(
  (ref, staff) async => readJson(
    await ref.read(sessionApiProvider).get('/institutions/${staff.collegeId}/students/options'),
    readProgrammes,
  ),
);

/// `programmes` of an answer, with their batches and sections.
List<ProgrammeChoice> readProgrammes(Map<String, Object?> j) => [
  for (final p in (j['programmes']! as List<Object?>).cast<Map<String, Object?>>())
    (
      id: p['id']! as int,
      name: '${p['code']} ${p['name']}',
      semesters: p['semesters'] as int? ?? 12,
      batches: [
        for (final b in (p['batches']! as List<Object?>).cast<Map<String, Object?>>())
          (
            id: b['id']! as int,
            name: b['name']! as String,
            semester: b['current_semester'] as int?,
            sections: [
              for (final s in (b['sections']! as List<Object?>).cast<Map<String, Object?>>())
                (s['id']! as int, s['name']! as String),
            ],
          ),
      ],
    ),
];

typedef ExtraTime = ({int id, String? exam, int percent, int? minutes});

final extraTimeProvider = FutureProvider.autoDispose.family<List<ExtraTime>, ({Staff staff, int studentId})>(
  (ref, key) async => readJsonList(
    await ref
        .read(sessionApiProvider)
        .get(
          '/institutions/${key.staff.collegeId}/accommodations',
          query: {'student_user_id': '${key.studentId}'},
        ),
    (j) {
      final percent = j['extra_percent']! as int;
      final minutes = j['duration_minutes'] as int?;
      return (
        id: j['id']! as int,
        exam: j['exam_id'] == null ? null : j['exam_title'] as String? ?? '',
        percent: percent,
        minutes: minutes == null ? null : (minutes * percent / 100).ceil(),
      );
    },
  ),
);

typedef Invitation = ({
  int id,
  String? email,
  String? rollNumber,
  String role,
  String status,
  DateTime expiresAt,
  String? by,
});

final invitationsProvider = FutureProvider.autoDispose
    .family<List<Invitation>, ({Staff staff, String? status})>(
      (ref, key) async => readJsonList(
        await ref
            .read(sessionApiProvider)
            .get(
              '/institutions/${key.staff.collegeId}/invitations',
              query: key.status == null ? null : {'status': key.status!},
            ),
        (j) => (
          id: j['id']! as int,
          email: j['email'] as String?,
          rollNumber: j['register_number'] as String?,
          role: j['role']! as String,
          status: j['status']! as String,
          expiresAt: readTime(j['expires_at'])!,
          by: j['created_by_name'] as String?,
        ),
      ),
    );

typedef StaffMember = ({int id, String name, String? email, List<String> roles, String status});

final staffMembersProvider = FutureProvider.autoDispose.family<List<StaffMember>, Staff>((ref, staff) async {
  // By role, so that thousands of students are not loaded to find the staff.
  final found = <int, StaffMember>{};
  for (final role in const ['institution_admin', 'teacher']) {
    final rows = await getAll(
      ref.read(sessionApiProvider),
      '/institutions/${staff.collegeId}/members',
      query: {'role': role},
      (j) => (
        id: j['user_id']! as int,
        name: j['full_name']! as String,
        email: j['email'] as String?,
        roles: [...(j['roles']! as List<Object?>).cast<String>()],
        status: j['status']! as String,
      ),
    );
    for (final m in rows) {
      if (m.roles.any((r) => r != 'student')) found[m.id] = m;
    }
  }
  return found.values.toList()..sort((a, b) => a.name.toLowerCase().compareTo(b.name.toLowerCase()));
});
