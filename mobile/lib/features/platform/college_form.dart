import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/auth_repository.dart';
import '../auth/session.dart';
import '../staff/secret.dart';
import 'platform.dart';

/// Tells how the first College Admin gets in: by email, or with a password
/// that is shown only now (US-98).
Future<void> showFirstAdmin(BuildContext context, Object? answer) async {
  final (:email, :password, :sent) = readJson(
    answer,
    (j) => (
      email: j['admin_email']! as String,
      password: j['admin_temp_password'] as String?,
      sent: j['admin_setup_email_sent'] == true,
    ),
  );
  if (password != null) {
    await showSecret(
      context,
      title: tr('adminInstitutionsNew.institutionCreated'),
      explain:
          '${tr('adminInstitutionsNew.adminSignInEmail')} $email\n\n'
          '${tr('adminInstitutionsNew.shareTheAdminCredentialsSecurely')} '
          '${tr('adminRegistrations.shareThisSecurelyItIs')}',
      secret: password,
    );
  } else {
    await tell(context, tr('adminInstitutionsNew.institutionCreated'), [
      if (sent)
        tr('adminInstitutionsNew.weEmailedALinkTo', {'admin_email': email})
      else
        '${tr('adminInstitutionsNew.adminSignInEmail')} $email',
    ]);
  }
}

/// A new college with its first admin, or the profile of an existing one. The
/// page returns the server's answer for a new one.
class CollegeForm extends ConsumerStatefulWidget {
  const CollegeForm({super.key, this.college});
  final ManagedCollege? college;

  @override
  ConsumerState<CollegeForm> createState() => _CollegeFormState();
}

class _CollegeFormState extends ConsumerState<CollegeForm> {
  static const _required = {
    'name': 'institution.institutionName2',
    'email': 'institution.officialEmail2',
    'phone': 'institution.phone',
    'address_line1': 'institution.addressLine12',
    'city': 'institution.city2',
    'state': 'institution.state',
    'postal_code': 'institution.postalCode2',
    'country': 'institution.country2',
  };
  static const _optional = {
    'affiliation': 'institution.boardAffiliation',
    'head_name': 'institution.headOfInstitution',
    'website': 'institution.website',
    'address_line2': 'institution.addressLine2',
  };

  late final Map<String, TextEditingController> _fields = {
    for (final name in [
      ..._required.keys,
      ..._optional.keys,
      'established_year',
      if (_isNew) ...['code', 'admin_full_name', 'admin_email', 'admin_password'],
    ])
      name: TextEditingController(text: widget.college?.text(name) ?? '')..addListener(_changed),
  };
  late String? _type = widget.college?.text('institution_type');
  late String _zone = widget.college?.text('time_zone') ?? 'Asia/Kolkata';
  bool _touched = false;

  bool get _isNew => widget.college == null;
  String _text(String name) => _fields[name]!.text.trim();

  void _changed() {
    if (!_touched) setState(() => _touched = true);
  }

  @override
  void dispose() {
    for (final field in _fields.values) {
      field.dispose();
    }
    super.dispose();
  }

  String? _check() {
    for (final MapEntry(key: name, value: label) in {
      ..._required,
      if (_isNew) ...{
        'code': 'institution.institutionCode2',
        'admin_full_name': 'institution.adminFullName',
        'admin_email': 'institution.adminEmail',
      },
    }.entries) {
      if (_text(name).isEmpty) return tr('app.fieldRequired', {'field': tr(label)});
    }
    if (_type == null) return tr('app.fieldRequired', {'field': tr('institution.institutionType')});
    if (!AuthRepository.isEmail(_text('email')) || _isNew && !AuthRepository.isEmail(_text('admin_email'))) {
      return tr('app.enterEmail');
    }
    if (_isNew && !RegExp(r'^[A-Za-z0-9][A-Za-z0-9_-]{1,63}$').hasMatch(_text('code'))) {
      return tr('institution.studentsUseThisCodeTo');
    }
    if (_isNew && _fields['admin_password']!.text.isNotEmpty && _fields['admin_password']!.text.length < 8) {
      return tr('app.passwordLength');
    }
    return _text('established_year').isEmpty
        ? null
        : wholeNumberProblem(
            tr('institution.establishedYear'),
            _text('established_year'),
            min: 1000,
            max: DateTime.now().year,
          );
  }

