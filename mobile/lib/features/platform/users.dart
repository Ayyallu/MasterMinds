import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../staff/actions.dart';
import '../staff/secret.dart';
import '../staff/staff.dart' show readTime;
import '../staff/staff_lists.dart';
import '../staff/students.dart' show resetPassword;
import 'platform.dart';

const _roles = {
  'super_admin': 'adminUsers.superAdmin',
  'central_academic_reviewer': 'adminUsers.centralReviewer',
  'institution_admin': 'adminUsers.collegeAdmin',
  'teacher': 'adminUsers.faculty',
  'student': 'adminUsers.student',
};

typedef _Place = ({int id, String code, String? rollNumber, String status, List<String> roles});
typedef _User = ({
  int id,
  String name,
  String? email,
  String status,
  bool isSuperAdmin,
  List<String> platformRoles,
  List<_Place> colleges,
});
typedef _Search = ({String text, int? college, String? role, String? status, int page});

final _usersProvider = FutureProvider.autoDispose
    .family<({List<_User> users, int total, int pages}), _Search>(
      (ref, s) async => readJson(
        await ref
            .read(sessionApiProvider)
            .get(
              '/admin/users',
              query: {
                if (s.text.isNotEmpty) 'q': s.text,
                if (s.college != null) 'institution_id': '${s.college}',
                'role': ?s.role,
                'status': ?s.status,
                'page': '${s.page}',
              },
            ),
        (j) => (
          total: j['total']! as int,
          pages: j['pages']! as int,
          users: [
            for (final u in rowsOf(j['items']))
              (
                id: u['id']! as int,
                name: u['full_name']! as String,
                email: u['email'] as String?,
                status: u['status']! as String,
                isSuperAdmin: u['is_super_admin']! as bool,
                platformRoles: (u['platform_roles']! as List<Object?>).cast<String>(),
                colleges: [
                  for (final c in rowsOf(u['colleges']))
                    (
                      id: c['institution_id']! as int,
                      code: c['code']! as String,
                      rollNumber: c['roll_number'] as String?,
                      status: c['membership_status']! as String,
                      roles: (c['roles']! as List<Object?>).cast<String>(),
                    ),
                ],
              ),
          ],
        ),
      ),
    );

/// Finds any account and helps with it (US-99). Every search and action is
/// in the audit log.
class Users extends ConsumerStatefulWidget {
  const Users({super.key, required this.session});
  final SignedInPlatform session;

  @override
  ConsumerState<Users> createState() => _UsersState();
}

class _UsersState extends ConsumerState<Users> with PageActions {
  final _text = TextEditingController();
  int? _college;
  String? _role;
  String? _status;
  _Search? _search;
  String? _wrong;

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  void reload() => ref.invalidate(_usersProvider);

  void _find() {
    FocusScope.of(context).unfocus();
    final text = _text.text.trim();
    setState(() {
      _wrong = text.length == 1 ? tr('adminUsers.enterAtLeast2Characters') : null;
      if (_wrong == null) _search = (text: text, college: _college, role: _role, status: _status, page: 1);
    });
  }

  Future<void> _switch(_User u) async {
    final off = u.status != 'disabled';
    sent(
      await askReason(
        context,
        title: tr(off ? 'adminUsers.disable3' : 'adminUsers.enable3', {'full_name': u.name}),
        body: tr(off ? 'adminUsers.theyAreSignedOutEverywhere' : 'adminUsers.theyCanSignInAgain'),
        helper: tr('adminUsers.recordedInTheAuditLog'),
        confirm: tr(off ? 'adminUsers.disableAccount' : 'adminUsers.enableAccount'),
        send: (reason) =>
            api.post('/admin/users/${u.id}/${off ? 'disable' : 'enable'}', body: {'reason': reason}),
      ),
      done: 'app.saved',
    );
  }

  Future<void> _link(_User u) async {
    if (!await askFirst(
      context,
      title: tr('adminUsers.sendAccessLinkTo', {'full_name': u.name}),
      body: u.email ?? tr('adminUsers.noEmail'),
      confirm: tr('adminUsers.sendAccessLink'),
    )) {
      return;
    }
    final answer = await act(u.id, () => api.post('/admin/users/${u.id}/access-link'));
    if (answer is! Map<String, Object?> || !mounted) return;
    if (answer['token'] case final String token) {
      final until = readTime(answer['expires_at']);
      await showSecret(
        context,
        title: tr('adminUsers.accessLinkFor', {'full_name': u.name}),
        explain: [
          tr('adminUsers.theLinkCouldNotBe'),
          if (until != null) tr('adminUsers.worksOnceAndExpiresOn', {'v': showTime(context, until)}),
        ].join(' '),
        secret: tokenLink(ref, '/reset-password', token),
      );
    } else {
      showMessage(context, tr('adminUsers.accessLinkEmailedTo', {'sent_to': '${answer['sent_to']}'}));
    }
  }

