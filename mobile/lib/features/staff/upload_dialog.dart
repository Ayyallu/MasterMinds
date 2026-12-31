import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/form_page.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';

/// Chooses a PDF or text file on the phone and uploads it with a title, for
/// a chapter of the textbook (US-134) with its number and a confirmation.
class UploadDialog extends ConsumerStatefulWidget {
  const UploadDialog({
    super.key,
    required this.title,
    required this.help,
    required this.maxBytes,
    this.example = 'courseSyllabus.cs301SyllabusUnit3Notes',
    this.nextChapter,
    this.asksTitle = true,
    this.tick,
    this.tooLarge,
    required this.send,
  });
  final String title;
  final String help;
  final int maxBytes;

  /// A title as an example; a text key.
  final String example;
  final Future<void> Function(Upload) send;

  /// Asks for the number of the chapter, starting with this one.
  final int? nextChapter;
  final bool asksTitle;

  /// What the person has to confirm; sent as `rights_confirmed`.
  final String? tick;

  /// Said when the file is over the limit.
  final String? tooLarge;

  @override
  ConsumerState<UploadDialog> createState() => _UploadDialogState();
}

class _UploadDialogState extends ConsumerState<UploadDialog> {
  final _title = TextEditingController();
  late final _chapter = TextEditingController(text: '${widget.nextChapter ?? ''}');
  bool _ticked = false;
  PickedFile? _file;
  bool _sending = false;
  String? _wrong;

  @override
  void dispose() {
    _title.dispose();
    _chapter.dispose();
    super.dispose();
  }

  Future<void> _pick() async {
    PickedFile? file;
    String? wrong;
    try {
      file = await ref.read(phoneFilesProvider).pick(FileKind.syllabus, maxBytes: widget.maxBytes);
      if (file == null) return;
      if (file.bytes == null) {
        wrong = widget.tooLarge ?? tr('app.fileTooLarge', {'mb': '${widget.maxBytes ~/ (1024 * 1024)}'});
      }
    } on PlatformException {
      wrong = tr('app.fileFailed');
    }
    if (!mounted) return;
    setState(() {
      _wrong = wrong;
      _file = wrong == null ? file : null;
    });
  }

  Future<void> _send() async {
    final title = _title.text.trim();
    setState(() => _sending = true);
    try {
      await widget.send((
        name: _file!.name,
        bytes: _file!.bytes!,
        fields: {
          if (title.isNotEmpty) 'title': title,
          if (widget.nextChapter != null) 'chapter_no': '${int.parse(_chapter.text)}',
          if (widget.tick != null) 'rights_confirmed': '$_ticked',
        },
      ));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  String? _check() {
    if (widget.nextChapter != null &&
        wholeNumberProblem(tr('chapters.number'), _chapter.text, max: 100) != null) {
      return tr('chapters.numberProblem');
    }
    if (_file == null) return _wrong ?? tr('app.chooseFileFirst');
    return widget.tick != null && !_ticked ? tr('app.confirmFirst') : null;
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.title,
    confirm: context.tr('app.upload'),
    keepOnConflict: true,
    check: _check,
    send: _send,
    children: [
      Text(widget.help, style: mutedText(context)),
      PickField(
        label: context.tr('app.chooseFile'),
        value: _file?.name,
        icon: Icons.attach_file,
        onTap: _sending ? null : _pick,
      ),
      if (_wrong case final wrong?) Notice(wrong),
      if (widget.nextChapter != null) NumberField(label: context.tr('chapters.number'), controller: _chapter),
      if (widget.asksTitle)
        TextField(
          controller: _title,
          maxLength: 200,
          decoration: InputDecoration(
            labelText: context.tr('courseSyllabus.titleOptional'),
            hintText: context.tr(widget.example),
            counterText: '',
          ),
        ),
      if (widget.tick case final tick?)
        CheckboxListTile(
          contentPadding: EdgeInsets.zero,
          controlAffinity: ListTileControlAffinity.leading,
          title: Text(tick),
          value: _ticked,
          onChanged: (on) => setState(() => _ticked = on!),
        ),
      if (_sending) LinearProgressIndicator(semanticsLabel: context.tr('app.uploading')),
    ],
  );
}
