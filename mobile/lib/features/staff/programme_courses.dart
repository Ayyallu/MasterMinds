import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'academic.dart';
import 'actions.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// What a course of the catalogue needs, without its department.
List<Entry> newCourseEntries() => [
  const TextEntry('code', 'adminAcademic.courseCode', isRequired: true, max: 64),
  const TextEntry('name', 'adminAcademic.courseTitle', isRequired: true),
  const CreditsEntry('credits', 'adminAcademic.creditsOptional'),
  ChoiceEntry('course_type', 'adminAcademic.typeOptional', [
    for (final MapEntry(:key, :value) in courseTypes.entries) (key, tr(value)),
  ]),
  const TextEntry('regulation', 'adminAcademic.regulationOptional', max: 32),
];

/// "Credits 4 · Theory · Computer Science".
String courseFacts(AcademicRow c, {String? department}) => [
  if (c['credits'] != null) '${tr('adminAcademic.credits')} ${plainNumber(c['credits'])}',
  if (courseTypes[c['course_type']] case final type?) tr(type),
  ?department,
].join(' · ');

/// The courses of a programme in their semesters (US-94).
class ProgrammeCourses extends ConsumerStatefulWidget {
  const ProgrammeCourses({super.key, required this.staff, required this.programme});
  final Staff staff;
  final AcademicRow programme;

  @override
  ConsumerState<ProgrammeCourses> createState() => _ProgrammeCoursesState();
}

class _ProgrammeCoursesState extends ConsumerState<ProgrammeCourses> with PageActions {
  String get _list => 'programmes/${widget.programme['id']}/courses';
  String get _path => '/institutions/${widget.staff.collegeId}/$_list';
  int get _semesters => widget.programme['semesters']! as int;

  @override
  void reload() => reloadAcademic(ref);

  String _semester(Object? n) => tr('adminAcademic.semester', {'n': '$n'});

  Future<void> _link(int semester, Set<Object?> placed) async {
    final all = await act(
      'courses',
      () => ref.read(academicProvider((staff: widget.staff, list: 'courses')).future),
    );
    if (all == null || !mounted) return;
    final course = await pickOne(
      context,
      title: tr('adminAcademic.linkAnExistingCourse'),
      items: [
        for (final c in all)
          if (!placed.contains(c['id'])) c,
      ],
      label: courseLabel,
    );
    if (course == null) return;
    await act(
      'add',
      () => api.post(_path, body: {'semester': semester, 'course_id': course['id']}),
      done: 'app.saved',
    );
  }

  Future<void> _create(int semester) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => EntryDialog(
        title: tr('adminAcademic.createANewCourse'),
        confirm: tr('adminAcademic.addToSemester'),
        entries: newCourseEntries(),
        send: (course) => api.post(_path, body: {'semester': semester, 'new_course': course}),
      ),
    ),
    done: 'app.saved',
  );

  Future<void> _move(AcademicRow p) async {
    final to = await pickOne(
      context,
      title: tr('adminAcademic.moveToSemester', {'code': '${p['code']}'}),
      items: [
        for (var n = 1; n <= _semesters; n++)
          if (n != p['semester']) n,
      ],
      label: _semester,
    );
    if (to == null) return;
    await act(p['id']!, () => api.put('$_path/${p['id']}', body: {'semester': to}), done: 'app.saved');
  }

  Future<void> _remove(AcademicRow p) async {
    if (await askFirst(
      context,
      title: tr('adminAcademic.removeCourseFromProgramme'),
      body: tr('adminAcademic.removeFromSemesterTheCourse', {
        'code': '${p['code']}',
        'semester': '${p['semester']}',
      }),
      confirm: tr('adminAcademic.remove'),
    )) {
      await act(p['id']!, () => api.delete('$_path/${p['id']}'), done: 'app.deleted');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = academicProvider((staff: widget.staff, list: _list));
    return Scaffold(
      appBar: AppBar(title: Text('${widget.programme['name']}')),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(provider),
          refresh: () => ref.refresh(provider.future),
          content: (rows) {
            final placed = {for (final p in rows) p['course_id']};
            return [
              for (var n = 1; n <= _semesters; n++) ...[
                Row(
                  children: [
                    Expanded(child: PageHeading(context.tr('adminAcademic.semester', {'n': '$n'}))),
                    MoreMenu(
                      {
                        'adminAcademic.linkAnExistingCourse': () => _link(n, placed),
                        'adminAcademic.createANewCourse': () => _create(n),
                      },
                      icon: Icons.add,
                      tooltip: '${context.tr('adminAcademic.addToSemester')} $n',
                      enabled: busy == null,
                    ),
                  ],
                ),
                if (!rows.any((p) => p['semester'] == n))
                  Text(context.tr('adminAcademic.noCoursesInThisSemester'), style: mutedText(context)),
                for (final p in rows)
                  if (p['semester'] == n)
                    InfoCard(
                      key: ValueKey(p['id']),
                      title: courseLabel(p),
                      menu: MoreMenu({
                        'app.moveSemester': () => _move(p),
                        'adminAcademic.remove': () => _remove(p),
                      }, enabled: busy == null),
                      lines: [
                        if (courseFacts(p) case final facts when facts.isNotEmpty)
                          Text(facts, style: mutedText(context)),
                      ],
                    ),
              ],
            ];
          },
        ),
      ),
    );
  }
}