  Future<void> _send() async {
    String? orNull(String name) => _text(name).isEmpty ? null : _text(name);
    final body = <String, Object?>{
      for (final name in _required.keys) name: _text(name),
      for (final name in _optional.keys) name: orNull(name),
      'institution_type': _type,
      'established_year': int.tryParse(_text('established_year')),
      'time_zone': _zone,
      if (_isNew) ...{
        'code': _text('code').toUpperCase(),
        'admin_full_name': _text('admin_full_name'),
        'admin_email': _text('admin_email'),
        'admin_password': _fields['admin_password']!.text.isEmpty ? null : _fields['admin_password']!.text,
      },
    };
    final api = ref.read(sessionApiProvider);
    if (widget.college case final college?) {
      await api.put('/admin/institutions/${college.id}', body: body);
      if (mounted) showMessage(context, tr('app.saved'));
    } else {
      final answer = await api.post('/admin/institutions', body: body);
      if (mounted) Navigator.pop(context, answer);
      return;
    }
    if (mounted) Navigator.pop(context);
  }

  Widget _field(String name, String label, {TextInputType? keyboard, String? help, int max = 255}) =>
      TextField(
        controller: _fields[name],
        keyboardType: keyboard,
        maxLength: max,
        textCapitalization: name == 'code' ? TextCapitalization.characters : TextCapitalization.none,
        autocorrect: keyboard == null && name != 'code',
        decoration: InputDecoration(
          labelText: context.tr(label),
          helperText: help == null ? null : context.tr(help),
          helperMaxLines: 3,
          counterText: '',
        ),
      );

  @override
  Widget build(BuildContext context) => FormPage(
    title: _isNew ? context.tr('adminInstitutions.newInstitution') : widget.college!.name,
    confirm: context.tr(_isNew ? 'adminInstitutionsNew.createInstitution' : 'adminAiBudgets.save'),
    unsaved: _touched,
    check: _check,
    send: _send,
    children: [
      PageHeading(context.tr('institution.basicDetails')),
      _field('name', _required['name']!),
      if (_isNew)
        _field('code', 'institution.institutionCode2', help: 'institution.studentsUseThisCodeTo', max: 64)
      else
        Text(
          '${context.tr('institution.institutionCode2')}: ${widget.college!.code}\n'
          '${context.tr('institution.theSignInCodeCant')}',
          style: mutedText(context),
        ),
      ChoiceField<String>(
        label: context.tr('institution.institutionType'),
        value: _type,
        options: [
          if (_type == 'school') ('school', collegeTypeText(context, 'school')),
          for (final type in collegeTypes.keys) (type, collegeTypeText(context, type)),
        ],
        onChanged: (type) => setState(() {
          _type = type;
          _touched = true;
        }),
      ),
      _field('affiliation', _optional['affiliation']!, help: 'institution.eGAnnaUniversityAicte'),
      _field('established_year', 'institution.establishedYear', keyboard: TextInputType.number, max: 4),
      _field('head_name', _optional['head_name']!),
      PageHeading(context.tr('institution.contact')),
      _field('email', _required['email']!, keyboard: TextInputType.emailAddress, max: 320),
      _field('phone', _required['phone']!, keyboard: TextInputType.phone, max: 32),
      _field('website', _optional['website']!, keyboard: TextInputType.url),
      PageHeading(context.tr('institution.address')),
      _field('address_line1', _required['address_line1']!),
      _field('address_line2', _optional['address_line2']!),
      _field('city', _required['city']!, max: 128),
      _field('state', _required['state']!, max: 128),
      _field('postal_code', _required['postal_code']!, max: 32),
      _field('country', _required['country']!, max: 128),
      PickField(
        label: context.tr('institution.timeZone'),
        value: _zone,
        onTap: () async {
          final zone = await pickOne(
            context,
            title: tr('institution.timeZone'),
            items: knownZones.keys.toList(),
            label: (z) => z,
          );
          if (zone != null && mounted) {
            setState(() {
              _zone = zone;
              _touched = true;
            });
          }
        },
      ),
      if (_isNew) ...[
        PageHeading(context.tr('institution.institutionAdmin')),
        Text(context.tr('institution.theFirstAdministratorAccountFor'), style: mutedText(context)),
        _field('admin_full_name', 'institution.adminFullName'),
        _field('admin_email', 'institution.adminEmail', keyboard: TextInputType.emailAddress, max: 320),
        TextField(
          controller: _fields['admin_password'],
          obscureText: true,
          autocorrect: false,
          enableSuggestions: false,
          autofillHints: null,
          decoration: InputDecoration(
            labelText: context.tr('institution.initialPassword'),
            helperText: context.tr('institution.optionalAtLeast8Characters'),
            helperMaxLines: 3,
          ),
        ),
      ],
    ],
  );
}
