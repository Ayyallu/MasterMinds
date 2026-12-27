import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'academic.dart';
import 'actions.dart';
import 'programme_courses.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// Years, terms, departments, courses, programmes and batches of the college
/// (US-94).
class AcademicPage extends StatelessWidget {
  const AcademicPage({super.key, required this.session});
  final SignedInStaff session;

  @override
  Widget build(BuildContext context) {
    final staff = session.staff;
    final tabs = {
      'app.academicYears': _Years(staff),
      'app.terms': _Terms(staff),
      'app.departments': _Departments(staff),
      'adminCourses.courses': _Courses(staff),
      'adminAcademic.programmes': _Programmes(staff),
      'cohorts.batches': _Batches(staff),
    };
    return DefaultTabController(
      length: tabs.length,
      child: Scaffold(
        appBar: AppBar(
          title: Text(context.tr('adminAcademic.academicStructure')),
          actions: [
            Consumer(
              builder: (context, ref, _) => IconButton(
                tooltip: context.tr('app.openWebsite'),
                icon: const Icon(Icons.open_in_new),
                onPressed: () => openWebsite(context, ref, '/admin/academic'),
              ),
            ),
          ],
          bottom: TabBar(
            isScrollable: true,
            tabAlignment: TabAlignment.start,
            tabs: [for (final text in tabs.keys) Tab(text: context.tr(text))],
          ),
        ),
        body: SafeArea(child: TabBarView(children: [...tabs.values])),
      ),
    );
  }
}

/// One list: its rows, and adding, changing and deleting them.
abstract class _List extends ConsumerStatefulWidget {
  const _List(this.staff);
  final Staff staff;
}

abstract class _ListState<W extends _List> extends ConsumerState<W> with PageActions {
  /// The list in the address of the server.
  String get list;

  /// Lists whose rows can be chosen in a form of this one.
  List<String> get needed => const [];
  String get empty;

  /// What one row is called; a text key.
  String get one;
  String nameOf(AcademicRow row) => row['name']! as String;
  List<Entry> entries(AcademicRow? row);
  String? check(AcademicRow values) => null;

  /// What is sent for a new row.
  AcademicRow added(AcademicRow values) => values;

  /// Kept from the old row, because the form does not show it.
  List<String> get kept => const [];
  Widget card(BuildContext context, AcademicRow row);

  /// Null when a row can be added, else what is missing for it.
  String? get missing => null;

  String get path => '/institutions/${widget.staff.collegeId}/$list';

  @override
  void reload() => reloadAcademic(ref);

  List<AcademicRow> rowsOf(String list) =>
      ref.watch(academicProvider((staff: widget.staff, list: list))).value ?? const [];

  String? nameIn(String list, Object? id) =>
      rowsOf(list).where((r) => r['id'] == id).firstOrNull?['name'] as String?;

  List<(Object, String)> choicesOf(String list) => [
    for (final r
        in ref.read(academicProvider((staff: widget.staff, list: list))).value ?? const <AcademicRow>[])
      if (r['is_legacy'] != true)
        (r['id']!, r['code'] == null ? '${r['name']}' : '${r['name']} (${r['code']})'),
  ];

  Future<void> edit([AcademicRow? row]) async {
    sent(
      await showDialog<Sent>(
        context: context,
        builder: (_) => EntryDialog(
          title: row == null ? tr(one) : tr('app.editNamed', {'name': nameOf(row)}),
          confirm: tr(row == null ? 'cohorts.add' : 'courseOutcomes.save'),
          entries: entries(row),
          row: row,
          check: check,
          send: (values) => row == null
              ? api.post(path, body: added(values))
              : api.put('$path/${row['id']}', body: {for (final k in kept) k: row[k], ...values}),
        ),
      ),
      done: 'app.saved',
    );
  }

  Future<void> delete(AcademicRow row) async {
    if (await askFirst(
      context,
      title: tr('app.deleteNamed', {'name': nameOf(row)}),
      body: tr('app.deleteUnused'),
      confirm: tr('cohorts.delete'),
    )) {
      await act(row['id']!, () => api.delete('$path/${row['id']}'), done: 'app.deleted');
    }
  }

  Widget menu(AcademicRow row, [Map<String, Future<void> Function()> more = const {}]) => MoreMenu({
    'courseOutcomes.edit': () => edit(row),
    ...more,
    'cohorts.delete': () => delete(row),
  }, enabled: busy == null);

