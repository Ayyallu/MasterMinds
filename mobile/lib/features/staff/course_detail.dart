import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/tick_page.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';
import 'actions.dart';
import 'course_syllabus.dart';
import 'courses.dart';
import 'exam_detail.dart' show FactsCard;
import 'exports.dart';
import 'mark_sheet.dart';
import 'offering_form.dart';
import 'questions.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// A course offering: its students, outcomes, syllabus and internal marks
/// (US-90, US-91).
class CourseDetail extends ConsumerWidget {
  const CourseDetail({super.key, required this.session, required this.id});
  final SignedInStaff session;
  final int id;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final key = (staff: session.staff, id: id);
    final state = ref.watch(offeringProvider(key));
    final offering = state.value;
    if (offering == null) {
      return Scaffold(
        appBar: AppBar(title: Text(context.tr('adminCourses.courses'))),
        body: SafeArea(
          child: LoadedList(
            state: state,
            refresh: () => ref.refresh(offeringProvider(key).future),
            content: (_) => const [],
          ),
        ),
      );
    }
    final course = switch (offering.courseId) {
      final id? => (staff: session.staff, courseId: id),
      null => null,
    };
    final tabs = {
      'adminCourses.students': _Students(session: session, offering: offering),
      if (course != null) ...{
        'courseOutcomes.courseOutcomes2': _Outcomes(course),
        'courseSyllabus.syllabus2': CourseSyllabus(session: session, course: course),
      },
      'practiceUse.title': _Practice(key),
      'internalMarks.internalMarks': _Marks(key, offering.title),
    };
    return DefaultTabController(
      length: tabs.length,
      child: Scaffold(
        appBar: AppBar(
          title: Text(offering.title),
          actions: [
            IconButton(
              tooltip: context.tr('app.openWebsite'),
              icon: const Icon(Icons.open_in_new),
              onPressed: () => openWebsite(context, ref, '/admin/courses'),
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

class _Students extends ConsumerStatefulWidget {
  const _Students({required this.session, required this.offering});
  final SignedInStaff session;
  final OfferingDetail offering;

  @override
  ConsumerState<_Students> createState() => _StudentsState();
}

class _StudentsState extends ConsumerState<_Students> with PageActions {
  String _search = '';

  Staff get _staff => widget.session.staff;
  OfferingKey get _key => (staff: _staff, id: widget.offering.id);

  @override
  void reload() => reloadOfferings(ref, _staff);

  Future<void> _sync() async {
    final answer = await act('sync', () => api.post('${offeringPath(_key)}/registrations/sync-sections'));
    if (answer != null) _registered(answer);
  }

  void _registered(Object? answer) {
    final n = readJson(answer, (j) => j['registered']! as int);
    if (!mounted) return;
    showMessage(
      context,
      n == 0
          ? tr('adminCourses.everyoneInTheSectionsIs')
          : tr('adminCourses.newStudentSRegistered', {'registered': '$n'}),
    );
  }

  Future<void> _register() async {
    final List<CourseStudent> eligible;
    setState(() => busy = 'register');
    try {
      eligible = await eligibleStudents(ref, _key);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message, isError: true);
      return;
    } finally {
      if (mounted) setState(() => busy = null);
    }
    if (!mounted) return;
    if (eligible.isEmpty) {
      showMessage(context, tr('adminCourses.everyEligibleStudentIsRegistered'));
      return;
    }
    final chosen = await tickMany(
      context,
      title: tr('adminCourses.eligibleStudents', {'length': '${eligible.length}'}),
      items: [
        for (final s in eligible)
          (id: s.id, title: s.name, details: [?s.rollNumber, ?s.section].join(' · ')), //
      ],
      confirm: tr('app.register'),
      needsOne: true,
    );
    if (chosen == null) return;
    final answer = await act(
      'register',
      () => api.post('${offeringPath(_key)}/registrations', body: {'student_user_ids': chosen.toList()}),
    );
    if (answer != null) _registered(answer);
  }

  Future<void> _drop(CourseStudent s) async {
    if (!await askFirst(
      context,
      title: tr('adminCourses.dropStudent'),
      body: tr('adminCourses.dropFromThisCourseEarlier', {'full_name': s.name}),
      confirm: tr('adminCourses.drop'),
    )) {
      return;
    }
    await act(s.id, () async {
      await api.delete('${offeringPath(_key)}/registrations/${s.id}');
      if (mounted) showMessage(context, tr('app.dropped', {'name': s.name}));
    });
  }

  Future<void> _delete() async {
    if (!await askFirst(
      context,
      title: tr('adminCourses.deleteOffering'),
      body: tr('adminCourses.deleteThisOfferingAndIts'),
      confirm: tr('adminCourses.delete'),
    )) {
      return;
    }
    if (!mounted) return;
    setState(() => busy = 'delete');
    try {
      await api.delete(offeringPath(_key));
    } on ApiException catch (e) {
      if (!mounted) return;
      setState(() => busy = null);
      showMessage(context, e.message, isError: true);
      return reload();
    }
    if (!mounted) return;
    showMessage(context, tr('adminCourses.offeringDeleted'));
    ref.invalidate(offeringsProvider(_staff));
    Navigator.pop(context);
  }

  @override
  Widget build(BuildContext context) {
    final o = widget.offering;
    final canEdit = widget.session.isAdmin && !o.isOld;
    final search = _search.trim().toLowerCase();
    final none = context.tr('adminCourses.none');
    return PageList(
      onRefresh: () async {
        try {
          ref.invalidate(offeringProvider(_key));
          await ref.read(offeringProvider(_key).future);
        } on ApiException catch (e) {
          if (context.mounted) showMessage(context, e.message, isError: true);
        }
      },
      children: [
        if (o.isOld) Notice(context.tr('adminCourses.createdFromAnOldSection'), isError: false),
        FactsCard({
          context.tr('adminCourses.term'): o.term ?? none,
          context.tr('adminCourses.registration'): context.tr(
            o.isElective ? 'adminCourses.electiveChosenStudents' : 'adminCourses.wholeSections',
          ),
          context.tr('adminCourses.sections'): o.sections.isEmpty
              ? none
              : o.sections.map((s) => s.$2).join(', '),
          context.tr('adminCourses.faculty'): o.faculty.isEmpty
              ? none
              : o.faculty.map((f) => f.$2).join(', '),
        }),
        if (canEdit)
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: busy != null ? null : (o.isElective ? _register : _sync),
                  child: Text(
                    context.tr(
                      o.isElective ? 'app.registerStudents' : 'adminCourses.registerNewSectionStudents',
                    ),
                  ),
                ),
              ),
              MoreMenu({
                'app.editOffering': () => Navigator.push<void>(
                  context,
                  MaterialPageRoute(
                    builder: (_) => OfferingForm(session: widget.session, offering: o),
                  ),
                ),
                'adminCourses.deleteOffering': _delete,
              }, enabled: busy == null),
            ],
          ),
        PageHeading(context.tr('adminCourses.registeredStudents', {'length': '${o.students.length}'})),
        if (o.students.length > 8)
          TextField(
            decoration: InputDecoration(
              labelText: context.tr('app.findStudent'),
              prefixIcon: const Icon(Icons.search),
            ),
            onChanged: (text) => setState(() => _search = text),
          ),
        if (o.students.isEmpty)
          Text(context.tr('adminCourses.noStudentsRegisteredYet'), style: mutedText(context)),
        for (final s in o.students)
          if ('${s.name} ${s.rollNumber ?? ''}'.toLowerCase().contains(search))
            Card(
              key: ValueKey(s.id),
              child: ListTile(
                title: Text(s.name),
                subtitle: Text([?s.rollNumber, ?s.section].join(' · ')),
                trailing: canEdit
                    ? MoreMenu({'adminCourses.drop': () => _drop(s)}, enabled: busy == null)
                    : null,
              ),
            ),
      ],
    );
  }
}

class _Outcomes extends ConsumerStatefulWidget {
  const _Outcomes(this.course);
  final CourseKey course;

