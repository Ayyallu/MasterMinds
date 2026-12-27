import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import 'session.dart';

/// Signs out, after a warning when answers would be lost.
class SignOutButton extends ConsumerWidget {
  const SignOutButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => IconButton(
    tooltip: context.tr('common.signOut'),
    icon: const Icon(Icons.logout),
    onPressed: () => askSignOut(context, ref),
  );
}

Future<void> askSignOut(BuildContext context, WidgetRef ref) async {
  final unsaved = await ref.read(userStoreProvider).unsavedAnswers();
  if (!context.mounted) return;
  if (unsaved > 0 && !await _confirm(context, unsaved)) return;
  if (context.mounted) await ref.read(sessionProvider.notifier).signOut();
}

Future<bool> _confirm(BuildContext context, int unsaved) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(tr('app.unsavedTitle')),
        content: Text(tr(unsaved == 1 ? 'app.unsavedOne' : 'app.unsavedMany', {'n': '$unsaved'})),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, true), child: Text(tr('common.signOut'))),
          FilledButton(onPressed: () => Navigator.pop(context, false), child: Text(tr('app.stay'))),
        ],
      ),
    ) ??
    false;