  Future<void> _changeRoles(_User u, _Place place) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _RolesDialog(
        user: u,
        place: place,
        send: (roles, reason) => api.put(
          '/admin/users/${u.id}/roles',
          body: {'institution_id': place.id, 'roles': roles, 'reason': reason},
        ),
      ),
    ),
    done: 'app.saved',
  );

  @override
  Widget build(BuildContext context) {
    final search = _search;
    final colleges = ref.watch(managedCollegesProvider).value ?? const [];
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('adminUsers.users'))),
      body: SafeArea(
        child: LoadedList<({List<_User> users, int total, int pages})?>(
          state: search == null ? const AsyncData(null) : ref.watch(_usersProvider(search)),
          refresh: () async => search == null ? null : ref.refresh(_usersProvider(search).future),
          header: [
            TextField(
              controller: _text,
              textInputAction: TextInputAction.search,
              onSubmitted: (_) => _find(),
              autocorrect: false,
              decoration: InputDecoration(
                prefixIcon: const Icon(Icons.search),
                labelText: context.tr('adminUsers.nameEmailOrRollNumber'),
              ),
            ),
            ChoiceField<int>(
              label: context.tr('adminUsers.college'),
              value: _college,
              none: context.tr('adminUsers.allColleges'),
              options: [for (final c in colleges) (c.id, '${c.name} (${c.code})')],
              onChanged: (id) => setState(() => _college = id),
            ),
            ChoiceField<String>(
              label: context.tr('adminUsers.role'),
              value: _role,
              none: context.tr('adminUsers.anyRole'),
              options: [for (final MapEntry(:key, :value) in _roles.entries) (key, context.tr(value))],
              onChanged: (role) => setState(() => _role = role),
            ),
            ChoiceField<String>(
              label: context.tr('adminUsers.status'),
              value: _status,
              none: context.tr('adminUsers.anyStatus'),
              options: [
                for (final s in const ['active', 'disabled', 'pending']) (s, accountStatusText(context, s)),
              ],
              onChanged: (status) => setState(() => _status = status),
            ),
            if (_wrong case final wrong?) Notice(wrong),
            FilledButton(onPressed: _find, child: Text(context.tr('adminUsers.search'))),
          ],
          content: (found) => found == null
              ? [Text(context.tr('adminUsers.searchByPartOfA'), style: mutedText(context))]
              : [
                  if (found.users.isEmpty) Text(context.tr('adminUsers.noUsersMatch')),
                  for (final u in found.users) _card(context, u),
                  if (found.pages > 1)
                    PageButtons(
                      page: search!.page,
                      pages: found.pages,
                      onPage: (page) => setState(
                        () => _search = (
                          text: search.text,
                          college: search.college,
                          role: search.role,
                          status: search.status,
                          page: page,
                        ),
                      ),
                    ),
                ],
        ),
      ),
    );
  }

  Widget _card(BuildContext context, _User u) {
    String roles(List<String> all) =>
        all.map((r) => _roles[r] == null ? r : context.tr(_roles[r]!)).join(', ');
    final isMe = u.id == widget.session.me.id;
    final staffIn = u.colleges.where((c) => !c.roles.contains('student')).toList();
    return InfoCard(
      key: ValueKey(u.id),
      title: u.name,
      pill: StatusPill(accountStatusText(context, u.status), live: u.status == 'active'),
      menu: isMe
          ? null
          : MoreMenu({
              if (u.status == 'active' && !u.isSuperAdmin) ...{
                'adminUsers.sendAccessLink': () => _link(u),
                'adminReset.button': () => resetPassword(
                  context,
                  ref,
                  path: '/admin/users/${u.id}/reset-password',
                  name: u.name,
                  ended: sent,
                ),
              },
              if (staffIn.isNotEmpty)
                'adminUsers.changeRoles': () async {
                  final place = staffIn.length == 1
                      ? staffIn.single
                      : await pickOne(
                          context,
                          title: tr('adminUsers.college'),
                          items: staffIn,
                          label: (c) => c.code,
                        );
                  if (place != null && mounted) await _changeRoles(u, place);
                },
              u.status == 'disabled' ? 'adminUsers.enable' : 'adminUsers.disable': () => _switch(u),
            }, enabled: busy == null),
      lines: [
        IconLine(Icons.mail_outline, u.email ?? context.tr('adminUsers.noEmail')),
        if (u.platformRoles.isNotEmpty)
          Text(context.tr('adminUsers.platform', {'v': roles(u.platformRoles)})),
        for (final c in u.colleges)
          IconLine(
            Icons.account_balance_outlined,
            joinParts(context, [
              c.code,
              c.roles.isEmpty ? context.tr('adminUsers.noRole') : roles(c.roles),
              if (c.rollNumber case final number?) context.tr('adminUsers.roll', {'roll_number': number}),
              if (c.status != 'active') accountStatusText(context, c.status),
            ]),
          ),
        if (isMe) Text(context.tr('adminUsers.thisIsYou'), style: mutedText(context)),
      ],
    );
  }
}

class _RolesDialog extends StatefulWidget {
  const _RolesDialog({required this.user, required this.place, required this.send});
  final _User user;
  final _Place place;
  final Future<void> Function(List<String> roles, String reason) send;

  @override
  State<_RolesDialog> createState() => _RolesDialogState();
}

class _RolesDialogState extends State<_RolesDialog> {
  late final Set<String> _chosen = widget.place.roles.toSet();
  final _reason = TextEditingController();

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminUsers.rolesOfIn', {'full_name': widget.user.name, 'code': widget.place.code}),
    confirm: context.tr('adminUsers.saveRoles'),
    check: () => _chosen.isEmpty
        ? tr('adminUsers.chooseAtLeastOneRole')
        : _reason.text.trim().length < 3
        ? tr('app.reasonRequired')
        : null,
    send: () => widget.send([..._chosen], _reason.text.trim()),
    children: [
      for (final role in const ['teacher', 'institution_admin'])
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(context.tr(_roles[role]!)),
          value: _chosen.contains(role),
          onChanged: (on) => setState(() => on! ? _chosen.add(role) : _chosen.remove(role)),
        ),
      TextField(
        controller: _reason,
        maxLength: 500,
        minLines: 2,
        maxLines: 4,
        decoration: InputDecoration(
          labelText: context.tr('adminUsers.reason'),
          helperText: context.tr('adminUsers.recordedInTheCollegesAudit'),
        ),
      ),
    ],
  );
}
