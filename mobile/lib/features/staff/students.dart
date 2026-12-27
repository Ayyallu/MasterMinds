import 'dart:math';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'actions.dart';
import 'labels.dart';
import 'people.dart';
import 'secret.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// Finds, adds and helps students (US-93).
class StudentRecords extends ConsumerStatefulWidget {
  const StudentRecords({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<StudentRecords> createState() => _StudentRecordsState();
}

const StudentFilter _everyone = (
  search: '',
  programmeId: null,
  batchId: null,
  sectionId: null,
  semester: null,
  page: 1,
);

class _StudentRecordsState extends ConsumerState<StudentRecords> with PageActions {
  StudentFilter _filter = _everyone;

  Staff get _staff => widget.session.staff;
  String get _path => '/institutions/${_staff.collegeId}/students';

  @override
  void reload() => ref.invalidate(studentsProvider);

  void _page(int page) => setState(
    () => _filter = (
      search: _filter.search,
      programmeId: _filter.programmeId,
      batchId: _filter.batchId,
      sectionId: _filter.sectionId,
      semester: _filter.semester,
      page: page,
    ),
  );

  void _search(String text) => setState(
    () => _filter = (
      search: text.trim(),
      programmeId: _filter.programmeId,
      batchId: _filter.batchId,
      sectionId: _filter.sectionId,
      semester: _filter.semester,
      page: 1,
    ),
  );

  Future<void> _openFilters() async {
    final chosen = await showDialog<StudentFilter>(
      context: context,
      builder: (_) => _FilterDialog(staff: _staff, filter: _filter),
    );
    if (chosen != null && mounted) setState(() => _filter = chosen);
  }

  /// Adds a student, or changes [student].
  Future<void> _edit([Student? student]) async {
    Object? answer;
    final result = await showDialog<Sent>(
      context: context,
      builder: (_) => _StudentDialog(
        staff: _staff,
        student: student,
        send: (body) async {
          answer = student == null
              ? await api.post(_path, body: body)
              : await api.put('$_path/${student.id}', body: body);
        },
      ),
    );
    if (!mounted || !sent(result)) return;
    switch (answer) {
      case {'token': final String token, 'full_name': final String name}:
        await showSecret(
          context,
          title: tr('studentForm.studentAdded'),
          explain: '$name\n${tr('adminReset.giveLink')}',
          secret: tokenLink(ref, '/reset-password', token),
        );
      case {'sent_to': final String email}:
        showMessage(context, tr('adminPeople.passwordLinkEmailedToIt', {'v': email}));
      case {'stale_registrations': final int stale, 'offerings_not_registered': final int missing}
          when stale + missing > 0:
        await tell(context, tr('studentForm.saved'), [
          if (stale > 0) tr('studentForm.stale', {'n': '$stale'}),
          if (missing > 0)
            tr('studentForm.missing', {
              'n': '$missing',
              'button': tr('adminCourses.registerNewSectionStudents'),
            }),
        ]);
      default:
        showMessage(context, tr('studentForm.saved'));
    }
  }

  Future<void> _reset(Student student) => resetPassword(
    context,
    ref,
    path: '$_path/${student.id}/reset-password',
    name: student.name,
    ended: sent,
  );

  @override
  Widget build(BuildContext context) {
    final provider = studentsProvider((staff: _staff, filter: _filter));
    final state = ref.watch(provider);
    final page = state.value;
    final pages = page == null ? 1 : max(1, (page.total / page.pageSize).ceil());
    final set = [_filter.programmeId, _filter.batchId, _filter.sectionId, _filter.semester].nonNulls.length;
    return ListPage<Student>(
      title: context.tr('adminPeople.students'),
      state: state.whenData((p) => p.students),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/people',
      empty: context.tr('cohorts.noStudentsFound'),
      add: (context.tr('studentForm.addStudent'), _edit),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 12,
        children: [
          TextField(
            maxLength: 100,
            textInputAction: TextInputAction.search,
            decoration: InputDecoration(
              labelText: context.tr('cohorts.nameRollNumberOrEmail'),
              prefixIcon: const Icon(Icons.search),
              counterText: '',
            ),
            onSubmitted: _search,
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              FilterButton(count: set, onPressed: _openFilters),
              OutlinedButton.icon(
                icon: const Icon(Icons.upload_file_outlined),
                onPressed: () => context.push('/staff/people/import'),
                label: Text(context.tr('cohorts.import')),
              ),
            ],
          ),
          if (page != null)
            Text(context.tr('cohorts.studentS', {'total': '${page.total}'}), style: mutedText(context)),
        ],
      ),
      footer: pages == 1 ? null : PageButtons(page: _filter.page, pages: pages, onPage: _page),
      row: (s) => InfoCard(
        key: ValueKey(s.id),
        title: s.name,
        menu: MoreMenu(enabled: busy == null, {
          'studentForm.edit': () => _edit(s),
          'adminReset.button': () => _reset(s),
          'extraTime.button': () => showDialog<void>(
            context: context,
            builder: (_) => _ExtraTimeDialog(staff: _staff, student: s),
          ),
        }),
        lines: [
          if (s.rollNumber case final number?) IconLine(Icons.badge_outlined, number),
          if (s.email case final email?) IconLine(Icons.mail_outline, email),
          if (s.programme != null || s.batch != null)
            IconLine(
              Icons.school_outlined,
              joinParts(context, [
                ?s.programme,
                ?s.batch,
                ?s.section,
                if (s.semester case final n?) context.tr('cohorts.semester', {'n': '$n'}),
              ]),
            ),
          if (s.status != 'active') Text(memberStatusText(context, s.status), style: mutedText(context)),
        ],
      ),
    );
  }
}

