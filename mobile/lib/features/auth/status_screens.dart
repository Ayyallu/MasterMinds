import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'session.dart';
import 'sign_out_button.dart';

/// Shown while the app opens, or when it could not reach the server.
class StartScreen extends ConsumerWidget {
  const StartScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final session = ref.watch(sessionProvider);
    if (session is! SessionUnreachable) {
      return Scaffold(
        body: Center(child: CircularProgressIndicator(semanticsLabel: tr('app.loading'))),
      );
    }
    final controller = ref.read(sessionProvider.notifier);
    return Scaffold(
      body: PageColumn(
        children: [
          Notice(session.message),
          const SizedBox(height: 24),
          FilledButton(onPressed: controller.restore, child: Text(tr('app.retry'))),
          const SizedBox(height: 8),
          TextButton(onPressed: () => askSignOut(context, ref), child: Text(tr('app.signOut'))),
        ],
      ),
    );
  }
}

/// The account works, but this version has no screens for it yet.
class UseWebsiteScreen extends ConsumerWidget {
  const UseWebsiteScreen({super.key, required this.reason});
  final WebsiteReason reason;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    final staff = reason == WebsiteReason.staff;
    return Scaffold(
      body: PageColumn(
        children: [
          Semantics(
            header: true,
            child: Text(
              tr(staff ? 'app.staffTitle' : 'app.passwordTitle'),
              style: theme.textTheme.headlineMedium,
            ),
          ),
          const SizedBox(height: 12),
          Text(tr(staff ? 'app.staffBody' : 'app.passwordBody')),
          const SizedBox(height: 24),
          const WebsiteButton(path: '/login'),
          const SizedBox(height: 8),
          TextButton(
            onPressed: ref.read(sessionProvider.notifier).backToSignIn,
            child: Text(tr('app.backToSignIn')),
          ),
        ],
      ),
    );
  }
}
