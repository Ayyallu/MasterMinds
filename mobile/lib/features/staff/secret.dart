import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../auth/session.dart' show configProvider;
import '../../core/strings.dart';
import '../../core/widgets.dart';

/// A one-time link or password, shown once and stored nowhere (US-93).
class SecretDialog extends StatelessWidget {
  const SecretDialog({super.key, required this.title, required this.explain, required this.secret});
  final String title;
  final String explain;
  final String secret;

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: false, // only with the button, so that it is not lost by accident
    child: AlertDialog(
      scrollable: true,
      title: Text(title),
      content: SizedBox(
        width: 440,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          spacing: 16,
          children: [
            Text(explain),
            DecoratedBox(
              decoration: BoxDecoration(
                border: Border.all(color: Theme.of(context).colorScheme.outline),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: SelectableText(secret, textDirection: TextDirection.ltr),
              ),
            ),
            OutlinedButton.icon(
              icon: const Icon(Icons.copy),
              label: Text(context.tr('app.copy')),
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: secret));
                if (context.mounted) showMessage(context, tr('app.copied'));
              },
            ),
          ],
        ),
      ),
      actions: [
        FilledButton(onPressed: () => Navigator.pop(context), child: Text(context.tr('adminPeople.done'))),
      ],
    ),
  );
}

Future<void> showSecret(
  BuildContext context, {
  required String title,
  required String explain,
  required String secret,
}) => showDialog<void>(
  context: context,
  barrierDismissible: false,
  builder: (_) => SecretDialog(title: title, explain: explain, secret: secret),
);

/// A page of the website that takes a one-time token.
String tokenLink(WidgetRef ref, String path, String token) =>
    '${ref.read(configProvider).website(path).replace(queryParameters: {'token': token})}';