/// Asks how, then resets the password and shows the link or password once.
Future<void> resetPassword(
  BuildContext context,
  WidgetRef ref, {
  required String path,
  required String name,
  required bool Function(Sent?) ended,
}) async {
  Object? answer;
  String? password;
  final result = await showDialog<Sent>(
    context: context,
    builder: (_) => _ResetDialog(
      name: name,
      send: (reason, chosen) async {
        password = chosen;
        answer = await ref
            .read(sessionApiProvider)
            .post(path, body: {'reason': reason, 'new_password': ?chosen});
      },
    ),
  );
  if (!ended(result) || !context.mounted) return;
  final title = tr('adminReset.doneTitle', {'name': name});
  if (password case final password?) {
    await showSecret(context, title: title, explain: tr('adminReset.givePassword'), secret: password);
  } else if (answer case {'token': final String token}) {
    await showSecret(
      context,
      title: title,
      explain: tr('adminReset.giveLink'),
      secret: tokenLink(ref, '/reset-password', token),
    );
  } else {
    final to = answer is Map ? (answer! as Map)['sent_to'] : null;
    showMessage(context, tr('adminReset.linkEmailed', {'sent_to': '${to ?? ''}'}));
  }
}

class _ResetDialog extends StatefulWidget {
  const _ResetDialog({required this.name, required this.send});
  final String name;
  final Future<void> Function(String reason, String? password) send;

  @override
  State<_ResetDialog> createState() => _ResetDialogState();
}

class _ResetDialogState extends State<_ResetDialog> {
  bool _set = false;
  final _password = TextEditingController();
  final _reason = TextEditingController();

  @override
  void dispose() {
    _password.dispose();
    _reason.dispose();
    super.dispose();
  }

