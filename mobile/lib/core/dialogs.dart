import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'strings.dart';
import 'widgets.dart';

/// Asks before something that is hard to undo.
Future<bool> askFirst(
  BuildContext context, {
  required String title,
  required String body,
  required String confirm,
}) async =>
    await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        scrollable: true,
        title: Text(title),
        content: Text(body),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(context.tr('app.cancel'))),
          FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(confirm)),
        ],
      ),
    ) ??
    false;

/// Says something that needs more than a line at the bottom.
Future<void> tell(BuildContext context, String title, List<String> lines) => showDialog<void>(
  context: context,
  builder: (context) => AlertDialog(
    scrollable: true,
    title: Text(title),
    content: Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      spacing: 12,
      children: [for (final line in lines) Text(line)],
    ),
    actions: [
      FilledButton(onPressed: () => Navigator.pop(context), child: Text(context.tr('adminPeople.done'))),
    ],
  ),
);

/// How a dialog that sends something ended; null when it was closed.
typedef Sent = ({ApiException? error});

/// A form in a dialog. What the person has to correct, and a lost connection,
/// is said inside with the entries kept; any other refusal closes it.
class FormDialog extends StatefulWidget {
  const FormDialog({
    super.key,
    required this.title,
    required this.children,
    required this.confirm,
    required this.check,
    required this.send,
    this.keepOnConflict = false,
  });
  final String title;

  /// Whether a 409 is about the entries, such as a number that is in use.
  final bool keepOnConflict;
  final List<Widget> children;
  final String confirm;

  /// What is wrong with the entries, before anything is sent.
  final String? Function() check;
  final Future<void> Function() send;

  @override
  State<FormDialog> createState() => _FormDialogState();
}

class _FormDialogState extends State<FormDialog> {
  String? _error;
  bool _busy = false;

  Future<void> _submit() async {
    final wrong = widget.check();
    setState(() {
      _error = wrong;
      _busy = wrong == null;
    });
    if (wrong != null) return;
    try {
      await widget.send();
      if (mounted) Navigator.pop<Sent>(context, (error: null));
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.isTemporary || e.status == 400 || e.status == 422 || (e.status == 409 && widget.keepOnConflict)) {
        setState(() {
          _error = e.message;
          _busy = false;
        });
      } else {
        Navigator.pop<Sent>(context, (error: e));
      }
    }
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_busy,
    child: AlertDialog(
      scrollable: true,
      title: Text(widget.title),
      content: SizedBox(
        width: 440,
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          mainAxisSize: MainAxisSize.min,
          spacing: 16,
          children: [...widget.children, if (_error case final error?) Notice(error)],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _busy ? null : () => Navigator.pop(context),
          child: Text(context.tr('app.cancel')),
        ),
        SubmitButton(label: widget.confirm, busy: _busy, onPressed: _submit),
      ],
    ),
  );
}

/// Asks for a reason of 3 to 500 characters and sends it.
Future<Sent?> askReason(
  BuildContext context, {
  required String title,
  required String confirm,
  required Future<void> Function(String reason) send,
  String? body,
  String? helper,
  String? example,
}) => showDialog<Sent>(
  context: context,
  builder: (_) =>
      _ReasonDialog(title: title, confirm: confirm, send: send, body: body, helper: helper, example: example),
);

class _ReasonDialog extends StatefulWidget {
  const _ReasonDialog({
    required this.title,
    required this.confirm,
    required this.send,
    this.body,
    this.helper,
    this.example,
  });
  final String title;
  final String confirm;
  final Future<void> Function(String reason) send;
  final String? body;
  final String? helper;
  final String? example;

  @override
  State<_ReasonDialog> createState() => _ReasonDialogState();
}

class _ReasonDialogState extends State<_ReasonDialog> {
  final _reason = TextEditingController();

  String get _text => _reason.text.trim().replaceAll(RegExp(r'\s+'), ' ');

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.title,
    confirm: widget.confirm,
    check: () => _text.length < 3 ? tr('app.reasonRequired') : null,
    send: () => widget.send(_text),
    children: [
      if (widget.body case final body?) Text(body),
      TextField(
        controller: _reason,
        autofocus: true,
        minLines: 3,
        maxLines: 6,
        maxLength: 500,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('reviewReason.reason'),
          hintText: widget.example,
          helperText: widget.helper ?? context.tr('app.reasonRule'),
          helperMaxLines: 3,
          hintMaxLines: 3,
        ),
      ),
    ],
  );
}

/// A field that opens a picker, such as a date or a long list.
class PickField extends StatelessWidget {
  const PickField({super.key, required this.label, required this.value, required this.onTap, this.icon});
  final String label;
  final String? value;
  final VoidCallback? onTap;
  final IconData? icon;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: Semantics(
      button: true,
      child: InkWell(
        borderRadius: BorderRadius.circular(12),
        onTap: onTap,
        child: InputDecorator(
          isEmpty: value == null,
          decoration: InputDecoration(labelText: label, suffixIcon: Icon(icon ?? Icons.arrow_drop_down)),
          child: value == null ? null : Text(value!),
        ),
      ),
    ),
  );
}