  @override
  ConsumerState<_Outcomes> createState() => _OutcomesState();
}

class _OutcomesState extends ConsumerState<_Outcomes> with PageActions {
  String get _path => '${coursePath(widget.course)}/outcomes';

  @override
  void reload() => ref.invalidate(outcomeListProvider(widget.course));

  Future<void> _edit(Outcome? outcome) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _OutcomeDialog(
        outcome: outcome,
        send: (body) =>
            outcome == null ? api.post(_path, body: body) : api.put('$_path/${outcome.id}', body: body),
      ),
    ),
    done: 'app.saved',
  );

  Future<void> _delete(Outcome outcome) async {
    if (await askFirst(
      context,
      title: tr('courseOutcomes.delete3', {'code': outcome.code}),
      body: tr('courseOutcomes.outcomesStillUsedByQuestions'),
      confirm: tr('courseOutcomes.delete'),
    )) {
      await act(outcome.id, () => api.delete('$_path/${outcome.id}'), done: 'app.deleted');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = outcomeListProvider(widget.course);
    return LoadedList(
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      content: (list) => [
        if (list.outcomes.isEmpty)
          Text(
            [
              context.tr('courseOutcomes.noCourseOutcomesYet'),
              if (list.canManage) context.tr('courseOutcomes.addCo1Co2AndSo').trim(),
            ].join(' '),
            style: mutedText(context),
          ),
        for (final o in list.outcomes)
          InfoCard(
            key: ValueKey(o.id),
            title: o.code,
            menu: list.canManage
                ? MoreMenu({
                    'courseOutcomes.edit': () => _edit(o),
                    'courseOutcomes.delete': () => _delete(o),
                  }, enabled: busy == null)
                : null,
            lines: [
              Text(o.description),
              Text('${context.tr('courseOutcomes.questions')}: ${o.questions}', style: mutedText(context)),
            ],
          ),
        if (list.canManage)
          OutlinedButton.icon(
            icon: const Icon(Icons.add),
            onPressed: busy == null ? () => _edit(null) : null,
            label: Text(context.tr('courseOutcomes.addOutcome')),
          ),
      ],
    );
  }
}

