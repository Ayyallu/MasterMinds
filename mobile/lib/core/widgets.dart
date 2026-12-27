import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../features/auth/session.dart';
import 'strings.dart';

/// One readable column, centred on tablets, that scrolls when the keyboard
/// is open or the text is large.
class PageColumn extends StatelessWidget {
  const PageColumn({super.key, required this.children, this.alignment = Alignment.center});
  final List<Widget> children;
  final Alignment alignment;

  @override
  Widget build(BuildContext context) => SafeArea(
    child: Align(
      alignment: alignment,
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

class PasswordField extends StatefulWidget {
  const PasswordField({
    super.key,
    required this.controller,
    required this.label,
    this.hint,
    this.focusNode,
    this.enabled = true,
    this.isNew = false,
    this.onSubmitted,
  });
  final TextEditingController controller;
  final String label;
  final String? hint;
  final FocusNode? focusNode;
  final bool enabled;

  /// Lets the phone suggest a strong password instead of the saved one.
  final bool isNew;

  /// Set on the last field of a form.
  final VoidCallback? onSubmitted;

  @override
  State<PasswordField> createState() => _PasswordFieldState();
}

class _PasswordFieldState extends State<PasswordField> {
  bool _visible = false;

  @override
  Widget build(BuildContext context) => TextField(
    controller: widget.controller,
    focusNode: widget.focusNode,
    decoration: InputDecoration(
      labelText: widget.label,
      helperText: widget.hint,
      suffixIcon: IconButton(
        tooltip: context.tr(_visible ? 'app.hidePassword' : 'app.showPassword'),
        icon: Icon(_visible ? Icons.visibility_off_outlined : Icons.visibility_outlined),
        onPressed: () => setState(() => _visible = !_visible),
      ),
    ),
    enabled: widget.enabled,
    obscureText: !_visible,
    autocorrect: false,
    enableSuggestions: false,
    textInputAction: widget.onSubmitted == null ? TextInputAction.next : TextInputAction.done,
    autofillHints: [widget.isNew ? AutofillHints.newPassword : AutofillHints.password],
    onSubmitted: widget.onSubmitted == null ? null : (_) => widget.onSubmitted!(),
  );
}

/// The main button of a form; shows progress while [busy].
class SubmitButton extends StatelessWidget {
  const SubmitButton({super.key, required this.label, required this.busy, required this.onPressed});
  final String label;
  final bool busy;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => FilledButton(
    onPressed: busy ? null : onPressed,
    child: busy
        ? SizedBox.square(
            dimension: 22,
            child: CircularProgressIndicator(strokeWidth: 2.5, semanticsLabel: context.tr('common.loading')),
          )
        : Text(label),
  );
}

typedef OpenUrl = Future<bool> Function(Uri url);

/// Opens the phone's browser; replaced in tests.
final openUrlProvider = Provider<OpenUrl>(
  (ref) =>
      (url) => launchUrl(url, mode: LaunchMode.externalApplication),
);

/// Opens a page of the website, or says its address when that fails.
Future<void> openWebsite(BuildContext context, WidgetRef ref, String path) =>
    openAddress(context, ref, ref.read(configProvider).website(path));

Future<void> openAddress(BuildContext context, WidgetRef ref, Uri url) async {
  final messenger = ScaffoldMessenger.of(context);
  var opened = false;
  try {
    opened = await ref.read(openUrlProvider)(url);
  } on Exception {
    /* no browser on this phone */
  }
  if (!opened) {
    messenger.showSnackBar(SnackBar(content: Text(tr('app.openFailed', {'url': '$url'}))));
  }
}

class WebsiteButton extends ConsumerWidget {
  const WebsiteButton({super.key, required this.path});
  final String path;

  @override
  Widget build(BuildContext context, WidgetRef ref) => FilledButton.icon(
    icon: const Icon(Icons.open_in_new),
    label: Text(context.tr('app.openWebsite')),
    onPressed: () => openWebsite(context, ref, path),
  );
}