  @override
  Widget build(BuildContext context) {
    // Also loads the choices of the form.
    needed.forEach(rowsOf);
    final provider = academicProvider((staff: widget.staff, list: list));
    return LoadedList(
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      content: (rows) => [
        if (missing case final missing?)
          Notice(missing, isError: false)
        else
          OutlinedButton.icon(
            icon: const Icon(Icons.add),
            onPressed: busy == null ? edit : null,
            label: Text('${context.tr('cohorts.add')}: ${context.tr(one)}'),
          ),
        if (rows.isEmpty) Text(context.tr(empty), style: mutedText(context)),
        for (final row in rows) KeyedSubtree(key: ValueKey(row['id']), child: card(context, row)),
      ],
    );
  }
}

class _Years extends _List {
  const _Years(super.staff);

  @override
  ConsumerState<_Years> createState() => _YearsState();
}

class _YearsState extends _ListState<_Years> {
  @override
  final list = 'academic-years';
  @override
  final empty = 'adminAcademic.createYourFirstAcademicYear';
  @override
  final one = 'adminAcademic.academicYear';
  @override
  final kept = const ['start_date', 'end_date'];

  @override
  List<Entry> entries(AcademicRow? row) => const [
    TextEntry('name', 'adminAcademic.name', isRequired: true, max: 64),
    TickEntry('is_current', 'adminAcademic.markAsCurrentYear'),
  ];

  @override
  Widget card(BuildContext context, AcademicRow row) => InfoCard(
    title: nameOf(row),
    pill: row['is_current'] == true ? StatusPill(context.tr('adminAcademic.current')) : null,
    menu: menu(row),
    lines: const [],
  );
}

class _Terms extends _List {
  const _Terms(super.staff);

  @override
  ConsumerState<_Terms> createState() => _TermsState();
}

class _TermsState extends _ListState<_Terms> {
  @override
  final list = 'terms';
  @override
  final needed = const ['academic-years'];
  @override
  final empty = 'adminAcademic.addTermsOrSemestersWithin';
  @override
  final one = 'adminAcademic.term';
  @override
  final kept = const ['start_date', 'end_date'];

  @override
  List<Entry> entries(AcademicRow? row) => [
    ChoiceEntry(
      'academic_year_id',
      'adminAcademic.academicYear',
      choicesOf('academic-years'),
      isRequired: true,
    ),
    const TextEntry('name', 'adminAcademic.termName', isRequired: true, max: 64),
    const NumberEntry('sequence', 'adminAcademic.sequence', isRequired: true, initial: 1),
  ];

  @override
  Widget card(BuildContext context, AcademicRow row) => InfoCard(
    title: nameOf(row),
    menu: menu(row),
    lines: [
      Text(
        [
          ?nameIn('academic-years', row['academic_year_id']),
          '${context.tr('adminAcademic.sequence')} ${row['sequence']}',
        ].join(' · '),
        style: mutedText(context),
      ),
    ],
  );
}

class _Departments extends _List {
  const _Departments(super.staff);

  @override
  ConsumerState<_Departments> createState() => _DepartmentsState();
}

class _DepartmentsState extends _ListState<_Departments> {
  @override
  final list = 'departments';
  @override
  final empty = 'adminAcademic.addDepartmentsToGroupYour';
  @override
  final one = 'adminAcademic.department';

  @override
  List<Entry> entries(AcademicRow? row) => const [
    TextEntry('name', 'adminAcademic.name', isRequired: true),
    TextEntry('code', 'adminAcademic.codeOptional', max: 64),
  ];

  Future<void> _setHead(AcademicRow row) async {
    final people = await act('heads', () => ref.read(headChoicesProvider(widget.staff).future));
    if (people == null || !mounted) return;
    final name = nameOf(row);
    final chosen = await pickHead(context, tr('adminAcademic.headOf', {'String': name}), people);
    if (chosen == null) return;
    final answer = await act(
      row['id']!,
      () => api.put('$path/${row['id']}/hod', body: {'user_id': chosen.id}),
    );
    if (answer == null || !mounted) return;
    showMessage(
      context,
      tr(chosen.id == null ? 'adminAcademic.hasNoHeadNow' : 'adminAcademic.headOfUpdated', {'String': name}),
    );
  }

  @override
  Widget card(BuildContext context, AcademicRow row) {
    final head = ref.watch(headChoicesProvider(widget.staff)).value?[row['hod_user_id']];
    return InfoCard(
      title: nameOf(row),
      menu: menu(row, {'adminAcademic.headOfDepartment': () => _setHead(row)}),
      lines: [
        if (row['code'] case final code?) Text('$code', style: mutedText(context)),
        IconLine(
          Icons.person_outline,
          '${context.tr('adminAcademic.headOfDepartment')}: '
          '${row['hod_user_id'] == null ? context.tr('adminAcademic.noHead') : head ?? '...'}',
        ),
      ],
    );
  }
}

class _Courses extends _List {
  const _Courses(super.staff);

  @override
  ConsumerState<_Courses> createState() => _CoursesState();
}

