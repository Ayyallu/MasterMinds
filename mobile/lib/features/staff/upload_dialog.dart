import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';

/// Chooses a PDF or text file on the phone and uploads it with a title.
class UploadDialog extends ConsumerStatefulWidget {
  const UploadDialog({
    super.key,
    required this.title,
    required this.help,
    required this.maxBytes,
    this.example = 'courseSyllabus.cs301SyllabusUnit3Notes',
    required this.send,
  });
  final String title;
  final String help;
  final int maxBytes;

  /// A title as an example; a text key.
  final String example;
  final Future<void> Function(Upload) send;

  @override
  ConsumerState<UploadDialog> createState() => _UploadDialogState();
}

class _UploadDialogState extends ConsumerState<UploadDialog> {
  final _title = TextEditingController();
  PickedFile? _file;
  bool _sending = false;
  String? _wrong;

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  Future<void> _pick() async {
    PickedFile? file;
    String? wrong;
    try {
      file = await ref.read(phoneFilesProvider).pick(FileKind.syllabus, maxBytes: widget.maxBytes);
      if (file == null) return;
      if (file.bytes == null) {
        wrong = tr('app.fileTooLarge', {'mb': '${widget.maxBytes ~/ (1024 * 1024)}'});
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
        fields: {if (title.isNotEmpty) 'title': title},
      ));
    } finally {
      if (mounted) setState(() => _sending = false);
    }
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.title,
    confirm: context.tr('app.upload'),
    keepOnConflict: true,
    check: () => _file == null ? _wrong ?? tr('app.chooseFileFirst') : null,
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
      TextField(
        controller: _title,
        maxLength: 200,
        decoration: InputDecoration(
          labelText: context.tr('courseSyllabus.titleOptional'),
          hintText: context.tr(widget.example),
          counterText: '',
        ),
      ),
      if (_sending) LinearProgressIndicator(semanticsLabel: context.tr('app.uploading')),
    ],
  );
}
