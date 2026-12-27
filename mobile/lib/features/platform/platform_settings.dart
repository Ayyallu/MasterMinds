import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/mfa.dart';
import '../auth/screen_choices.dart';
import '../auth/session.dart';
import '../staff/actions.dart';
import '../staff/staff_lists.dart';
import 'platform_home.dart' show platformRole;

/// Screen, password and second factor of a platform account (US-97).
class PlatformSettings extends StatelessWidget {
  const PlatformSettings({super.key, required this.session});
  final SignedInPlatform session;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('app.settings'))),
    body: PageColumn(
      alignment: Alignment.topCenter,
      children: [
        InfoCard(
          title: session.me.fullName,
          lines: [Text(platformRole(context, session), style: mutedText(context))],
        ),
        const SizedBox(height: 24),
        const ScreenChoices(),
        const SizedBox(height: 24),
        OutlinedButton.icon(
          icon: const Icon(Icons.lock_outline),
          label: Text(context.tr('password.title')),
          onPressed: () => context.go('/platform/settings/password'),
        ),
        if (session.me.isSuperAdmin) ...[
          if (session.me.mfaEnabled) ...[
            const SizedBox(height: 8),
            OutlinedButton.icon(
              icon: const Icon(Icons.pin_outlined),
              label: Text(context.tr('mfaSetup.newRecoveryCodes')),
              onPressed: () =>
                  Navigator.push(context, MaterialPageRoute<void>(builder: (_) => const NewRecoveryCodes())),
            ),
          ],
          const SizedBox(height: 8),
          OutlinedButton.icon(
            icon: const Icon(Icons.admin_panel_settings_outlined),
            label: Text(context.tr('adminSettings.superAdmins')),
            onPressed: () => context.go('/platform/settings/super-admins'),
          ),
        ],
      ],
    ),
  );
}

typedef _Admin = ({int id, String name, String? email, bool mfa, int codes});

final _adminsProvider = FutureProvider.autoDispose<List<_Admin>>(
  (ref) async => readJsonList(
    await ref.read(sessionApiProvider).get('/auth/super-admins'),
    (r) => (
      id: r['id']! as int,
      name: r['full_name']! as String,
      email: r['email'] as String?,
      mfa: r['mfa_enabled']! as bool,
      codes: r['recovery_codes_left']! as int,
    ),
  ),
);

/// Unlocks another Super Admin who lost the authenticator and the codes.
class SuperAdmins extends ConsumerStatefulWidget {
  const SuperAdmins({super.key, required this.session});
  final SignedInPlatform session;

  @override
  ConsumerState<SuperAdmins> createState() => _SuperAdminsState();
}

class _SuperAdminsState extends ConsumerState<SuperAdmins> with PageActions {
  @override
  void reload() => ref.invalidate(_adminsProvider);

  Future<void> _reset(_Admin a) async {
    final result = await askReason(
      context,
      title: tr('adminSettings.resetMfaFor', {'v': a.name}),
      body: tr('adminSettings.onlyDoThisAfterConfirming'),
      helper: tr('adminSettings.keptInTheAuditLog'),
      example: tr('adminSettings.eGLostPhoneIdentity'),
      confirm: tr('adminSettings.resetMfa'),
      send: (reason) => api.post('/auth/super-admins/${a.id}/mfa-reset', body: {'reason': reason}),
    );
    if (sent(result) && mounted) {
      showMessage(context, tr('adminSettings.mfaResetForTheyMust', {'full_name': a.name}));
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('adminSettings.superAdmins'))),
    body: SafeArea(
      child: LoadedList(
        state: ref.watch(_adminsProvider),
        refresh: () => ref.refresh(_adminsProvider.future),
        content: (admins) => [
          for (final a in admins)
            InfoCard(
              key: ValueKey(a.id),
              title: a.id == widget.session.me.id ? '${a.name}${context.tr('adminSettings.you')}' : a.name,
              pill: StatusPill(
                '${context.tr('adminSettings.mfa')}: '
                '${context.tr(a.mfa ? 'adminSettings.on' : 'adminSettings.notSetUp')}',
              ),
              lines: [
                if (a.email case final email?) Text(email, style: mutedText(context)),
                if (a.mfa) Text('${context.tr('adminSettings.recoveryCodes')}: ${a.codes}'),
              ],
              action: a.mfa && a.id != widget.session.me.id
                  ? OutlinedButton(
                      onPressed: busy == null ? () => _reset(a) : null,
                      child: Text(context.tr('adminSettings.resetMfa')),
                    )
                  : null,
            ),
        ],
      ),
    ),
  );
}