  /// 12 characters without look-alikes (0/O, 1/l/I), as on the website.
  void _generate() {
    const characters = 'ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789';
    final random = Random.secure();
    _password.text = [for (var i = 0; i < 12; i++) characters[random.nextInt(characters.length)]].join();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminReset.title', {'name': widget.name}),
    confirm: context.tr('adminReset.button'),
    check: () => _set && _password.text.length < 8
        ? tr('adminReset.newHint')
        : _reason.text.trim().length < 3
        ? tr('app.reasonRequired')
        : null,
    send: () => widget.send(_reason.text.trim(), _set ? _password.text : null),
    children: [
      Text(context.tr('adminReset.explain')),
      RadioGroup<bool>(
        groupValue: _set,
        onChanged: (set) => setState(() => _set = set ?? false),
        child: Column(
          children: [
            for (final (value, key) in const [(false, 'adminReset.byLink'), (true, 'adminReset.bySetting')])
              RadioListTile(value: value, title: Text(context.tr(key)), contentPadding: EdgeInsets.zero),
          ],
        ),
      ),
      if (_set) ...[
        TextField(
          controller: _password,
          maxLength: 128,
          autocorrect: false,
          enableSuggestions: false,
          decoration: InputDecoration(
            labelText: context.tr('adminReset.newPassword'),
            helperText: context.tr('adminReset.newHint'),
            helperMaxLines: 3,
            counterText: '',
          ),
        ),
        OutlinedButton(onPressed: _generate, child: Text(context.tr('adminReset.generate'))),
      ],
      TextField(
        controller: _reason,
        minLines: 2,
        maxLines: 5,
        maxLength: 500,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('adminReset.reason'),
          helperText: context.tr('adminReset.reasonHint'),
          helperMaxLines: 3,
        ),
      ),
    ],
  );
}

/// Programme, batch and section below each other; a change clears what
/// depends on it.
class PlaceFields extends StatelessWidget {
  const PlaceFields({
    super.key,
    required this.programmes,
    required this.programme,
    required this.batch,
    required this.section,
    required this.onChanged,
    this.none,
  });
  final List<ProgrammeChoice> programmes;
  final int? programme;
  final int? batch;
  final int? section;
  final void Function(int? programme, int? batch, int? section) onChanged;

  /// The text for no choice; without it a choice is needed.
  final String? none;

  @override
  Widget build(BuildContext context) {
    final batches = programmes.where((p) => p.id == programme).firstOrNull?.batches ?? const <BatchChoice>[];
    final sections = batches.where((b) => b.id == batch).firstOrNull?.sections ?? const <(int, String)>[];
    return Column(
      spacing: 16,
      children: [
        ChoiceField<int>(
          label: context.tr('studentForm.programme'),
          value: programme,
          options: [for (final p in programmes) (p.id, p.name)],
          none: none,
          onChanged: (id) => onChanged(id, null, null),
        ),
        ChoiceField<int>(
          label: context.tr('studentForm.batch'),
          value: batch,
          options: [for (final b in batches) (b.id, b.name)],
          none: none,
          onChanged: programme == null ? null : (id) => onChanged(programme, id, null),
        ),
        ChoiceField<int>(
          label: context.tr('studentForm.section'),
          value: section,
          options: sections,
          none: none,
          onChanged: batch == null ? null : (id) => onChanged(programme, batch, id),
        ),
      ],
    );
  }
}

class _FilterDialog extends ConsumerStatefulWidget {
  const _FilterDialog({required this.staff, required this.filter});
  final Staff staff;
  final StudentFilter filter;

  @override
  ConsumerState<_FilterDialog> createState() => _FilterDialogState();
}

class _FilterDialogState extends ConsumerState<_FilterDialog> {
  late var _programme = widget.filter.programmeId;
  late var _batch = widget.filter.batchId;
  late var _section = widget.filter.sectionId;
  late var _semester = widget.filter.semester;