class _CoursesState extends _ListState<_Courses> {
  @override
  final list = 'courses';
  @override
  final needed = const ['departments'];
  @override
  final empty = 'adminAcademic.addTheCoursesYourDepartments';
  @override
  final one = 'adminAcademic.course';

  @override
  String nameOf(AcademicRow row) => courseLabel(row);

  @override
  List<Entry> entries(AcademicRow? row) => [
    ...newCourseEntries(),
    ChoiceEntry('department_id', 'adminAcademic.departmentOptional', choicesOf('departments')),
  ];

  @override
  Widget card(BuildContext context, AcademicRow row) => InfoCard(
    title: nameOf(row),
    menu: menu(row),
    lines: [
      if (courseFacts(row, department: nameIn('departments', row['department_id'])) case final facts
          when facts.isNotEmpty)
        Text(facts, style: mutedText(context)),
    ],
  );
}

class _Programmes extends _List {
  const _Programmes(super.staff);

  @override
  ConsumerState<_Programmes> createState() => _ProgrammesState();
}

class _ProgrammesState extends _ListState<_Programmes> {
  @override
  final list = 'programmes';
  @override
  final needed = const ['departments'];
  @override
  final empty = 'adminAcademic.addProgrammesSuchAsB';
  @override
  final one = 'adminAcademic.programme';

  @override
  String? get missing {
    final departments = ref.watch(academicProvider((staff: widget.staff, list: 'departments'))).value;
    return departments != null && departments.isEmpty ? tr('app.programmesEmpty') : null;
  }

  @override
  List<Entry> entries(AcademicRow? row) => [
    ChoiceEntry('department_id', 'adminAcademic.department', choicesOf('departments'), isRequired: true),
    const TextEntry('name', 'adminAcademic.name', isRequired: true),
    const TextEntry('code', 'adminAcademic.code', isRequired: true, max: 32),
    ChoiceEntry(
      'level',
      'adminAcademic.level',
      [for (final MapEntry(:key, :value) in levels.entries) (key, tr(value))],
      isRequired: true,
      initial: 'ug',
    ),
    const NumberEntry('semesters', 'adminAcademic.semesters112', isRequired: true, max: 12, initial: 8),
    const TextEntry('regulation', 'adminAcademic.regulationOptional', max: 32),
  ];

  @override
  Widget card(BuildContext context, AcademicRow row) {
    final isOld = row['is_legacy'] == true;
    return InfoCard(
      title: nameOf(row),
      pill: isOld ? StatusPill(context.tr('adminAcademic.migrated')) : null,
      menu: isOld ? null : menu(row),
      lines: [
        if (isOld)
          Text(context.tr('adminAcademic.holdsMigratedData'), style: mutedText(context))
        else
          Text(
            [
              '${row['code']}',
              if (levels[row['level']] case final level?) context.tr(level),
              ?row['regulation'] as String?,
              ?row['department_name'] as String?,
            ].join(' · '),
            style: mutedText(context),
          ),
        Text(
          '${context.tr('adminAcademic.semesters')}: ${row['semesters']} · '
          '${context.tr('adminAcademic.batches')}: ${row['batch_count'] ?? 0}',
        ),
      ],
      action: isOld
          ? null
          : OutlinedButton(
              onPressed: () => Navigator.push<void>(
                context,
                MaterialPageRoute(
                  builder: (_) => ProgrammeCourses(staff: widget.staff, programme: row),
                ),
              ),
              child: Text(context.tr('adminAcademic.coursesBySemester')),
            ),
    );
  }
}

class _Batches extends _List {
  const _Batches(super.staff);

  @override
  ConsumerState<_Batches> createState() => _BatchesState();
}

class _BatchesState extends _ListState<_Batches> {
  @override
  final list = 'batches';
  @override
  final needed = const ['programmes'];
  @override
  final empty = 'cohorts.createABatchSuchAs';
  @override
  final one = 'cohorts.batch';

  @override
  String? get missing {
    final programmes = ref.watch(academicProvider((staff: widget.staff, list: 'programmes'))).value;
    return programmes != null && programmes.every((p) => p['is_legacy'] == true)
        ? tr('cohorts.createAProgrammeFirstProgrammes')
        : null;
  }

  @override
  List<Entry> entries(AcademicRow? row) => [
    if (row == null)
      ChoiceEntry('programme_id', 'cohorts.programme', choicesOf('programmes'), isRequired: true),
    const TextEntry('name', 'cohorts.batchName', isRequired: true, max: 64),
    const NumberEntry('start_year', 'cohorts.startYear', min: 1950, max: 2200),
    const NumberEntry('end_year', 'cohorts.endYear', min: 1950, max: 2200),
    if (row == null) ...const [
      NumberEntry('current_semester', 'cohorts.currentSemester', isRequired: true, max: 12, initial: 1),
      TextEntry('sections', 'cohorts.sections', hint: 'cohorts.commaSeparated'),
    ],
  ];

