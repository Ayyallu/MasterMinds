import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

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

const _statuses = {
  'pending': 'invitations.pending',
  'expired': 'invitations.expired',
  'accepted': 'invitations.accepted',
  'revoked': 'invitations.revokedFilter',
};
String _roleText(BuildContext context, String role) => switch (role) {
  'student' => context.tr('adminPeople.student'),
  'teacher' => context.tr('adminPeople.faculty'),
  'institution_admin' => context.tr('adminUsers.collegeAdmin'),
  _ => role,
};

/// Sends invitations and looks after them (US-93).
class Invitations extends ConsumerStatefulWidget {
  const Invitations({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<Invitations> createState() => _InvitationsState();
}

class _InvitationsState extends ConsumerState<Invitations> with PageActions {
  String? _status;

  String get _path => '/institutions/${widget.session.college.id}/invitations';

  @override
  void reload() => ref.invalidate(invitationsProvider);

  /// The link when it was not emailed, else to whom it went.
  Future<void> _delivered(Object? answer) async {
    if (!mounted) return;
    if (answer case {'invitation_token': final String token}) {
      await showSecret(
        context,
        title: tr('adminPeople.invitationLink'),
        explain: tr('adminPeople.shareThisLinkPrivatelyWith'),
        secret: tokenLink(ref, '/invite', token),
      );
    } else if (answer case {'email': final String email}) {
      showMessage(context, tr('adminPeople.invitationSentTo', {'sentTo': email}));
    }
  }

  Future<void> _invite() async {
    Object? answer;
    final result = await showDialog<Sent>(
      context: context,
      builder: (_) => _InviteDialog(send: (body) async => answer = await api.post(_path, body: body)),
    );
    if (sent(result)) await _delivered(answer);
  }

  Future<void> _resend(Invitation i) async {
    final answer = await act(i.id, () => api.post('$_path/${i.id}/resend'));
    await _delivered(answer);
  }

  Future<void> _revoke(Invitation i, String who) async {
    if (await askFirst(
      context,
      title: tr('invitations.revokeTitle'),
      body: tr('invitations.revokeMessage', {'who': who}),
      confirm: tr('invitations.revoke'),
    )) {
      await act(i.id, () => api.post('$_path/${i.id}/revoke'), done: 'invitations.revoked');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = invitationsProvider((staff: widget.session.staff, status: _status));
    return ListPage<Invitation>(
      title: context.tr('adminPeople.invitations'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/people',
      empty: context.tr('invitations.none'),
      add: (context.tr('adminPeople.inviteAMember'), _invite),
      header: FilterChips(
        values: [null, ..._statuses.keys],
        chosen: _status,
        label: (s) => context.tr(s == null ? 'invitations.all' : _statuses[s]!),
        onChosen: (s) => setState(() => _status = s),
      ),
      row: (i) {
        final who = i.email ?? i.rollNumber ?? context.tr('invitations.noEmail');
        final open = i.status == 'pending' || i.status == 'expired';
        return InfoCard(
          key: ValueKey(i.id),
          title: who,
          pill: StatusPill(context.tr(_statuses[i.status] ?? i.status)),
          menu: !open
              ? null
              : MoreMenu(enabled: busy == null, {
                  'invitations.resend': () => _resend(i),
                  'invitations.revoke': () => _revoke(i, who),
                }),
          lines: [
            Text(joinParts(context, [_roleText(context, i.role), ?i.by]), style: mutedText(context)),
            if (open)
              IconLine(
                Icons.schedule,
                '${context.tr('invitations.expires')}: ${showTime(context, i.expiresAt)}',
              ),
          ],
        );
      },
    );
  }
}

class _InviteDialog extends StatefulWidget {
  const _InviteDialog({required this.send});
  final Future<void> Function(Map<String, Object?> body) send;

  @override
  State<_InviteDialog> createState() => _InviteDialogState();
}

class _InviteDialogState extends State<_InviteDialog> {
  String _role = 'teacher';
  final _email = TextEditingController();
  final _roll = TextEditingController();

  bool get _student => _role == 'student';

  @override
  void dispose() {
    _email.dispose();
    _roll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminPeople.inviteAMember'),
    confirm: context.tr('adminPeople.createInvitation'),
    check: () => _student && _roll.text.trim().isEmpty ? tr('app.rollNumberNeeded') : null,
    send: () => widget.send({
      'role': _role,
      'email': _email.text.trim().isEmpty ? null : _email.text.trim(),
      'register_number': _student ? _roll.text.trim() : null,
    }),
    children: [
      ChoiceField(
        label: context.tr('adminPeople.role'),
        value: _role,
        options: [
          for (final role in const ['teacher', 'student']) (role, _roleText(context, role)),
        ],
        onChanged: (role) => setState(() => _role = role ?? _role),
      ),
      TextField(
        controller: _email,
        keyboardType: TextInputType.emailAddress,
        autocorrect: false,
        decoration: InputDecoration(labelText: context.tr('adminPeople.emailOptional')),
      ),
      if (_student)
        TextField(
          controller: _roll,
          maxLength: 64,
          autocorrect: false,
          decoration: InputDecoration(
            labelText: context.tr('studentForm.rollNumber'),
            helperText: context.tr('adminPeople.theStudentSignsInWith'),
            helperMaxLines: 3,
            counterText: '',
          ),
        ),
      Text(context.tr('adminPeople.withAnEmailAddressThe'), style: mutedText(context)),
    ],
  );
}

/// Faculty and College Admins, with a new password link for each.
class StaffMembers extends ConsumerStatefulWidget {
  const StaffMembers({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<StaffMembers> createState() => _StaffMembersState();
}

class _StaffMembersState extends ConsumerState<StaffMembers> with PageActions {
  String _search = '';

  @override
  void reload() => ref.invalidate(staffMembersProvider);

  Future<void> _link(StaffMember m) async {
    if (!await askFirst(
      context,
      title: tr('adminPeople.passwordLinkFor', {'name': m.name}),
      body: tr('app.passwordLinkExplain'),
      confirm: tr('adminPeople.passwordLink'),
    )) {
      return;
    }
    final answer = await act(
      m.id,
      () => api.post('/institutions/${widget.session.college.id}/members/${m.id}/access-link'),
    );
    if (!mounted) return;
    if (answer case {'token': final String token}) {
      await showSecret(
        context,
        title: tr('adminPeople.passwordLinkFor', {'name': m.name}),
        explain: tr('adminPeople.shareThisWithTheMember'),
        secret: tokenLink(ref, '/reset-password', token),
      );
    } else if (answer case {'sent_to': final String email}) {
      showMessage(context, tr('adminPeople.passwordLinkEmailedToIt', {'v': email}));
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = staffMembersProvider(widget.session.staff);
    final search = _search.trim().toLowerCase();
    return ListPage<StaffMember>(
      title: context.tr('app.staff'),
      state: ref
          .watch(provider)
          .whenData((all) => [...all.where((m) => '${m.name} ${m.email}'.toLowerCase().contains(search))]),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/people',
      empty: context.tr('adminPeople.noFacultyYet'),
      header: TextField(
        decoration: InputDecoration(
          labelText: context.tr('app.findStaff'),
          prefixIcon: const Icon(Icons.search),
        ),
        onChanged: (text) => setState(() => _search = text),
      ),
      row: (m) => InfoCard(
        key: ValueKey(m.id),
        title: m.name,
        menu: m.status != 'active'
            ? null
            : MoreMenu(enabled: busy == null, {'adminPeople.passwordLink': () => _link(m)}),
        lines: [
          Text(
            joinParts(context, [
              for (final role in m.roles) _roleText(context, role),
              if (m.status != 'active') memberStatusText(context, m.status),
            ]),
            style: mutedText(context),
          ),
          if (m.email case final email?) IconLine(Icons.mail_outline, email),
        ],
      ),
    );
  }
}