class _OutcomeDialog extends StatefulWidget {
  const _OutcomeDialog({required this.outcome, required this.send});
  final Outcome? outcome;
  final Future<Object?> Function(Map<String, String> body) send;

  @override
  State<_OutcomeDialog> createState() => _OutcomeDialogState();
}

class _OutcomeDialogState extends State<_OutcomeDialog> {
  late final _code = TextEditingController(text: widget.outcome?.code ?? '');
  late final _text = TextEditingController(text: widget.outcome?.description ?? '');

  @override
  void dispose() {
    _code.dispose();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.outcome == null
        ? context.tr('courseOutcomes.addCourseOutcome')
        : context.tr('courseOutcomes.edit2', {'code': widget.outcome!.code}),
    confirm: context.tr('courseOutcomes.save'),
    keepOnConflict: true,
    check: () => _code.text.trim().isEmpty || _text.text.trim().isEmpty ? tr('app.codeAndText') : null,
    send: () => widget.send({'code': _code.text.trim(), 'description': _text.text.trim()}),
    children: [
      TextField(
        controller: _code,
        maxLength: 16,
        textCapitalization: TextCapitalization.characters,
        decoration: InputDecoration(
          labelText: context.tr('courseOutcomes.code'),
          helperText: context.tr('courseOutcomes.forExampleCo1'),
          counterText: '',
        ),
      ),
      TextField(
        controller: _text,
        maxLength: 1000,
        minLines: 3,
        maxLines: 6,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('courseOutcomes.description'),
          hintText: context.tr('courseOutcomes.studentsWillBeAbleTo'),
        ),
      ),
    ],
  );
}