  void _close({bool clear = false}) => Navigator.pop<StudentFilter>(context, (
    search: widget.filter.search,
    programmeId: clear ? null : _programme,
    batchId: clear ? null : _batch,
    sectionId: clear ? null : _section,
    semester: clear ? null : _semester,
    page: 1,
  ));

  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: Text(context.tr('app.filters')),
    content: SizedBox(
      width: 440,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        spacing: 16,
        children: [
          PlaceFields(
            programmes: ref.watch(placesProvider(widget.staff)).value ?? const [],
            programme: _programme,
            batch: _batch,
            section: _section,
            none: context.tr('cohorts.any'),
            onChanged: (programme, batch, section) => setState(() {
              _programme = programme;
              _batch = batch;
              _section = section;
            }),
          ),
          ChoiceField(
            label: context.tr('studentForm.semester'),
            value: _semester,
            options: [for (var n = 1; n <= 12; n++) (n, '$n')],
            none: context.tr('cohorts.any'),
            onChanged: (n) => setState(() => _semester = n),
          ),
        ],
      ),
    ),
    actions: [
      TextButton(onPressed: () => _close(clear: true), child: Text(context.tr('app.clearFilters'))),
      FilledButton(onPressed: _close, child: Text(context.tr('cohorts.find'))),
    ],
  );
}

class _StudentDialog extends ConsumerStatefulWidget {
  const _StudentDialog({required this.staff, required this.student, required this.send});
  final Staff staff;
  final Student? student;
  final Future<void> Function(Map<String, Object?> body) send;

  @override
  ConsumerState<_StudentDialog> createState() => _StudentDialogState();
}

class _StudentDialogState extends ConsumerState<_StudentDialog> {
  late final _name = TextEditingController(text: widget.student?.name);
  late final _roll = TextEditingController(text: widget.student?.rollNumber);
  late final _email = TextEditingController(text: widget.student?.email);
  late var _programme = widget.student?.programmeId;
  late var _batch = widget.student?.batchId;
  late var _section = widget.student?.sectionId;
  late var _semester = widget.student?.semester;

  /// A placement of the old model cannot be chosen any more.
  bool get _migrated => widget.student?.programmeId != null && widget.student?.programme == null;

  @override
  void initState() {
    super.initState();
    if (_migrated) _programme = _batch = _section = _semester = null;
  }

  @override
  void dispose() {
    _name.dispose();
    _roll.dispose();
    _email.dispose();
    super.dispose();
  }

  String? _check() {
    if (_name.text.trim().isEmpty) return tr('app.nameNeeded');
    if (_roll.text.trim().isEmpty) return tr('app.rollNumberNeeded');
    return _programme == null || _batch == null || _section == null ? tr('app.placeNeeded') : null;
  }

  @override
  Widget build(BuildContext context) {
    final places = ref.watch(placesProvider(widget.staff));
    final programmes = places.value ?? const [];
    final programme = programmes.where((p) => p.id == _programme).firstOrNull;
    final batch = programme?.batches.where((b) => b.id == _batch).firstOrNull;
    final locked = widget.student?.email != null;
    return FormDialog(
      title: context.tr(widget.student == null ? 'studentForm.addStudent' : 'studentForm.editStudent'),
      confirm: context.tr('studentForm.save'),
      keepOnConflict: true, // a roll number in use
      check: _check,
      send: () => widget.send({
        'full_name': _name.text.trim(),
        'roll_number': _roll.text.trim(),
        'email': _email.text.trim().isEmpty ? null : _email.text.trim(),
        'programme_id': _programme,
        'batch_id': _batch,
        'section_id': _section,
        'current_semester': _semester,
      }),
      children: [
        if (_migrated) Notice(context.tr('studentForm.migratedNote'), isError: false),
        TextField(
          controller: _name,
          maxLength: 255,
          textCapitalization: TextCapitalization.words,
          decoration: InputDecoration(labelText: context.tr('studentForm.fullName'), counterText: ''),
        ),
        TextField(
          controller: _roll,
          maxLength: 64,
          autocorrect: false,
          decoration: InputDecoration(labelText: context.tr('studentForm.rollNumber'), counterText: ''),
        ),
        TextField(
          controller: _email,
          readOnly: locked,
          keyboardType: TextInputType.emailAddress,
          autocorrect: false,
          decoration: InputDecoration(
            labelText: context.tr('studentForm.email'),
            helperText: locked ? context.tr('studentForm.emailLocked') : null,
            helperMaxLines: 3,
          ),
        ),
        if (places.error case final error? when !places.isLoading)
          Notice(error is ApiException ? error.message : context.tr('app.serverError'))
        else if (places.hasValue && programmes.isEmpty)
          Notice(context.tr('studentForm.noProgrammes'), isError: false)
        else
          PlaceFields(
            programmes: programmes,
            programme: _programme,
            batch: _batch,
            section: _section,
            onChanged: (programme, batch, section) => setState(() {
              if (batch != _batch) _semester = null;
              _programme = programme;
              _batch = batch;
              _section = section;
            }),
          ),
        if (batch != null)
          ChoiceField(
            label: context.tr('studentForm.semester'),
            value: _semester,
            options: [for (var n = 1; n <= programme!.semesters; n++) (n, '$n')],
            none: context.tr('studentForm.batchSemester', {'n': '${batch.semester ?? ''}'}),
            onChanged: (n) => setState(() => _semester = n),
          ),
      ],
    );
  }
}

