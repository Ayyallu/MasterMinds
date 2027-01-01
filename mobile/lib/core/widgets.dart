import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:url_launcher/url_launcher.dart';

import '../features/auth/session.dart';
import 'strings.dart';
import 'theme.dart';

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

/// A short status such as "Live"; the words carry the meaning, not the colour.
class StatusPill extends StatelessWidget {
  const StatusPill(this.text, {super.key, this.live = false, this.bubble = true});
  final String text;

  /// False for a tag, which says what something is and not how it stands.
  final bool bubble;
  final bool live;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Row(
      mainAxisSize: MainAxisSize.min,
      spacing: 6,
      children: [
        // An answer bubble: filled means now.
        if (bubble)
          Container(
            width: 9,
            height: 9,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: live ? scheme.primary : null,
              border: live ? null : Border.all(color: scheme.onSurfaceVariant, width: 1.5),
            ),
          ),
        Flexible(
          child: Text(
            text,
            style: Theme.of(context).textTheme.bodySmall?.copyWith(
              color: live ? scheme.onSurface : scheme.onSurfaceVariant,
              fontWeight: FontWeight.w600,
            ),
          ),
        ),
      ],
    );
  }
}

/// The letter of an option as on an answer sheet; filled when it is the
/// answer. Screen readers get the words beside it.
class AnswerBubble extends StatelessWidget {
  const AnswerBubble(this.index, {super.key, required this.filled});
  final int index;
  final bool filled;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return ExcludeSemantics(
      child: Container(
        width: 28,
        height: 28,
        alignment: Alignment.center,
        decoration: BoxDecoration(
          shape: BoxShape.circle,
          color: filled ? brandFill : null,
          border: Border.all(color: filled ? brandFill : scheme.outline, width: 1.5),
        ),
        child: Text(
          String.fromCharCode(65 + index),
          textScaler: TextScaler.noScaling,
          style: TextStyle(
            fontSize: 13,
            height: 1,
            fontWeight: FontWeight.w600,
            color: filled ? Colors.white : scheme.onSurfaceVariant,
          ),
        ),
      ),
    );
  }
}

/// Pages to go to, one under the other.
class LinkCard extends StatelessWidget {
  const LinkCard({super.key, required this.title, required this.text, required this.links});
  final String title;
  final String text;
  final List<(IconData, String, VoidCallback)> links;

  @override
  Widget build(BuildContext context) => Card(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 16, 16, 12),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 4,
            children: [
              Text(title, style: Theme.of(context).textTheme.titleMedium),
              Text(text, style: mutedText(context)),
            ],
          ),
        ),
        for (final (icon, label, open) in links) ...[
          const Divider(height: 1),
          ListTile(
            leading: Icon(icon, size: 22),
            title: Text(label),
            trailing: const Icon(Icons.chevron_right, size: 20),
            onTap: open,
          ),
        ],
      ],
    ),
  );
}

/// A line of secondary text with a small icon.
class IconLine extends StatelessWidget {
  const IconLine(this.icon, this.text, {super.key});
  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final color = Theme.of(context).colorScheme.onSurfaceVariant;
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 8,
      children: [
        Padding(
          padding: const EdgeInsets.only(top: 1),
          child: Icon(icon, size: 18, color: color),
        ),
        Expanded(
          child: Text(text, style: TextStyle(color: color)),
        ),
      ],
    );
  }
}

/// The app's sign: four answer bubbles, one filled, as on the website
/// (`frontend/components/BrandMark.tsx`).
class BrandMark extends StatelessWidget {
  const BrandMark({super.key});

  @override
  Widget build(BuildContext context) => Row(
    spacing: 10,
    children: [
      const CustomPaint(size: Size.square(38), painter: _Mark()),
      Flexible(child: Text('MasterMinds', style: Theme.of(context).textTheme.titleMedium)),
    ],
  );
}

class _Mark extends CustomPainter {
  const _Mark();

  @override
  void paint(Canvas canvas, Size size) {
    canvas.scale(size.width / 34);
    canvas.drawRRect(
      RRect.fromRectAndRadius(const Rect.fromLTWH(0, 0, 34, 34), const Radius.circular(9)),
      Paint()..color = brandFill,
    );
    final ring = Paint()
      ..color = Colors.white
      ..style = PaintingStyle.stroke
      ..strokeWidth = 2;
    for (final place in const [Offset(12, 12), Offset(12, 22), Offset(22, 22)]) {
      canvas.drawCircle(place, 3.5, ring);
    }
    canvas.drawCircle(const Offset(22, 12), 4.5, Paint()..color = Colors.white);
  }

  @override
  bool shouldRepaint(_Mark old) => false;
}

TextStyle mutedText(BuildContext context) => TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant);

/// A page of cards that can be pulled down to load again.
class PageList extends StatelessWidget {
  const PageList({super.key, required this.onRefresh, required this.children});
  final RefreshCallback onRefresh;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => RefreshIndicator(
    onRefresh: onRefresh,
    child: ListView.builder(
      // Can be pulled down even when it is short.
      physics: const AlwaysScrollableScrollPhysics(),
      padding: const EdgeInsets.all(16),
      itemCount: children.length,
      itemBuilder: (_, i) => Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 640),
          child: Padding(
            padding: const EdgeInsets.only(bottom: 12),
            child: SizedBox(width: double.infinity, child: children[i]),
          ),
        ),
      ),
    ),
  );
}

