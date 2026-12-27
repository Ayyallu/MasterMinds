import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../features/auth/session.dart';
import 'strings.dart';

/// One readable column, centred on tablets, that scrolls when the keyboard
/// is open or the text is large.
class PageColumn extends StatelessWidget {
  const PageColumn({super.key, required this.children});
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => SafeArea(
    child: Center(
      child: SingleChildScrollView(
        padding: const EdgeInsets.all(24),
        keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 440),
          child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: children),
        ),
      ),
    ),
  );
}

/// A message that screen readers announce when it appears.
class Notice extends StatelessWidget {
  const Notice(this.text, {super.key, this.isError = true});
  final String text;
  final bool isError;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final ink = isError ? scheme.onErrorContainer : scheme.onSurface;
    return Semantics(
      liveRegion: true,
      container: true,
      child: DecoratedBox(
        decoration: BoxDecoration(
          color: isError ? scheme.errorContainer : scheme.surfaceContainerLow,
          borderRadius: BorderRadius.circular(12),
        ),
        child: Padding(
          padding: const EdgeInsets.all(12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(isError ? Icons.error_outline : Icons.info_outline, color: ink, size: 20),
              const SizedBox(width: 8),
              Expanded(
                child: Text(text, style: TextStyle(color: ink)),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

typedef OpenUrl = Future<bool> Function(Uri url);

/// Opens the phone's browser; replaced in tests.
final openUrlProvider = Provider<OpenUrl>(
  (ref) =>
      (url) => launchUrl(url, mode: LaunchMode.externalApplication),
);

class WebsiteButton extends ConsumerWidget {
  const WebsiteButton({super.key, required this.path});
  final String path;

  @override
  Widget build(BuildContext context, WidgetRef ref) => FilledButton.icon(
    icon: const Icon(Icons.open_in_new),
    label: Text(tr('app.openWebsite')),
    onPressed: () async {
      final messenger = ScaffoldMessenger.of(context);
      final url = ref.read(configProvider).website(path);
      var opened = false;
      try {
        opened = await ref.read(openUrlProvider)(url);
      } on Exception {
        /* no browser on this phone */
      }
      if (!opened) {
        messenger.showSnackBar(SnackBar(content: Text(tr('app.openFailed', {'url': '$url'}))));
      }
    },
  );
}
