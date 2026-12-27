import 'package:flutter/services.dart';
import 'package:material_ui/material_ui.dart';

import 'api_client.dart';
import 'dialogs.dart';
import 'strings.dart';
import 'widgets.dart';

/// A form too long for a dialog. The button and what is wrong stay in view at
/// the bottom, and the entries are kept until they are saved.
class FormPage extends StatefulWidget {
  const FormPage({
    super.key,
    required this.title,
    required this.children,
    required this.confirm,
    required this.check,
    required this.send,
    this.unsaved = false,
  });
  final String title;
  final List<Widget> children;
  final String confirm;

  /// Whether going back would lose something, so that it is asked first.
  final bool unsaved;

  /// What is wrong with the entries, before anything is sent.
  final String? Function() check;

  /// Sends the entries and leaves the page.
  final Future<void> Function() send;

  @override
  State<FormPage> createState() => _FormPageState();
}

class _FormPageState extends State<FormPage> {
  String? _error;
  bool _busy = false;

  Future<void> _submit() async {
    FocusScope.of(context).unfocus();
    final wrong = widget.check();
    setState(() {
      _error = wrong;
      _busy = wrong == null;
    });
    if (wrong != null) return;
    try {
      await widget.send();
    } on ApiException catch (e) {
      _error = e.message;
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) => PopScope(
    canPop: !_busy && !widget.unsaved,
    onPopInvokedWithResult: (popped, _) async {
      if (popped || _busy) return;
      final navigator = Navigator.of(context);
      if (await askFirst(
        context,
        title: tr('app.leaveTitle'),
        body: tr('app.leaveBody'),
        confirm: tr('app.leave'),
      )) {
        navigator.pop();
      }
    },
    child: Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      bottomNavigationBar: Padding(
        // Above the keyboard, so that a message is seen while typing.
        padding: EdgeInsets.only(bottom: MediaQuery.viewInsetsOf(context).bottom),
        child: ActionBar([
          SubmitButton(label: widget.confirm, busy: _busy, onPressed: _submit),
        ], message: _error),
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
          child: Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(maxWidth: 640),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 16,
                children: widget.children,
              ),
            ),
          ),
        ),
      ),
    ),
  );
}

/// A number typed into a form, with its limits.
class NumberField extends StatelessWidget {
  const NumberField({
    super.key,
    required this.label,
    required this.controller,
    this.helper,
    this.decimal = false,
    this.onChanged,
  });
  final String label;
  final TextEditingController controller;
  final String? helper;
  final bool decimal;
  final ValueChanged<String>? onChanged;

  @override
  Widget build(BuildContext context) => TextField(
    controller: controller,
    onChanged: onChanged,
    keyboardType: TextInputType.numberWithOptions(decimal: decimal),
    inputFormatters: [
      if (!decimal) FilteringTextInputFormatter.digitsOnly,
      LengthLimitingTextInputFormatter(decimal ? 12 : 6),
    ],
    decoration: InputDecoration(labelText: label, helperText: helper, helperMaxLines: 4),
  );
}

/// What is wrong with a whole number, or null.
String? wholeNumberProblem(String label, String typed, {int min = 1, int? max}) {
  final n = int.tryParse(typed.trim());
  if (n != null && n >= min && (max == null || n <= max)) return null;
  return max == null
      ? tr('app.numberFrom', {'field': label, 'min': '$min'})
      : tr('app.numberBetween', {'field': label, 'min': '$min', 'max': '$max'});
}
