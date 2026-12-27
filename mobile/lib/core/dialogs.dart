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
  });
  final String title;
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
      if (e.isTemporary || e.status == 400 || e.status == 422) {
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