/// Buttons that stay in view; below each other when they do not fit.
class ActionBar extends StatelessWidget {
  const ActionBar(this.actions, {super.key, this.message});
  final List<Widget> actions;

  /// What went wrong, above the buttons.
  final String? message;

  @override
  Widget build(BuildContext context) => Material(
    color: Theme.of(context).colorScheme.surface,
    shape: Border(top: BorderSide(color: Theme.of(context).colorScheme.outlineVariant)),
    child: SafeArea(
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Align(
          heightFactor: 1,
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 12,
              children: [if (message case final message?) Notice(message), ButtonRow(actions)],
            ),
          ),
        ),
      ),
    ),
  );
}

class PageLoading extends StatelessWidget {
  const PageLoading({super.key});

  @override
  Widget build(BuildContext context) => Padding(
    padding: const EdgeInsets.all(48),
    child: Center(child: CircularProgressIndicator(semanticsLabel: context.tr('common.loading'))),
  );
}

class PageHeading extends StatelessWidget {
  const PageHeading(this.text, {super.key, this.large = false});
  final String text;
  final bool large;

  @override
  Widget build(BuildContext context) => Semantics(
    header: true,
    child: Padding(
      padding: EdgeInsets.only(top: large ? 4 : 12),
      child: Text(
        text,
        style: large ? Theme.of(context).textTheme.headlineSmall : Theme.of(context).textTheme.titleLarge,
      ),
    ),
  );
}

/// A card with its text above its action, so that nothing is cut off when the
/// text is large.
class InfoCard extends StatelessWidget {
  const InfoCard({
    super.key,
    required this.title,
    required this.lines,
    this.pill,
    this.icon,
    this.strong,
    this.action,
    this.onTap,
    this.menu,
  });
  final String title;
  final List<Widget> lines;
  final Widget? pill;
  final IconData? icon;
  final String? strong;
  final Widget? action;
  final VoidCallback? onTap;

  /// At the top of the card.
  final Widget? menu;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final content = Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 8,
        children: [
          if (icon case final icon?)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: Icon(icon, color: theme.colorScheme.onSurfaceVariant),
            ),
          if (pill case final pill?)
            Row(
              children: [
                Expanded(
                  child: Align(alignment: AlignmentDirectional.centerStart, child: pill),
                ),
                ?menu,
              ],
            ),
          Row(
            children: [
              Expanded(child: Text(title, style: theme.textTheme.titleMedium)),
              if (pill == null) ?menu,
            ],
          ),
          ...lines,
          if (strong case final strong?)
            Text(
              strong,
              style: theme.textTheme.titleLarge?.copyWith(fontFeatures: const [FontFeature.tabularFigures()]),
            ),
          if (action case final action?) Padding(padding: const EdgeInsets.only(top: 8), child: action),
        ],
      ),
    );
    return Card(
      child: onTap == null
          ? content
          : MergeSemantics(
              child: Semantics(
                button: true,
                child: InkWell(onTap: onTap, child: content),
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
      (url) => openOutside(url, website: ref.read(configProvider).website('/')),
);

/// Android would give a page of the website that is also an app link (US-69)
/// back to the app, so it is sent to the browser. iOS does that by itself.
Future<bool> openOutside(Uri url, {required Uri website}) async =>
    defaultTargetPlatform == TargetPlatform.android && url.host == website.host
    ? await _browser.invokeMethod<bool>('open', '$url') ?? false
    : await launchUrl(url, mode: LaunchMode.externalApplication);
const _browser = MethodChannel('masterminds/browser');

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

/// Buttons side by side; below each other when the text is large.
class ButtonRow extends StatelessWidget {
  const ButtonRow(this.buttons, {super.key});
  final List<Widget> buttons;

  @override
  Widget build(BuildContext context) => MediaQuery.textScalerOf(context).scale(16) > 22
      ? Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: buttons,
        )
      : Row(spacing: 12, children: [for (final button in buttons) Expanded(child: button)]);
}

/// The rarer actions, by the key of their text.
class MoreMenu extends StatelessWidget {
  const MoreMenu(this.actions, {super.key, this.enabled = true, this.icon, this.tooltip});
  final Map<String, Future<void> Function()> actions;
  final bool enabled;
  final IconData? icon;
  final String? tooltip;

  @override
  Widget build(BuildContext context) => PopupMenuButton<Future<void> Function()>(
    icon: icon == null ? null : Icon(icon),
    tooltip: tooltip ?? context.tr('app.moreActions'),
    enabled: enabled,
    onSelected: (action) => action(),
    itemBuilder: (context) => [
      for (final MapEntry(:key, :value) in actions.entries)
        PopupMenuItem(value: value, child: Text(context.tr(key))),
    ],
  );
}

/// How something ended, at the bottom of the screen. A refusal stays longer.
void showMessage(BuildContext context, String text, {bool isError = false}) => ScaffoldMessenger.of(context)
  ..hideCurrentSnackBar()
  ..showSnackBar(
    SnackBar(
      content: Text(text),
      duration: Duration(seconds: isError ? 10 : 4),
    ),
  );
