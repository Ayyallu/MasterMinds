import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:printing/printing.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../staff/course_syllabus.dart' show fileSize;
import '../staff/exports.dart';
import 'exam.dart';

typedef MaterialItem = ({int id, String title, String name, String type, int bytes, int? pages});
typedef MaterialCourse = ({String name, bool locked, DateTime? lockedUntil, List<MaterialItem> files});

/// Not kept on the phone: faculty can close a file at any time.
final materialProvider = FutureProvider.autoDispose.family<List<MaterialCourse>, Student>(
  (ref, student) async => readJson(
    await ref
        .watch(sessionApiProvider)
        .get('/student/material', query: {'institution_id': '${student.collegeId}'}),
    (j) => [
      for (final c in (j['courses']! as List<Object?>).cast<Map<String, Object?>>())
        (
          name: '${c['code']} ${c['name']}',
          locked: c['locked']! as bool,
          lockedUntil: DateTime.tryParse('${c['locked_until'] ?? ''}'),
          files: [
            for (final f in (c['files']! as List<Object?>).cast<Map<String, Object?>>())
              (
                id: f['id']! as int,
                title: f['title']! as String,
                name: f['filename']! as String,
                type: f['content_type']! as String,
                bytes: f['size_bytes']! as int,
                pages: f['page_count'] as int?,
              ),
          ],
        ),
    ],
  ),
);

/// Files that faculty let the students of a course read (US-126).
class MaterialScreen extends ConsumerStatefulWidget {
  const MaterialScreen({super.key, required this.student});
  final Student student;

  @override
  ConsumerState<MaterialScreen> createState() => _MaterialScreenState();
}

class _MaterialScreenState extends ConsumerState<MaterialScreen> {
  /// The app draws every page of a PDF; a very long one goes to a PDF app.
  static const _maxPages = 60;

  int? _busy;
  late final Timer _timer;
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    // An exam can start or end while this page is open.
    _timer = Timer.periodic(const Duration(minutes: 1), (_) => _reload());
    _lifecycle = AppLifecycleListener(onResume: _reload);
  }

  @override
  void dispose() {
    _timer.cancel();
    _lifecycle.dispose();
    super.dispose();
  }

  void _reload() => ref.invalidate(materialProvider(widget.student));

  String _path(MaterialItem f) => '/student/material/${f.id}';

  Future<void> _run(MaterialItem f, Future<void> Function() open) async {
    setState(() => _busy = f.id);
    await open();
    if (!mounted) return;
    setState(() => _busy = null);
    _reload(); // a refusal may mean that an exam has started
  }

  Future<void> _open(MaterialItem f) => openFileScreen(context, () async {
    final bytes = await ref.read(sessionApiProvider).download(_path(f));
    if (!mounted) return;
    unawaited(
      Navigator.push<void>(
        context,
        MaterialPageRoute(
          builder: (_) => _Reader(file: f, bytes: bytes),
        ),
      ),
    );
  });

  Future<void> _save(MaterialItem f) => shareFile(
    context,
    ref,
    path: _path(f),
    name: f.name.replaceAll(RegExp(r'[/\\]'), '-'),
    mimeType: f.type,
  );

  @override
  Widget build(BuildContext context) {
    final provider = materialProvider(widget.student);
    final state = ref.watch(provider);
    Future<void> again() async {
      try {
        final _ = await ref.refresh(provider.future);
      } on ApiException {
        /* shown below */
      }
    }

    final courses = state.value;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('material.title'))),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: [
            Text(context.tr('material.subtitle'), style: mutedText(context)),
            if (state case AsyncError(:final error, isLoading: false)) ...[
              Notice(error is ApiException ? error.message : context.tr('material.failed')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ] else if (courses == null)
              const PageLoading()
            else if (courses.isEmpty)
              InfoCard(
                title: context.tr('material.none'),
                icon: Icons.menu_book_outlined,
                lines: [Text(context.tr('material.noneBody'), style: mutedText(context))],
              )
            else
              for (final course in courses) ...[
                PageHeading(course.name),
                if (course.locked)
                  Notice(
                    course.lockedUntil == null
                        ? context.tr('material.locked')
                        : context.tr('material.lockedUntil', {
                            'when': showTime(context, course.lockedUntil!),
                          }),
                    isError: false,
                  ),
                for (final f in course.files) _file(context, f),
              ],
          ],
        ),
      ),
    );
  }

  Widget _file(BuildContext context, MaterialItem f) {
    final isPdf = f.type == 'application/pdf';
    return InfoCard(
      title: f.title,
      lines: [
        Text(
          joinParts(context, [
            isPdf ? 'PDF' : 'TXT',
            if (f.pages case final n?) context.tr('material.pages', {'n': '$n'}),
            fileSize(f.bytes),
          ]),
          style: mutedText(context),
        ),
      ],
      action: ButtonRow([
        if (!isPdf || (f.pages ?? 0) <= _maxPages)
          SubmitButton(
            label: context.tr('material.open'),
            busy: _busy == f.id,
            onPressed: () => _busy == null ? _run(f, () => _open(f)) : null,
          ),
        OutlinedButton(
          onPressed: _busy == null ? () => _run(f, () => _save(f)) : null,
          child: Text(
            context.tr('material.save'),
            semanticsLabel: context.tr('material.saveAria', {'title': f.title}),
          ),
        ),
      ]),
    );
  }
}

/// Shows a file in the app, so that no copy stays on the phone.
class _Reader extends StatelessWidget {
  const _Reader({required this.file, required this.bytes});
  final MaterialItem file;
  final Uint8List bytes;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(file.title)),
    body: file.type == 'application/pdf'
        ? PdfPreview(
            build: (_) => bytes,
            useActions: false,
            dynamicLayout: false,
            onError: (context, _) =>
                Padding(padding: const EdgeInsets.all(16), child: Notice(context.tr('material.failed'))),
          )
        : SafeArea(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(16),
              child: SelectableText(utf8.decode(bytes, allowMalformed: true)),
            ),
          ),
  );
}
