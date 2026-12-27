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
        body: Center(child: CircularProgressIndicator(semanticsLabel: context.tr('common.loading'))),
      );
    }
    final controller = ref.read(sessionProvider.notifier);
    return Scaffold(
      body: PageColumn(
        children: [
          Notice(session.message),
          const SizedBox(height: 24),
          FilledButton(onPressed: controller.restore, child: Text(context.tr('app.retry'))),
          const SizedBox(height: 8),
          TextButton(onPressed: () => askSignOut(context, ref), child: Text(context.tr('common.signOut'))),
        ],
      ),
    );
  }
}

/// The account works, but this version has no screens for it yet.
class UseWebsiteScreen extends ConsumerWidget {
  const UseWebsiteScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final theme = Theme.of(context);
    return Scaffold(
      body: PageColumn(
        children: [
          Semantics(
            header: true,
            child: Text(context.tr('app.staffTitle'), style: theme.textTheme.headlineMedium),
          ),
          const SizedBox(height: 12),
          Text(context.tr('app.staffBody')),
          const SizedBox(height: 24),
          const WebsiteButton(path: '/login'),
          const SizedBox(height: 8),
          TextButton(
            onPressed: ref.read(sessionProvider.notifier).backToSignIn,
            child: Text(context.tr('app.backToSignIn')),
          ),
        ],
      ),
    );
  }
}
