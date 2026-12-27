import 'dart:convert';

import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exam_detail.dart' show FactsCard;
import 'people.dart' show studentsProvider;

typedef _Result = ({
  bool saved,
  int valid,
  int created,
  int updated,
  int notEmailed,
  List<(int, String)> errors,
});

/// Adds and updates people from a CSV file: choose, check, import. A College
/// Admin imports students (US-95), the Super Admin also staff, into one
/// college (US-99). The content is only in this page and gone with it.
class PeopleImport extends ConsumerStatefulWidget {
  const PeopleImport({super.key, required this.path, this.title, this.withStaff = false});
  final String path;

  /// Of the page; "Import students" by default.
  final String? title;
  final bool withStaff;

  @override
  ConsumerState<PeopleImport> createState() => _PeopleImportState();
}

class _PeopleImportState extends ConsumerState<PeopleImport> {
  bool _staff = false;

  /// The server's limit.
  static const _maxBytes = 2000000;

  String? _name;
  String? _csv;
  _Result? _result;
  String? _wrong;
  bool _busy = false;

  Future<void> _pick() async {
    final PickedFile? file;
    try {
      file = await ref.read(phoneFilesProvider).pick(FileKind.csv, maxBytes: _maxBytes);
    } on PlatformException {
      if (mounted) setState(() => _wrong = tr('app.fileFailed'));
      return;
    }
    if (file == null || !mounted) return;
    String? csv;
    String? wrong;
    if (file.bytes == null) {
      wrong = tr('app.fileTooLarge', {'mb': '${_maxBytes ~/ 1000000}'});
    } else {
      try {
        csv = utf8.decode(file.bytes!);
      } on FormatException {
        wrong = tr('app.notUtf8');
      }
    }
    setState(() {
      _name = csv == null ? null : file!.name;
      _csv = csv;
      _wrong = wrong;
      _result = null;
    });
  }

  Future<void> _send({required bool commit}) async {
    setState(() {
      _busy = true;
      _wrong = null;
    });
    try {
      final result = readJson<_Result>(
        await ref
            .read(sessionApiProvider)
            .send(
              'POST',
              widget.path,
              body: {
                'csv_text': _csv,
                'commit': commit,
                if (widget.withStaff) 'kind': _staff ? 'staff' : 'students',
              },
              timeout: const Duration(minutes: 2),
            ),
        (j) => (
          saved: commit,
          valid: j['valid_rows']! as int,
          created: j['created']! as int,
          updated: j['updated']! as int,
          notEmailed: j['emails_not_sent'] as int? ?? 0,
          errors: [
            for (final e in (j['errors']! as List<Object?>).cast<Map<String, Object?>>())
              (e['row']! as int, e['message']! as String),
          ],
        ),
      );
      if (commit) ref.invalidate(studentsProvider);
      if (!mounted) return;
      setState(() {
        _result = result;
        if (commit) _csv = null;
      });
    } on ApiException catch (e) {
      if (mounted) setState(() => _wrong = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final result = _result;
    final canImport = _csv != null && result != null && result.valid > 0;
    return Scaffold(
      appBar: AppBar(title: Text(widget.title ?? context.tr('app.importStudents'))),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            for (final child in [
              if (widget.withStaff)
                RadioGroup<bool>(
                  groupValue: _staff,
                  onChanged: (staff) {
                    if (_busy) return;
                    setState(() {
                      _staff = staff!;
                      _result = null;
                    });
                  },
                  child: Column(
                    children: [
                      for (final (staff, text) in const [
                        (false, 'adminInstitutionsInstitutionIdImport.students'),
                        (true, 'adminInstitutionsInstitutionIdImport.staffFacultyAndCollegeAdmins'),
                      ])
                        RadioListTile(
                          value: staff,
                          title: Text(context.tr(text)),
                          contentPadding: EdgeInsets.zero,
                        ),
                    ],
                  ),
                ),
              Text(
                context.tr(
                  _staff
                      ? 'adminInstitutionsInstitutionIdImport.columnsFullNameEmailRole'
                      : 'cohorts.columnsRollNumberFullName',
                ),
                style: mutedText(context),
              ),
              PickField(
                label: context.tr('app.chooseFile'),
                value: _name,
                icon: Icons.attach_file,
                onTap: _busy ? null : _pick,
              ),
              Text(context.tr('app.importEnds'), style: mutedText(context)),
              if (_wrong case final wrong?) Notice(wrong),
              if (_csv != null && !canImport)
                SubmitButton(
                  label: context.tr('cohorts.checkFile'),
                  busy: _busy,
                  onPressed: () => _send(commit: false),
                ),
              if (result != null) ...[
                Notice(
                  result.saved
                      ? tr('cohorts.importedNewUpdatedWithErrors', {
                          'created': '${result.created}',
                          'updated': '${result.updated}',
                          'error_rows': '${result.errors.length}',
                        })
                      : tr('app.checkedNothingSaved'),
                  isError: false,
                ),
                FactsCard({
                  context.tr(_staff ? 'app.newStaff' : 'cohorts.newStudents'): '${result.created}',
                  context.tr('cohorts.updated'): '${result.updated}',
                  context.tr('cohorts.rowsWithErrors'): '${result.errors.length}',
                }),
                if (result.saved && result.notEmailed > 0)
                  Notice(
                    tr('adminInstitutionsInstitutionIdImport.newStaffMemberSDid', {
                      'emails_not_sent': '${result.notEmailed}',
                    }),
                    isError: false,
                  ),
              ],
              if (canImport)
                SubmitButton(
                  label: tr('cohorts.importValidRowS', {'valid_rows': '${result.valid}'}),
                  busy: _busy,
                  onPressed: () => _send(commit: true),
                ),
              if (result != null && result.errors.isNotEmpty) ...[
                PageHeading(context.tr('cohorts.rowsWithErrors')),
                Text(context.tr('cohorts.rowsWithErrorsAreSkipped'), style: mutedText(context)),
                for (final (row, message) in result.errors.take(200))
                  Text(row == 0 ? message : '${context.tr('cohorts.row')} $row: $message'),
                if (result.errors.length > 200) Text('+ ${result.errors.length - 200}'),
              ],
            ])
              Padding(padding: const EdgeInsets.only(bottom: 12), child: child),
          ],
        ),
      ),
    );
  }
}
