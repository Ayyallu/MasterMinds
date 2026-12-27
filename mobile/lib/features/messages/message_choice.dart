import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../student/reminders.dart';
import 'messages.dart';

/// Which messages come to this phone: on the profile and settings screens.
class MessageChoice extends ConsumerWidget {
  const MessageChoice(this.kinds, {super.key});
  final List<MessageKind> kinds;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final messages = ref.read(messagesProvider.notifier);
    final state = ref.watch(messagesProvider);
    if (!messages.available) return const SizedBox.shrink();
    return Padding(
      padding: const EdgeInsets.only(top: 24),
      child: Card(
        margin: EdgeInsets.zero,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 16, 16, 4),
              child: Semantics(
                header: true,
                child: Text(context.tr('app.messages'), style: Theme.of(context).textTheme.titleMedium),
              ),
            ),
            for (final kind in kinds)
              SwitchListTile(
                title: Text(
                  context.tr(switch (kind) {
                    MessageKind.exams => 'app.messagesExams',
                    MessageKind.results => 'app.messagesResults',
                    MessageKind.approvals => 'app.messagesApprovals',
                  }),
                ),
                value: state.kinds.contains(kind),
                onChanged: state.busy
                    ? null
                    : (on) async {
                        final problem = await messages.choose(kind, on: on);
                        if (problem != null && context.mounted) showMessage(context, problem);
                      },
              ),
            if (state.blocked && state.kinds.isNotEmpty)
              Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 8,
                  children: [
                    Notice(context.tr('app.remindersBlocked'), isError: false),
                    OutlinedButton(
                      onPressed: ref.read(remindersProvider.notifier).openSettings,
                      child: Text(context.tr('app.openSettings')),
                    ),
                  ],
                ),
              ),
          ],
        ),
      ),
    );
  }
}
