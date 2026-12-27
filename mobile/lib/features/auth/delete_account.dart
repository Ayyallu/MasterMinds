import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'password_screens.dart';
import 'session.dart';
import 'session_api.dart';

typedef _College = ({
  int id,
  String name,
  int? keptYears,
  String? status,
  DateTime? requestedAt,
  DateTime? decidedAt,
  String? reason,
});

const _path = '/auth/me/deletion';

/// The person's colleges with the state of their request, by person.
final _deletionProvider = FutureProvider.autoDispose.family<List<_College>, int>((ref, userId) async {
  DateTime? time(Object? value) => value == null ? null : DateTime.parse(value as String);
  return readJsonList(
    await ref.read(sessionApiProvider).get(_path),
    (j) => (
      id: j['institution_id']! as int,
      name: j['college']! as String,
      keptYears: j['records_kept_years'] as int?,
      status: j['status'] as String?,
      requestedAt: time(j['requested_at']),
      decidedAt: time(j['decided_at']),
      reason: j['reason'] as String?,
    ),
  );
});

/// Asks the college to delete the account (US-105); the same as the
/// website's `/delete-account`.
class DeleteAccountScreen extends ConsumerStatefulWidget {
  const DeleteAccountScreen({super.key, required this.session});
  final SignedInCollege session;

  @override
  ConsumerState<DeleteAccountScreen> createState() => _DeleteAccountScreenState();
}

class _DeleteAccountScreenState extends ConsumerState<DeleteAccountScreen> with Sending {
  final _password = TextEditingController();

  @override
  void dispose() {
    _password.dispose();
    super.dispose();
  }

  Future<void> _send(Future<Object?> Function(SessionApi api) request, {String? done}) async {
    final sent = await run(() => request(ref.read(sessionApiProvider)));
    if (!mounted) return;
    if (sent) {
      _password.clear();
      if (done != null) showMessage(context, tr(done));
    }
    ref.invalidate(_deletionProvider);
  }

  Future<void> _ask() async {
    if (_password.text.isEmpty) return fail(tr('app.enterPassword'));
    // The page then shows the request itself.
    await _send((api) => api.post(_path, body: {'password': _password.text}));
  }

  @override
  Widget build(BuildContext context) {
    final provider = _deletionProvider(widget.session.me.id);
    final state = ref.watch(provider);
    final heading = Theme.of(context).textTheme.titleMedium;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('deletion.title'))),
      body: PageColumn(
        alignment: Alignment.topCenter,
        children: [
          for (final (title, text) in const [
            ('deletion.goesTitle', 'deletion.goes'),
            ('deletion.staysTitle', 'deletion.stays'),
          ]) ...[
            Semantics(header: true, child: Text(context.tr(title), style: heading)),
            const SizedBox(height: 4),
            Text(context.tr(text), style: mutedText(context)),
            const SizedBox(height: 20),
          ],
          ...switch (state) {
            AsyncValue(:final value?) => _request(value),
            AsyncValue(:final error?, isLoading: false) => [
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              const SizedBox(height: 12),
              OutlinedButton(onPressed: () => ref.invalidate(provider), child: Text(context.tr('app.retry'))),
            ],
            _ => const [PageLoading()],
          },
        ],
      ),
    );
  }

  List<Widget> _request(List<_College> colleges) {
    final day = MaterialLocalizations.of(context).formatMediumDate;
    return [
      for (final c in colleges) ...[
        Text(
          c.keptYears == null
              ? context.tr('deletion.keptUnknown', {'college': c.name})
              : context.tr('deletion.keptYears', {'college': c.name, 'n': '${c.keptYears}'}),
        ),
        const SizedBox(height: 16),
        if (c.status case 'open' || 'declined') ...[
          Notice(
            c.status == 'open'
                ? context.tr('deletion.open', {'college': c.name, 'date': day(c.requestedAt!.toLocal())})
                : context.tr('deletion.declined', {
                    'college': c.name,
                    'date': day(c.decidedAt!.toLocal()),
                    'reason': c.reason ?? '',
                  }),
            isError: false,
          ),
          const SizedBox(height: 16),
        ],
      ],
      if (colleges.any((c) => c.status == 'open')) ...[
        if (error case final error?) ...[Notice(error), const SizedBox(height: 16)],
        OutlinedButton(
          onPressed: busy ? null : () => _send((api) => api.delete(_path), done: 'deletion.withdrawn'),
          child: Text(context.tr('deletion.withdraw')),
        ),
      ] else ...[
        Text(context.tr('deletion.howItWorks'), style: mutedText(context)),
        const SizedBox(height: 16),
        PasswordField(
          key: const Key('deletion-password'),
          controller: _password,
          label: context.tr('deletion.password'),
          enabled: !busy,
          onSubmitted: _ask,
        ),
        if (error case final error?) ...[const SizedBox(height: 16), Notice(error)],
        const SizedBox(height: 24),
        SubmitButton(label: context.tr('deletion.ask'), busy: busy, onPressed: _ask),
      ],
    ];
  }
}

/// The way to the page, below the other settings.
class DeleteAccountButton extends StatelessWidget {
  const DeleteAccountButton({super.key, required this.onPressed});
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => TextButton.icon(
    style: TextButton.styleFrom(foregroundColor: Theme.of(context).colorScheme.error),
    icon: const Icon(Icons.person_remove_outlined),
    label: Text(context.tr('deletion.title')),
    onPressed: onPressed,
  );
}
