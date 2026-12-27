import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/auth_repository.dart';
import '../auth/session.dart';
import '../staff/actions.dart';
import '../staff/staff_lists.dart';
import 'college_form.dart' show showFirstAdmin;
import 'platform.dart';

typedef _Request = ({int id, String name, String code, String contact, String email, String status});

final _requestsProvider = FutureProvider.autoDispose.family<List<_Request>, String>(
  (ref, status) async => readJsonList(
    await ref.read(sessionApiProvider).get('/admin/registrations', query: {'status_filter': status}),
    (r) => (
      id: r['id']! as int,
      name: r['institution_name']! as String,
      code: r['requested_code']! as String,
      contact: r['contact_name']! as String,
      email: r['contact_email']! as String,
      status: r['status']! as String,
    ),
  ),
);

/// Colleges that asked to join (US-98).
class CollegeRequests extends ConsumerStatefulWidget {
  const CollegeRequests({super.key});

  @override
  ConsumerState<CollegeRequests> createState() => _CollegeRequestsState();
}

class _CollegeRequestsState extends ConsumerState<CollegeRequests> with PageActions {
  static const _statuses = {
    'pending': 'adminRegistrations.pending',
    'approved': 'adminRegistrations.approved',
    'rejected': 'adminRegistrations.rejected',
  };
  String _status = 'pending';

  @override
  void reload() => ref
    ..invalidate(_requestsProvider)
    ..invalidate(managedCollegesProvider)
    ..invalidate(platformBoardProvider);

  Future<void> _approve(_Request r) async {
    Object? answer;
    final result = await showDialog<Sent>(
      context: context,
      builder: (_) => _ApproveDialog(
        request: r,
        send: (body) async => answer = await api.post('/admin/registrations/${r.id}/approve', body: body),
      ),
    );
    if (sent(result) && mounted) await showFirstAdmin(context, answer);
  }

  Future<void> _reject(_Request r) async => sent(
    await askReason(
      context,
      title: tr('adminRegistrations.reject2', {'institution_name': r.name}),
      helper: tr('adminRegistrations.recordedInTheAuditLog'),
      example: tr('adminRegistrations.eGDuplicateInstitutionCode'),
      confirm: tr('adminRegistrations.rejectRequest'),
      send: (reason) => api.post('/admin/registrations/${r.id}/reject', body: {'reason': reason}),
    ),
    done: 'adminRegistrations.registrationRejected',
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('admin.registrationRequests'))),
    body: SafeArea(
      child: LoadedList(
        state: ref.watch(_requestsProvider(_status)),
        refresh: () => ref.refresh(_requestsProvider(_status).future),
        header: [
          Wrap(
            spacing: 8,
            children: [
              for (final MapEntry(key: status, value: text) in _statuses.entries)
                ChoiceChip(
                  label: Text(context.tr(text)),
                  selected: _status == status,
                  onSelected: (_) => setState(() => _status = status),
                ),
            ],
          ),
        ],
        content: (requests) => [
          if (requests.isEmpty)
            Text(
              context.tr(
                _status == 'pending'
                    ? 'adminRegistrations.newInstitutionRegistrationRequestsWill'
                    : 'app.nothingHere',
              ),
              style: mutedText(context),
            ),
          for (final r in requests)
            InfoCard(
              key: ValueKey(r.id),
              title: r.name,
              pill: StatusPill(r.code),
              lines: [IconLine(Icons.person_outline, r.contact), IconLine(Icons.mail_outline, r.email)],
              action: r.status == 'pending'
                  ? ButtonRow([
                      OutlinedButton(
                        onPressed: busy == null ? () => _reject(r) : null,
                        child: Text(context.tr('adminRegistrations.reject')),
                      ),
                      FilledButton(
                        onPressed: busy == null ? () => _approve(r) : null,
                        child: Text(context.tr('adminRegistrations.approve')),
                      ),
                    ])
                  : null,
            ),
        ],
      ),
    ),
  );
}

class _ApproveDialog extends StatefulWidget {
  const _ApproveDialog({required this.request, required this.send});
  final _Request request;
  final Future<void> Function(Map<String, Object?>) send;

  @override
  State<_ApproveDialog> createState() => _ApproveDialogState();
}

class _ApproveDialogState extends State<_ApproveDialog> {
  late final _name = TextEditingController(text: widget.request.contact);
  late final _email = TextEditingController(text: widget.request.email);

  @override
  void dispose() {
    _name.dispose();
    _email.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminRegistrations.approve2', {'institution_name': widget.request.name}),
    confirm: context.tr('adminRegistrations.approve'),
    keepOnConflict: true,
    check: () => _name.text.trim().isEmpty
        ? tr('app.fieldRequired', {'field': tr('adminRegistrations.adminFullName')})
        : AuthRepository.isEmail(_email.text)
        ? null
        : tr('app.enterEmail'),
    send: () => widget.send({'admin_full_name': _name.text.trim(), 'admin_email': _email.text.trim()}),
    children: [
      Text(context.tr('adminRegistrations.approvingCreatesTheInstitutionAnd'), style: mutedText(context)),
      TextField(
        controller: _name,
        maxLength: 255,
        decoration: InputDecoration(
          labelText: context.tr('adminRegistrations.adminFullName'),
          counterText: '',
        ),
      ),
      TextField(
        controller: _email,
        keyboardType: TextInputType.emailAddress,
        autocorrect: false,
        decoration: InputDecoration(labelText: context.tr('adminRegistrations.adminEmail')),
      ),
    ],
  );
}