/// One of many, with a search field. Null when closed without a choice.
Future<T?> pickOne<T>(
  BuildContext context, {
  required String title,
  required List<T> items,
  required String Function(T) label,
}) => showDialog<T>(
  context: context,
  builder: (_) => _PickDialog<T>(title: title, items: items, label: label),
);

class _PickDialog<T> extends StatefulWidget {
  const _PickDialog({required this.title, required this.items, required this.label});
  final String title;
  final List<T> items;
  final String Function(T) label;

  @override
  State<_PickDialog<T>> createState() => _PickDialogState<T>();
}

class _PickDialogState<T> extends State<_PickDialog<T>> {
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final found = widget.items
        .where((item) => widget.label(item).toLowerCase().contains(_search.trim().toLowerCase()))
        .toList();
    return Dialog(
      child: ConstrainedBox(
        constraints: const BoxConstraints(maxWidth: 480, maxHeight: 640),
        child: Column(
          children: [
            Padding(
              padding: const EdgeInsets.all(16),
              child: TextField(
                autofocus: widget.items.length > 12,
                decoration: InputDecoration(labelText: widget.title, prefixIcon: const Icon(Icons.search)),
                onChanged: (text) => setState(() => _search = text),
              ),
            ),
            Expanded(
              child: ListView.builder(
                itemCount: found.length,
                itemBuilder: (context, i) => ListTile(
                  title: Text(widget.label(found[i])),
                  onTap: () => Navigator.pop(context, found[i]),
                ),
              ),
            ),
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: Padding(
                padding: const EdgeInsets.all(8),
                child: TextButton(
                  onPressed: () => Navigator.pop(context),
                  child: Text(context.tr('app.cancel')),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// One of [options], or none of them when [none] has a text.
class ChoiceField<T extends Object> extends StatelessWidget {
  const ChoiceField({
    super.key,
    required this.label,
    required this.value,
    required this.options,
    required this.onChanged,
    this.none,
  });
  final String label;
  final T? value;
  final List<(T, String)> options;
  final ValueChanged<T?>? onChanged;
  final String? none;

  @override
  Widget build(BuildContext context) {
    final all = <(T?, String)>[if (none case final none?) (null, none), ...options];
    return PickField(
      label: label,
      value: all.where((o) => o.$1 == value).firstOrNull?.$2,
      onTap: onChanged == null
          ? null
          : () async {
              final chosen = await pickOne(context, title: label, items: all, label: (o) => o.$2);
              if (chosen != null) onChanged!(chosen.$1);
            },
    );
  }
}

/// Something that is loaded and only read, such as a history.
class LoadedDialog<T> extends StatelessWidget {
  const LoadedDialog({
    super.key,
    required this.title,
    required this.state,
    required this.content,
    required this.onRetry,
  });
  final String title;
  final AsyncValue<T> state;
  final List<Widget> Function(T) content;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: Text(title),
    content: SizedBox(
      width: 480,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        spacing: 16,
        children: switch (state) {
          AsyncValue(:final error?, isLoading: false) => [
            Notice(error is ApiException ? error.message : context.tr('app.serverError')),
            OutlinedButton(onPressed: onRetry, child: Text(context.tr('app.retry'))),
          ],
          AsyncData(:final value) => content(value),
          _ => [const PageLoading()],
        },
      ),
    ),
    actions: [
      TextButton(onPressed: () => Navigator.pop(context), child: Text(context.tr('integrity.close'))),
    ],
  );
}

/// One step of a history.
class TimelineEntry extends StatelessWidget {
  const TimelineEntry({super.key, required this.title, required this.lines});
  final String title;
  final List<String> lines;

  @override
  Widget build(BuildContext context) => MergeSemantics(
    child: DecoratedBox(
      decoration: BoxDecoration(
        border: BorderDirectional(start: BorderSide(color: Theme.of(context).colorScheme.primary, width: 3)),
      ),
      child: Padding(
        padding: const EdgeInsetsDirectional.only(start: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 2,
          children: [
            Text(title, style: const TextStyle(fontWeight: FontWeight.w600)),
            for (final line in lines) Text(line, style: mutedText(context)),
          ],
        ),
      ),
    ),
  );
}

/// Asks to tick a box before something is sent.
class ConfirmedDialog extends StatefulWidget {
  const ConfirmedDialog({
    super.key,
    required this.title,
    required this.body,
    required this.tick,
    required this.confirm,
    required this.send,
    this.children = const [],
    this.check,
  });
  final String title;
  final String body;
  final String tick;
  final String confirm;
  final Future<void> Function() send;

  /// Between the text and the box.
  final List<Widget> children;
  final String? Function()? check;

  @override
  State<ConfirmedDialog> createState() => _ConfirmedDialogState();
}

class _ConfirmedDialogState extends State<ConfirmedDialog> {
  bool _ticked = false;

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.title,
    confirm: widget.confirm,
    check: () => widget.check?.call() ?? (_ticked ? null : tr('app.confirmFirst')),
    send: widget.send,
    children: [
      Text(widget.body),
      ...widget.children,
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        title: Text(widget.tick),
        value: _ticked,
        onChanged: (on) => setState(() => _ticked = on!),
      ),
    ],
  );
}
