import 'dart:async';
import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show NumberFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'actions.dart';
import 'exports.dart';
import 'questions.dart';
import 'staff_lists.dart';
import 'syllabus.dart';
import 'try_chat.dart';
import 'upload_dialog.dart';

/// "820 KB" or "1.4 MB".
String fileSize(int bytes) =>
    bytes < 1024 * 1024 ? '${(bytes / 1024).ceil()} KB' : '${(bytes / 1024 / 1024).toStringAsFixed(1)} MB';

/// The documents of a course: for AI, and for the chatbot when shared
/// (US-91).
class CourseSyllabus extends ConsumerStatefulWidget {
  const CourseSyllabus({super.key, required this.session, required this.course});
  final SignedInStaff session;
  final CourseKey course;

  @override
  ConsumerState<CourseSyllabus> createState() => _CourseSyllabusState();
}

class _CourseSyllabusState extends ConsumerState<CourseSyllabus> with PageActions {
  String get _path => '${coursePath(widget.course)}/syllabus';
  bool get _chat => widget.session.me.chatColleges.contains(widget.session.college.id);

  /// US-135: scanned pages are read in the background.
  Timer? _timer;

  @override
  void initState() {
    super.initState();
    _timer = Timer.periodic(const Duration(seconds: 5), (_) {
      final inView = WidgetsBinding.instance.lifecycleState != AppLifecycleState.paused;
      final state = ref.read(syllabusProvider(widget.course));
      final waits = state.value?.documents.any((d) => d.isReading) ?? false;
      if (inView && !state.isLoading && waits) reload();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  @override
  void reload() => ref.invalidate(syllabusProvider(widget.course));

  Future<void> _upload(int maxBytes) => _send(
    maxBytes,
    title: tr('courseSyllabus.uploadSyllabus'),
    help: tr('courseSyllabus.pdfOrPlainTextUp', {'maxMb': '${maxBytes ~/ (1024 * 1024)}'}),
  );

  /// US-134: a new chapter of the textbook.
  Future<void> _addChapter(SyllabusList list) => _send(
    list.maxBytes,
    title: tr('chapters.add'),
    help: tr('chapters.help', {'maxMb': '${list.maxBytes ~/ (1024 * 1024)}'}),
    nextChapter: min(100, list.documents.fold(0, (n, d) => max(n, d.chapter ?? 0)) + 1),
  );

  Future<void> _replace(Syllabus d, int maxBytes) => _send(
    maxBytes,
    title: tr('chapters.replaceAria', {'title': d.title}),
    help: tr('chapters.replaceHelp'),
    replaced: d,
  );

  Future<void> _send(
    int maxBytes, {
    required String title,
    required String help,
    int? nextChapter,
    Syllabus? replaced,
  }) async {
    final isChapter = nextChapter != null || replaced != null;
    Syllabus? added;
    final done = sent(
      await showDialog<Sent>(
        context: context,
        builder: (_) => UploadDialog(
          title: title,
          help: help,
          maxBytes: maxBytes,
          nextChapter: nextChapter,
          asksTitle: replaced == null,
          tick: isChapter ? tr('chapters.rights') : null,
          tooLarge: isChapter ? tr('chapters.tooLarge', {'maxMb': '${maxBytes ~/ (1024 * 1024)}'}) : null,
          send: (file) async => added = Syllabus.fromJson(
            (await (replaced == null
                    ? api.upload(_path, file)
                    : api.upload('$_path/${replaced.id}/file', file, method: 'PUT')))!
                as Map<String, Object?>,
          ),
        ),
      ),
    );
    if (!done || !mounted || added == null) return;
    final document = added!;
    if (document.isReading) {
      showMessage(context, tr('scans.uploaded', {'title': document.title}));
    } else if (document.isReadable) {
      showMessage(
        context,
        tr('courseSyllabus.uploadedReadyForAiGeneration', {
          'title': document.title,
          'length': '${document.sections.length}',
        }),
      );
    } else {
      await tell(context, tr('courseSyllabus.uploadedButNoTextCould', {'title': document.title}), [
        document.scanError ?? tr('app.scanHint'),
      ]);
    }
  }

  /// US-135: pictures of the pages go to the AI provider.
  Future<void> _read(Syllabus d) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => ConfirmedDialog(
        title: tr('scans.readAria', {'title': d.title}),
        body: tr('scans.readHelp', {'pages': pageRanges(d.unread)}),
        tick: tr('scans.rights'),
        confirm: tr('scans.read'),
        send: () => api.post('$_path/${d.id}/scan', body: {'rights_confirmed': true}),
      ),
    ),
    done: 'scans.reading',
  );

  Future<void> _share(Syllabus d) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => ConfirmedDialog(
        title: tr('courseSyllabus.shareTitle', {'title': d.title}),
        body: tr('courseSyllabus.shareHelp'),
        tick: tr('courseSyllabus.noExamQuestions'),
        confirm: tr('courseSyllabus.share'),
        send: () => _setShared(d, true),
      ),
    ),
    done: 'app.saved',
  );

  Future<Object?> _setShared(Syllabus d, bool shared) =>
      api.put('$_path/${d.id}/sharing', body: {'shared': shared, 'no_exam_questions': shared});

  /// US-126: the file itself, also without the chatbot and for a scan.
  Future<void> _letRead(Syllabus d) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => ConfirmedDialog(
        title: tr('courseSyllabus.readTitle', {'title': d.title}),
        body: tr('courseSyllabus.readHelp'),
        tick: tr('courseSyllabus.noExamQuestions'),
        confirm: tr('courseSyllabus.letRead'),
        send: () => _setOpen(d, true),
      ),
    ),
    done: 'app.saved',
  );

  Future<Object?> _setOpen(Syllabus d, bool open) =>
      api.put('$_path/${d.id}/reading', body: {'readable': open, 'no_exam_questions': open});

  Future<void> _delete(Syllabus d) async {
    if (await askFirst(
      context,
      title: tr('courseSyllabus.delete3', {'title': d.title}),
      body: tr('courseSyllabus.theFileIsRemovedQuestions'),
      confirm: tr('courseSyllabus.delete'),
    )) {
      await act(d.id, () => api.delete('$_path/${d.id}'), done: 'app.deleted');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = syllabusProvider(widget.course);
    return LoadedList(
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      content: (list) => [
        if (list.documents.isEmpty)
          Text(
            [
              context.tr('courseSyllabus.noSyllabusYet'),
              if (list.canManage) context.tr('courseSyllabus.uploadTheSyllabusOrUnit').trim(),
            ].join(' '),
            style: mutedText(context),
          ),
        for (final d in list.documents) _document(context, d, list),
        if (list.canManage) ...[
          OutlinedButton.icon(
            icon: const Icon(Icons.menu_book_outlined),
            onPressed: busy == null ? () => _addChapter(list) : null,
            label: Text(context.tr('chapters.add')),
          ),
          OutlinedButton.icon(
            icon: const Icon(Icons.upload_file_outlined),
            onPressed: busy == null ? () => _upload(list.maxBytes) : null,
            label: Text(context.tr('courseSyllabus.uploadSyllabus')),
          ),
        ],
        if (_chat && list.canManage && list.documents.any((d) => d.isShared))
          TryChat(path: '${coursePath(widget.course)}/chat/try'),
      ],
    );
  }

  Widget _document(BuildContext context, Syllabus d, SyllabusList list) => InfoCard(
    key: ValueKey(d.id),
    title: d.title,
    pill: d.isReading
        ? StatusPill(context.tr('scans.reading'))
        : !d.isReadable
        ? StatusPill(
            context.tr(
              d.scanError != null
                  ? 'scans.couldNotRead'
                  : d.unread.isNotEmpty
                  ? 'scans.notRead'
                  : 'courseSyllabus.noTextFound',
            ),
          )
        : _chat && d.isShared
        ? StatusPill(context.tr('courseSyllabus.studentsCanAsk'))
        : null,
    menu: MoreMenu({
      if (d.sections.isNotEmpty)
        'scans.check': () => Navigator.push<void>(
          context,
          MaterialPageRoute(
            builder: (_) => _TextPage(course: widget.course, document: d),
          ),
        ),
      'courseSyllabus.download': () => shareFile(
        context,
        ref,
        path: '$_path/${d.id}/download',
        name: d.filename.replaceAll(RegExp(r'[/\\]'), '-'),
        mimeType: d.type,
      ),
      if (list.canManage && !d.isReading && d.unread.isNotEmpty) 'scans.read': () => _read(d),
      if (list.canManage && d.chapter != null) 'chapters.replace': () => _replace(d, list.maxBytes),
      if (list.canManage && d.isOpen)
        'courseSyllabus.stopRead': () => act(d.id, () => _setOpen(d, false), done: 'app.saved'),
      if (list.canManage && !d.isOpen) 'courseSyllabus.letRead': () => _letRead(d),
      if (_chat && list.canManage && d.isShared)
        'courseSyllabus.stopSharing': () => act(d.id, () => _setShared(d, false), done: 'app.saved'),
      if (_chat && list.canManage && !d.isShared && d.isReadable) 'courseSyllabus.share': () => _share(d),
      if (list.canManage) 'courseSyllabus.delete': () => _delete(d),
    }, enabled: busy == null),
    lines: [
      if (d.isOpen) IconLine(Icons.visibility_outlined, context.tr('courseSyllabus.readable')),
      Text('${d.filename} · ${fileSize(d.bytes)}', style: mutedText(context)),
      if (d.isReadable)
        Text(
          '${context.tr('courseSyllabus.sectionCount', {'n': '${d.sections.length}'})} '
          '${context.tr('courseSyllabus.characters', {'total_chars': NumberFormat.decimalPattern('en_IN').format(d.chars)})}',
        )
      else if (d.isReading)
        Text(context.tr('scans.readingLong'))
      else if (d.unread.isEmpty)
        Text(context.tr('app.scanHint')),
      if (!d.isReading && d.unread.isNotEmpty) ...[
        Text(context.tr('scans.unread', {'pages': pageRanges(d.unread)})),
        if (d.scanError case final error?) Text(error, style: mutedText(context)),
      ],
      Text('${context.tr('courseSyllabus.questions')}: ${d.questions}', style: mutedText(context)),
    ],
  );
}

/// The pages of a document; a tap shows what was read from one.
class _TextPage extends StatelessWidget {
  const _TextPage({required this.course, required this.document});
  final CourseKey course;
  final Syllabus document;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(document.title)),
    body: SafeArea(
      child: ListView.builder(
        itemCount: document.sections.length + 1,
        itemBuilder: (context, i) {
          if (i == 0) {
            return Padding(
              padding: const EdgeInsets.all(16),
              child: Text(context.tr('scans.checkHelp'), style: mutedText(context)),
            );
          }
          final section = document.sections[i - 1];
          final key = (course: course, documentId: document.id, sectionId: section.id);
          return ListTile(
            title: Text(section.label),
            subtitle: section.preview.isEmpty
                ? null
                : Text(section.preview, maxLines: 2, overflow: TextOverflow.ellipsis),
            onTap: () => showDialog<void>(
              context: context,
              builder: (_) => Consumer(
                builder: (_, ref, _) => LoadedDialog(
                  title: section.label,
                  state: ref.watch(sectionTextProvider(key)),
                  onRetry: () => ref.invalidate(sectionTextProvider(key)),
                  content: (text) => [SelectableText(text)],
                ),
              ),
            ),
          );
        },
      ),
    ),
  );
}
