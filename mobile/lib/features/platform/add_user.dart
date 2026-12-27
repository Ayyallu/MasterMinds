import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/auth_repository.dart';
import '../auth/session.dart';
import '../staff/people.dart';
import '../staff/secret.dart';
import '../staff/students.dart' show PlaceFields;
import 'platform.dart';

final _optionsProvider = FutureProvider.autoDispose
    .family<({List<(int, String)> departments, List<ProgrammeChoice> programmes}), int>(
      (ref, college) async => readJson(
        await ref.read(sessionApiProvider).get('/admin/institutions/$college/user-options'),
        (j) => (
          departments: [for (final d in rowsOf(j['departments'])) (d['id']! as int, d['name']! as String)],
          programmes: readProgrammes(j),
        ),
      ),
    );

/// Adds a staff member or a student to [college] (US-99) and shows how they
/// get in: the link is emailed, or shown once.
Future<void> addCollegeUser(BuildContext context, WidgetRef ref, ManagedCollege college) async {
  Object? answer;
  final result = await showDialog<Sent>(
    context: context,
    builder: (_) => _UserDialog(
      college: college,
      send: (body) async => answer = await ref
          .read(sessionApiProvider)
          .post('/admin/institutions/${college.id}/users', body: body),
    ),
  );
  if (result == null || !context.mounted) return;
  if (result.error case final error?) return showMessage(context, error.message, isError: true);
  final person = answer! as Map<String, Object?>;
  final how = [
    if (person['roll_number'] case final String number)
      '${tr('addCollegeUser.afterSettingAPasswordThe')} ${person['institution_code']} '
          '${tr('addCollegeUser.andRollNumber')} $number.',
  ];
  if (person['token'] case final String token) {
    await showSecret(
      context,
      title: tr('addCollegeUser.userCreated'),
      explain: [
        tr('addCollegeUser.emailWasNotSentGive', {'full_name': '${person['full_name']}'}),
        ...how,
      ].join('\n\n'),
      secret: tokenLink(ref, '/reset-password', token),
    );
  } else {
    await tell(context, tr('addCollegeUser.userCreated'), [
      tr('addCollegeUser.aSetPasswordEmailWas', {'sent_to': '${person['sent_to']}'}),
      ...how,
    ]);
  }
}

class _UserDialog extends ConsumerStatefulWidget {
  const _UserDialog({required this.college, required this.send});
  final ManagedCollege college;
  final Future<void> Function(Map<String, Object?>) send;

  @override
  ConsumerState<_UserDialog> createState() => _UserDialogState();
}

class _UserDialogState extends ConsumerState<_UserDialog> {
  final _name = TextEditingController();
  final _email = TextEditingController();
  final _roll = TextEditingController();
  bool _isStudent = false;
  final Set<String> _roles = {'teacher'};
  int? _department;
  int? _programme;
  int? _batch;
  int? _section;
  int? _semester;

  static const _staffRoles = {
    'teacher': 'addCollegeUser.faculty',
    'institution_admin': 'addCollegeUser.collegeAdmin',
    _reviewer: 'addCollegeUser.centralAcademicReviewerPlatform',
  };
  static const _reviewer = 'central_academic_reviewer';

  @override
  void dispose() {
    _name.dispose();
    _email.dispose();
    _roll.dispose();
    super.dispose();
  }

  String? _check() {
    final email = _email.text.trim();
    if (_name.text.trim().isEmpty) return tr('addCollegeUser.enterThePersonsName');
    if (email.isNotEmpty && !AuthRepository.isEmail(email)) return tr('app.enterEmail');
    if (_isStudent) {
      return _roll.text.trim().isEmpty || _section == null
          ? tr('addCollegeUser.enterTheRollNumberAnd')
          : null;
    }
    if (_roles.isEmpty) return tr('addCollegeUser.chooseAtLeastOneRole');
    return email.isEmpty ? tr('addCollegeUser.staffAccountsNeedAnEmail') : null;
  }

  Map<String, Object?> get _body => {
    'full_name': _name.text.trim(),
    'email': _email.text.trim().isEmpty ? null : _email.text.trim(),
    if (_isStudent) ...{
      'roles': ['student'],
      'roll_number': _roll.text.trim(),
      'programme_id': _programme,
      'batch_id': _batch,
      'section_id': _section,
      'current_semester': _semester,
    } else ...{
      'roles': [..._roles.where((r) => r != _reviewer)],
      'central_reviewer': _roles.contains(_reviewer),
      'department_id': _department,
    },
  };

  @override
  Widget build(BuildContext context) {
    final options = ref.watch(_optionsProvider(widget.college.id));
    return FormDialog(
      title: context.tr('addCollegeUser.addAUserTo', {'name': widget.college.name}),
      confirm: context.tr('addCollegeUser.createUser'),
      keepOnConflict: true,
      check: _check,
      send: () => widget.send(_body),
      children: [
        RadioGroup<bool>(
          groupValue: _isStudent,
          onChanged: (student) => setState(() => _isStudent = student!),
          child: Column(
            children: [
              for (final (student, text) in const [
                (false, 'addCollegeUser.staff'),
                (true, 'addCollegeUser.student'),
              ])
                RadioListTile(value: student, title: Text(context.tr(text)), contentPadding: EdgeInsets.zero),
            ],
          ),
        ),
        TextField(
          controller: _name,
          maxLength: 255,
          textCapitalization: TextCapitalization.words,
          decoration: InputDecoration(labelText: context.tr('addCollegeUser.fullName'), counterText: ''),
        ),
        TextField(
          controller: _email,
          keyboardType: TextInputType.emailAddress,
          autocorrect: false,
          decoration: InputDecoration(
            labelText: context.tr(_isStudent ? 'addCollegeUser.emailOptional' : 'addCollegeUser.email'),
          ),
        ),
        if (options.error case final error? when !options.isLoading)
          Notice(error is ApiException ? error.message : context.tr('app.serverError')),
        if (_isStudent)
          ..._student(context, options.value?.programmes)
        else ...[
          for (final MapEntry(key: role, value: text) in _staffRoles.entries)
            CheckboxListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(context.tr(text)),
              value: _roles.contains(role),
              onChanged: (on) => setState(() => on! ? _roles.add(role) : _roles.remove(role)),
            ),
          ChoiceField<int>(
            label: context.tr('addCollegeUser.departmentOptional'),
            value: _department,
            none: context.tr('addCollegeUser.none'),
            options: options.value?.departments ?? const [],
            onChanged: (id) => setState(() => _department = id),
          ),
        ],
      ],
    );
  }

  List<Widget> _student(BuildContext context, List<ProgrammeChoice>? programmes) {
    final programme = programmes?.where((p) => p.id == _programme).firstOrNull;
    final batch = programme?.batches.where((b) => b.id == _batch).firstOrNull;
    return [
      TextField(
        controller: _roll,
        maxLength: 64,
        autocorrect: false,
        decoration: InputDecoration(labelText: context.tr('addCollegeUser.rollNumber'), counterText: ''),
      ),
      if (programmes != null && programmes.isEmpty)
        Notice(context.tr('addCollegeUser.thisCollegeHasNoProgrammes'), isError: false)
      else if (programmes != null)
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
        ChoiceField<int>(
          label: context.tr('studentForm.semester'),
          value: _semester,
          options: [for (var n = 1; n <= programme!.semesters; n++) (n, '$n')],
          none: context.tr('studentForm.batchSemester', {'n': '${batch.semester ?? ''}'}),
          onChanged: (n) => setState(() => _semester = n),
        ),
    ];
  }
}
