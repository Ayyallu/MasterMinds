import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';

/// What a student reported about a question, and what became of it (US-129).
typedef QuestionReport = ({String? outcome, String? reply});

QuestionReport? readReport(Object? json) => switch (json) {
  final Map<String, Object?> j => (outcome: j['outcome'] as String?, reply: j['reply'] as String?),
  _ => null,
};

/// Where the student saw the question: `attempt_id` or `practice_id`.
typedef ReportSource = ({String field, int id});

const reportReasons = {
  'unclear': 'questionReport.unclear',
  'no_answer': 'questionReport.no_answer',
  'many_answers': 'questionReport.many_answers',
  'broken': 'questionReport.broken',
  'other': 'questionReport.other',
};

const _outcomes = {
  'corrected': 'questionReport.corrected',
  'retired': 'questionReport.retired',
  'nothing_wrong': 'questionReport.nothing_wrong',
};

/// "Report this question", or the report with its answer. It never changes a
/// mark.
class ReportQuestion extends ConsumerStatefulWidget {
  const ReportQuestion({
    super.key,
    required this.source,
    required this.versionId,
    required this.number,
    required this.report,
  });
  final ReportSource source;
  final int versionId;
  final int number;
  final QuestionReport? report;

  @override
  ConsumerState<ReportQuestion> createState() => _ReportQuestionState();
}

class _ReportQuestionState extends ConsumerState<ReportQuestion> {
  bool _sent = false;

  Future<void> _open() async {
    final result = await showDialog<Sent>(
      context: context,
      builder: (_) => _ReportDialog(
        send: (reason, comment) => ref
            .read(sessionApiProvider)
            .post(
              '/student/question-reports',
              body: {
                widget.source.field: widget.source.id,
                'version_id': widget.versionId,
                'reason': reason,
                'comment': comment.isEmpty ? null : comment,
              },
            ),
      ),
    );
    if (result == null || !mounted) return;
    final error = result.error;
    showMessage(context, error?.message ?? tr('questionReport.thanks'), isError: error != null);
    if (error == null) setState(() => _sent = true);
  }

  @override
  Widget build(BuildContext context) {
    final report = widget.report ?? (_sent ? (outcome: null, reply: null) : null);
    if (report == null) {
      return Align(
        alignment: AlignmentDirectional.centerStart,
        child: TextButton.icon(
          icon: const Icon(Icons.outlined_flag),
          label: Text(
            context.tr('questionReport.button'),
            semanticsLabel: context.tr('questionReport.aria', {'n': '${widget.number}'}),
          ),
          onPressed: _open,
        ),
      );
    }
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 4,
      children: [
        IconLine(
          Icons.flag,
          joinParts(context, [
            context.tr('questionReport.reported'),
            if (_outcomes[report.outcome] case final outcome?) context.tr(outcome),
          ]),
        ),
        if (report.reply case final reply?) ...[
          Text(context.tr('questionReport.reply'), style: mutedText(context)),
          Text(reply),
        ],
      ],
    );
  }
}

class _ReportDialog extends StatefulWidget {
  const _ReportDialog({required this.send});
  final Future<Object?> Function(String reason, String comment) send;

  @override
  State<_ReportDialog> createState() => _ReportDialogState();
}

class _ReportDialogState extends State<_ReportDialog> {
  String? _reason;
  final _comment = TextEditingController();

  @override
  void dispose() {
    _comment.dispose();
    super.dispose();
  }

  String? _check() => _reason == null
      ? tr('questionReport.reason')
      : _reason == 'other' && _comment.text.trim().length < 3
      ? tr('questionReport.comment')
      : null;

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('questionReport.button'),
    confirm: context.tr('questionReport.send'),
    check: _check,
    send: () => widget.send(_reason!, _comment.text.trim()),
    children: [
      Notice(context.tr('questionReport.note'), isError: false),
      ChoiceField<String>(
        label: context.tr('questionReport.reason'),
        value: _reason,
        options: [for (final MapEntry(:key, :value) in reportReasons.entries) (key, context.tr(value))],
        onChanged: (reason) => setState(() => _reason = reason),
      ),
      TextField(
        controller: _comment,
        maxLength: 500,
        minLines: 2,
        maxLines: 6,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('questionReport.comment'),
          helperText: context.tr('questionReport.commentHint'),
          helperMaxLines: 4,
          alignLabelWithHint: true,
        ),
      ),
    ],
  );
}