class _ExtraTimeDialog extends ConsumerStatefulWidget {
  const _ExtraTimeDialog({required this.staff, required this.student});
  final Staff staff;
  final Student student;

  @override
  ConsumerState<_ExtraTimeDialog> createState() => _ExtraTimeDialogState();
}

class _ExtraTimeDialogState extends ConsumerState<_ExtraTimeDialog> with PageActions {
  final _percent = TextEditingController(text: '25');
  int? _exam;

  String get _path => '/institutions/${widget.staff.collegeId}/accommodations';

  @override
  void reload() => ref.invalidate(extraTimeProvider);

  @override
  void dispose() {
    _percent.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final rows = ref.watch(extraTimeProvider((staff: widget.staff, studentId: widget.student.id)));
    final exams = ref.watch(staffExamsProvider(widget.staff)).value ?? const [];
    final all = context.tr('extraTime.allExams');
    return FormDialog(
      title: context.tr('extraTime.title', {'name': widget.student.name}),
      confirm: context.tr('extraTime.save'),
      check: () {
        final percent = int.tryParse(_percent.text) ?? 0;
        return percent < 1 || percent > 200 ? tr('extraTime.percentRange') : null;
      },
      send: () async {
        await api.put(
          _path,
          body: {
            'student_user_id': widget.student.id,
            'exam_id': _exam,
            'extra_percent': int.parse(_percent.text),
          },
        );
        if (context.mounted) showMessage(context, tr('extraTime.saved'));
      },
      children: [
        Text(context.tr('extraTime.explain'), style: mutedText(context)),
        ...switch (rows) {
          AsyncValue(:final error?, isLoading: false) => [
            Notice(error is ApiException ? error.message : context.tr('app.serverError')),
          ],
          AsyncValue(:final value?) when value.isEmpty => [Text(context.tr('extraTime.none'))],
          AsyncValue(:final value?) => [
            for (final row in value)
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${row.exam ?? all}: +${row.percent}%'
                      '${row.minutes == null ? '' : ' (${context.tr('extraTime.minutes', {'n': '${row.minutes}'})})'}',
                    ),
                  ),
                  IconButton(
                    tooltip: context.tr('extraTime.removeFor', {'what': row.exam ?? all}),
                    icon: const Icon(Icons.delete_outline),
                    onPressed: busy != null
                        ? null
                        : () => act(row.id, () => api.delete('$_path/${row.id}'), done: 'extraTime.removed'),
                  ),
                ],
              ),
          ],
          _ => [const PageLoading()],
        },
        ChoiceField(
          label: context.tr('extraTime.exam'),
          value: _exam,
          options: [
            for (final e in exams)
              if (!const {'cancelled', 'archived'}.contains(e.status)) (e.id, e.title),
          ],
          none: all,
          onChanged: (id) => setState(() => _exam = id),
        ),
        TextField(
          controller: _percent,
          keyboardType: TextInputType.number,
          inputFormatters: [FilteringTextInputFormatter.allow(RegExp('[0-9]'))],
          maxLength: 3,
          decoration: InputDecoration(labelText: context.tr('extraTime.percentLabel'), counterText: ''),
        ),
      ],
    );
  }
}
