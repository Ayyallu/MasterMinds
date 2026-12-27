import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'reminders.dart';

/// The switch on the profile screen, with what is missing for reminders to
/// arrive.
class ReminderChoice extends ConsumerWidget {
  const ReminderChoice({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(remindersProvider);
    final reminders = ref.read(remindersProvider.notifier);
    return Card(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SwitchListTile(
            title: Text(context.tr('app.reminders')),
            subtitle: Text(context.tr('app.remindersBody')),
            value: state.isChosen,
            onChanged: (on) => on ? reminders.turnOn() : reminders.turnOff(),
          ),
          if (state == RemindersState.blocked || state == RemindersState.late)
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 8,
                children: [
                  Notice(
                    context.tr(
                      state == RemindersState.blocked ? 'app.remindersBlocked' : 'app.remindersLate',
                    ),
                    isError: false,
                  ),
                  OutlinedButton(
                    onPressed: state == RemindersState.blocked ? reminders.openSettings : reminders.askOnTime,
                    child: Text(context.tr('app.openSettings')),
                  ),
                ],
              ),
            ),
        ],
      ),
    );
  }
}

/// Offered next to coming exams until it is chosen.
class RemindMeButton extends ConsumerWidget {
  const RemindMeButton({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => Align(
    alignment: AlignmentDirectional.centerStart,
    child: TextButton.icon(
      icon: const Icon(Icons.notifications_none),
      label: Text(context.tr('app.remindMe')),
      onPressed: ref.read(remindersProvider.notifier).turnOn,
    ),
  );
}