/// US-124: how much the students practise by themselves; only numbers.
class _Practice extends ConsumerWidget {
  const _Practice(this.offering);
  final OfferingKey offering;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = practiceUseProvider(offering);
    return LoadedList(
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      content: (use) => [
        if (use.available == 0) Notice(context.tr('practiceUse.noQuestions'), isError: false),
        if (use.answered == 0) ...[
          if (use.available > 0) Text(context.tr('practiceUse.none'), style: mutedText(context)),
        ] else ...[
          FactsCard({
            context.tr('practiceUse.available'): '${use.available}',
            context.tr('practiceUse.students'): '${use.students}',
            context.tr('practiceUse.answered'): '${use.answered}',
            context.tr('practiceUse.right'): '${(use.right * 100 / use.answered).round()}%',
          }),
          if (use.mostWrong.isNotEmpty) PageHeading(context.tr('practiceUse.mostWrong')),
          for (final q in use.mostWrong)
            Card(
              child: Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 6,
                  children: [
                    MathText(q.text),
                    Text(
                      context.tr('practiceUse.wrongOf', {'wrong': '${q.wrong}', 'answered': '${q.answered}'}),
                      style: mutedText(context),
                    ),
                  ],
                ),
              ),
            ),
          Text(context.tr('practiceUse.note'), style: mutedText(context)),
        ],
      ],
    );
  }
}

class _Marks extends ConsumerWidget {
  const _Marks(this.offering, this.title);
  final OfferingKey offering;
  final String title;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = internalMarksProvider(offering);
    return LoadedList(
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      content: (sheet) => [
        Text(
          context.tr('internalMarks.eachExamCountsAsMarks', {'internal_max': sheet.max}),
          style: mutedText(context),
        ),
        if (sheet.notCounted.isNotEmpty)
          Notice(
            context.tr('internalMarks.notCountedYet', {'v': sheet.notCounted.join('; ')}),
            isError: false,
          ),
        if (sheet.rows.any((r) => r.exams.any((c) => c.supplementary != null)))
          Text(context.tr('internalMarks.supplementaryCounts'), style: mutedText(context)),
        if (sheet.rows.isEmpty)
          Text(context.tr('internalMarks.noStudentsAreRegisteredIn'), style: mutedText(context))
        else
          ButtonRow([
            OutlinedButton.icon(
              icon: const Icon(Icons.share_outlined),
              onPressed: () => shareFile(
                context,
                ref,
                path: '${offeringPath(offering)}/internal-marks.csv',
                name: fileName(title, '-internal-marks.csv'),
              ),
              label: Text(context.tr('internalMarks.exportCsv')),
            ),
            // US-107: the same numbers as a sheet to print, sign and hand out.
            OutlinedButton.icon(
              icon: const Icon(Icons.print_outlined),
              onPressed: () => openFileScreen(context, () async {
                final api = ref.read(sessionApiProvider);
                final files = ref.read(phoneFilesProvider);
                final sheet = await internalMarkSheet(api, offering);
                final logo = sheet.hasLogo ? await collegeLogo(api, offering.staff) : null;
                if (!context.mounted) return;
                final pdf = await internalMarkSheetPdf(context, sheet, logo);
                await files.printPdf(fileName(title, '-internal-mark-sheet'), pdf);
              }),
              label: Text(context.tr('marksheet.open')),
            ),
          ]),
        for (final r in sheet.rows)
          InfoCard(
            title: r.name,
            pill: r.complete ? null : StatusPill(context.tr('internalMarks.incomplete')),
            lines: [
              if (r.rollNumber case final number?) IconLine(Icons.badge_outlined, number),
              FactsCard.plain({
                for (final (i, cell) in r.exams.indexed)
                  '${sheet.exams[i].type}: ${sheet.exams[i].title}': switch (cell.state) {
                    'scored' => switch (cell.supplementary) {
                      final s? =>
                        '${cell.marks} / ${s.outOf} (${context.tr('internalMarks.supplementary')})\n'
                            '${cell.weighted} / ${sheet.exams[i].weightage}',
                      null =>
                        '${cell.marks} / ${sheet.exams[i].outOf}\n${cell.weighted} / ${sheet.exams[i].weightage}',
                    },
                    'absent' => context.tr('internalMarks.absent'),
                    _ => context.tr('internalMarks.notScored'),
                  },
              }),
            ],
            strong: '${r.total} / ${sheet.max}',
          ),
      ],
    );
  }
}
