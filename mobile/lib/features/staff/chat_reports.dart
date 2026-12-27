import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';
import 'actions.dart';
import 'staff.dart';
import 'staff_lists.dart';
import 'try_chat.dart' show sourcesText;

/// An answer that a student doubted (US-92). The server never says who.
typedef ChatReport = ({
  int id,
  String? course,
  String question,
  String answer,
  String sources,
  String reason,
  String? correction,
  bool inMaterial,
  DateTime at,
});

final chatReportsProvider = FutureProvider.autoDispose
    .family<List<ChatReport>, ({Staff staff, bool corrected})>(
      (ref, key) async => readJson(
        await ref
            .read(sessionApiProvider)
            .get(
              '/institutions/${key.staff.collegeId}/chat/reports',
              query: {'corrected': '${key.corrected}'},
            ),
        (j) => [
          for (final r in (j['reports']! as List<Object?>).cast<Map<String, Object?>>())
            (
              id: r['id']! as int,
              course: r['course_code'] == null ? null : '${r['course_code']} ${r['course_name']}',
              question: r['question']! as String,
              answer: r['answer']! as String,
              sources: sourcesText(r['sources']),
              reason: r['reason']! as String,
              correction: r['correction'] as String?,
              inMaterial: r['in_course_material']! as bool,
              at: readTime(r['created_at'])!,
            ),
        ],
      ),
    );

class ChatReports extends ConsumerStatefulWidget {
  const ChatReports({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<ChatReports> createState() => _ChatReportsState();
}

class _ChatReportsState extends ConsumerState<ChatReports> with PageActions {
  bool _corrected = false;

  Staff get _staff => widget.session.staff;

  @override
  void reload() => ref.invalidate(chatReportsProvider);

  String _path(ChatReport r) => '/institutions/${_staff.collegeId}/chat/reports/${r.id}';

  Future<void> _correct(ChatReport r) async {
    String? saved;
    final done = sent(
      await showDialog<Sent>(
        context: context,
        builder: (_) => _CorrectionDialog(
          report: r,
          send: (text) async {
            await api.post('${_path(r)}/correct', body: {'correction': text});
            saved = text;
          },
        ),
      ),
      done: 'chatReports.saved',
    );
    // Offered to every student next.
    if (done && mounted) await _add(r, saved!);
  }

  Future<void> _add(ChatReport r, String correction) async {
    final college = r.course == null;
    final result = await showDialog<Sent>(
      context: context,
      builder: (_) => _AddDialog(
        report: r,
        correction: correction,
        send: (question) =>
            api.post('${_path(r)}/course-material', body: {'question': question, 'no_exam_questions': true}),
      ),
    );
    sent(result, done: college ? 'chatReports.addedCollege' : 'chatReports.added');
  }

  @override
  Widget build(BuildContext context) {
    final provider = chatReportsProvider((staff: _staff, corrected: _corrected));
    return ListPage(
      title: context.tr('adminLayout.chatReports'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/chat-reports',
      empty: context.tr(_corrected ? 'chatReports.noneCorrected' : 'chatReports.noneWaiting'),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(context.tr('chatReports.subtitle'), style: mutedText(context)),
          SegmentedButton<bool>(
            segments: [
              ButtonSegment(value: false, label: Text(context.tr('chatReports.waiting'))),
              ButtonSegment(value: true, label: Text(context.tr('chatReports.corrected'))),
            ],
            selected: {_corrected},
            onSelectionChanged: (chosen) => setState(() => _corrected = chosen.single),
          ),
        ],
      ),
      row: (r) => _card(context, r),
    );
  }

  Widget _card(BuildContext context, ChatReport r) {
    final language = Localizations.localeOf(context).languageCode;
    return InfoCard(
      key: ValueKey(r.id),
      title: r.course ?? context.tr('collegeDocs.title'),
      pill: r.inMaterial
          ? StatusPill(context.tr(r.course == null ? 'chatReports.inCollege' : 'chatReports.inMaterial'))
          : null,
      lines: [
        Text(DateFormat.yMMMd(language).format(r.at.toLocal()), style: mutedText(context)),
        _Part('chatReports.question', r.question),
        _Part('chatReports.answer', r.answer),
        if (r.sources.isNotEmpty)
          Text(context.tr('tryChat.from', {'pages': r.sources}), style: mutedText(context)),
        _Part('chatReports.reason', r.reason),
        if (r.correction case final correction?) _Part('chatReports.correction', correction),
        if (r.inMaterial) Text(context.tr('app.deleteMaterialFirst'), style: mutedText(context)),
      ],
      action: r.inMaterial
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                if (r.correction case final correction?)
                  FilledButton(
                    onPressed: busy == null ? () => _add(r, correction) : null,
                    child: Text(context.tr(r.course == null ? 'chatReports.addCollege' : 'chatReports.add')),
                  ),
                OutlinedButton(
                  onPressed: busy == null ? () => _correct(r) : null,
                  child: Text(context.tr(r.correction == null ? 'chatReports.write' : 'chatReports.change')),
                ),
              ],
            ),
    );
  }
}

class _Part extends StatelessWidget {
  const _Part(this.label, this.text);
  final String label;
  final String text;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 2,
    children: [
      Text(context.tr(label), style: mutedText(context)),
      MathText(text),
    ],
  );
}

class _CorrectionDialog extends StatefulWidget {
  const _CorrectionDialog({required this.report, required this.send});
  final ChatReport report;
  final Future<void> Function(String) send;

  @override
  State<_CorrectionDialog> createState() => _CorrectionDialogState();
}

class _CorrectionDialogState extends State<_CorrectionDialog> {
  late final _text = TextEditingController(text: widget.report.correction ?? '');

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr(widget.report.correction == null ? 'chatReports.write' : 'chatReports.change'),
    confirm: context.tr('chatReports.save'),
    check: () => _text.text.trim().length < 3 ? tr('app.writeCorrection') : null,
    send: () => widget.send(_text.text.trim()),
    children: [
      TextField(
        controller: _text,
        maxLength: 2000,
        minLines: 4,
        maxLines: 8,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('chatReports.correction'),
          helperText: context.tr('chatReports.correctionHint'),
          helperMaxLines: 4,
          alignLabelWithHint: true,
        ),
      ),
    ],
  );
}

/// Makes a correction a document that the chatbot answers from.
class _AddDialog extends StatefulWidget {
  const _AddDialog({required this.report, required this.correction, required this.send});
  final ChatReport report;
  final String correction;
  final Future<void> Function(String question) send;

  @override
  State<_AddDialog> createState() => _AddDialogState();
}

class _AddDialogState extends State<_AddDialog> {
  late final _question = TextEditingController(text: widget.report.question.characters.take(500).toString());

  @override
  void dispose() {
    _question.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final college = widget.report.course == null;
    return ConfirmedDialog(
      title: context.tr('chatReports.addTitle'),
      body: context.tr(college ? 'chatReports.addHelpCollege' : 'chatReports.addHelp'),
      tick: context.tr('chatReports.confirm'),
      confirm: context.tr(college ? 'chatReports.addCollege' : 'chatReports.add'),
      check: () => _question.text.trim().length < 3 ? tr('app.writeQuestion') : null,
      send: () => widget.send(_question.text.trim()),
      children: [
        TextField(
          controller: _question,
          maxLength: 500,
          minLines: 1,
          maxLines: 5,
          decoration: InputDecoration(
            labelText: context.tr('chatReports.question'),
            helperText: context.tr('chatReports.questionHint'),
            helperMaxLines: 3,
            counterText: '',
          ),
        ),
        _Part('chatReports.correction', widget.correction),
      ],
    );
  }
}