  @override
  String? check(AcademicRow values) => switch ((values['start_year'], values['end_year'])) {
    (final int start, final int end) when end < start => tr('app.yearsOrder'),
    _ => null,
  };

  @override
  AcademicRow added(AcademicRow values) => {
    ...values,
    'sections': [
      for (final name in (values['sections'] as String? ?? '').split(','))
        if (name.trim().isNotEmpty) name.trim(),
    ],
  };

  Future<void> _promote(AcademicRow row) async {
    final from = row['current_semester'] as int? ?? 1;
    if (!await askFirst(
      context,
      title: tr('cohorts.promoteBatch'),
      body:
          tr('cohorts.moveFromSemesterToSemester', {'name': nameOf(row), 'v': '$from', 'v2': '${from + 1}'}) +
          tr('cohorts.studentsInThatSemesterMove'),
      confirm: tr('cohorts.promote'),
    )) {
      return;
    }
    final answer = await act(
      row['id']!,
      () => api.post('$path/${row['id']}/promote', body: {'from_semester': from}),
    );
    if (answer is! AcademicRow || !mounted) return;
    showMessage(
      context,
      tr('app.promoted', {
        'name': nameOf(row),
        'n': '${answer['to_semester']}',
        'moved': '${answer['promoted']}',
        'kept': '${answer['not_moved']}',
      }),
    );
  }

  Future<void> _section(AcademicRow batch, [AcademicRow? section]) async {
    final sections = '$path/${batch['id']}/sections';
    sent(
      await showDialog<Sent>(
        context: context,
        builder: (_) => EntryDialog(
          title: section == null
              ? tr('cohorts.addSectionTo', {'name': nameOf(batch)})
              : tr('app.editNamed', {'name': nameOf(section)}),
          confirm: tr(section == null ? 'cohorts.add' : 'courseOutcomes.save'),
          entries: const [TextEntry('name', 'adminAcademic.name', isRequired: true, max: 128)],
          row: section,
          send: (values) => section == null
              ? api.post(sections, body: values)
              : api.put('$sections/${section['id']}', body: values),
        ),
      ),
      done: 'app.saved',
    );
  }

  Future<void> _deleteSection(AcademicRow batch, AcademicRow section) async {
    if (await askFirst(
      context,
      title: tr('app.deleteNamed', {'name': nameOf(section)}),
      body: tr('app.deleteUnused'),
      confirm: tr('cohorts.delete'),
    )) {
      await act(
        section['id']!,
        () => api.delete('$path/${batch['id']}/sections/${section['id']}'),
        done: 'app.deleted',
      );
    }
  }

  @override
  Widget card(BuildContext context, AcademicRow row) {
    final isOld = row['is_legacy'] == true;
    final semester = row['current_semester'] as int?;
    final last = row['programme_semesters'] as int? ?? 12;
    return InfoCard(
      title: nameOf(row),
      pill: isOld ? StatusPill(context.tr('cohorts.migrated')) : null,
      menu: isOld ? null : menu(row, {'app.addSection': () => _section(row)}),
      lines: [
        Text(
          [
            '${row['programme_name']}',
            if (row['start_year'] != null && row['end_year'] != null)
              '${row['start_year']} - ${row['end_year']}',
          ].join(' · '),
          style: mutedText(context),
        ),
        if (semester != null)
          Text(
            '${context.tr('cohorts.semester2')} ${context.tr('cohorts.of', {'current_semester': '$semester', 'programme_semesters': '$last'})}',
          ),
        IconLine(Icons.group_outlined, '${context.tr('cohorts.students')}: ${row['student_count']}'),
        for (final section in (row['sections']! as List<Object?>).cast<AcademicRow>())
          Row(
            children: [
              Expanded(
                child: Text(
                  '${context.tr('adminAcademic.section')} ${section['name']} · ${section['student_count']}',
                ),
              ),
              if (!isOld)
                MoreMenu(
                  {
                    'courseOutcomes.edit': () => _section(row, section),
                    'cohorts.delete': () => _deleteSection(row, section),
                  },
                  tooltip: context.tr('app.editNamed', {'name': nameOf(section)}),
                  enabled: busy == null,
                )
              else
                const SizedBox(height: 48),
            ],
          ),
      ],
      action: isOld || semester == null || semester >= last
          ? null
          : OutlinedButton(
              onPressed: busy == null ? () => _promote(row) : null,
              child: Text(context.tr('cohorts.promote')),
            ),
    );
  }
}
