import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/report_question.dart' show reportReasons;
import 'actions.dart';
import 'labels.dart';
import 'question_card.dart';
import 'questions.dart';
import 'staff.dart';
import 'staff_lists.dart';

const _outcomes = {
  'corrected': 'questionReports.corrected',
  'retired': 'questionReports.retired',
  'nothing_wrong': 'questionReports.nothing_wrong',
};

/// A question that students reported, once with all its reports (US-129). The
/// server never says who.
typedef ReportedQuestion = ({
  Question question,
  String course,
  int reports,
  List<({String reason, int count})> reasons,
  List<String> comments,
  bool shared,
  bool canRetire,
  ({int number, String status})? newVersion,
  String? outcome,
  String? reply,
});

final questionReportsProvider = FutureProvider.autoDispose
    .family<List<ReportedQuestion>, ({Staff staff, bool answered})>(
      (ref, key) async => readJson(
        await ref
            .read(sessionApiProvider)
            .get(
              '/institutions/${key.staff.collegeId}/question-reports',
              query: {'decided': '${key.answered}'},
            ),
        (j) => [
          for (final r in (j['questions']! as List<Object?>).cast<Map<String, Object?>>())
            (
              question: Question.fromJson(r['question']! as Map<String, Object?>),
              course: r['course_code'] == null ? '' : '${r['course_code']} ${r['course_name']}',
              reports: r['reports']! as int,
              reasons: [
                for (final x in (r['reasons']! as List<Object?>).cast<Map<String, Object?>>())
                  (reason: x['reason']! as String, count: x['count']! as int),
              ],
              comments: [...(r['comments']! as List<Object?>).cast<String>()],
              shared: r['shared']! as bool,
              canRetire: r['can_retire']! as bool,
              newVersion: switch (r['new_version']) {
                final Map<String, Object?> v => (
                  number: v['version_no']! as int,
                  status: v['status']! as String,
                ),
                _ => null,
              },
              outcome: r['outcome'] as String?,
              reply: r['reply'] as String?,
            ),
        ],
      ),
    );

class QuestionReports extends ConsumerStatefulWidget {
  const QuestionReports({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<QuestionReports> createState() => _QuestionReportsState();
}

class _QuestionReportsState extends ConsumerState<QuestionReports> with PageActions {
  bool _answered = false;

  Staff get _staff => widget.session.staff;

  @override
  void reload() => ref.invalidate(questionReportsProvider);

  Future<void> _answer(ReportedQuestion r) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _AnswerDialog(
        reported: r,
        send: (outcome, reply) => api.post(
          '/institutions/${_staff.collegeId}/question-reports/${r.question.id}',
          body: {'outcome': outcome, 'reply': reply},
        ),
      ),
    ),
    done: 'questionReports.sent',
  );

  @override
  Widget build(BuildContext context) {
    final provider = questionReportsProvider((staff: _staff, answered: _answered));
    return ListPage(
      title: context.tr('questionReports.title'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/question-reports',
      empty: context.tr(_answered ? 'questionReports.noneAnswered' : 'questionReports.noneWaiting'),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(context.tr('questionReports.subtitle'), style: mutedText(context)),
          SegmentedButton<bool>(
            segments: [
              ButtonSegment(value: false, label: Text(context.tr('questionReports.waiting'))),
              ButtonSegment(value: true, label: Text(context.tr('questionReports.answered'))),
            ],
            selected: {_answered},
            onSelectionChanged: (chosen) => setState(() => _answered = chosen.single),
          ),
        ],
      ),
      row: (r) => QuestionCard(r.question, actions: _reports(context, r)),
    );
  }

  Widget _reports(BuildContext context, ReportedQuestion r) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      const Divider(height: 8),
      if (r.course.isNotEmpty) Text(r.course, style: Theme.of(context).textTheme.titleSmall),
      Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          StatusPill(context.tr('questionReports.count', {'n': '${r.reports}'})),
          if (r.shared) StatusPill(context.tr('questionReports.shared')),
        ],
      ),
      Text(context.tr('questionReports.reasons'), style: mutedText(context)),
      for (final x in r.reasons)
        Text('${context.tr(reportReasons[x.reason] ?? 'questionReport.other')}: ${x.count}'),
      if (r.comments.isNotEmpty) ...[
        Text(context.tr('questionReports.comments'), style: mutedText(context)),
        for (final comment in r.comments) Text(comment),
      ],
      if (r.newVersion case final version?)
        IconLine(
          Icons.history_edu_outlined,
          context.tr('questionReports.newVersion', {
            'n': '${version.number}',
            'status': questionStatusText(context, version.status),
          }),
        ),
      if (r.outcome case final outcome?) ...[
        IconLine(Icons.check_circle_outline, context.tr(_outcomes[outcome] ?? 'questionReports.answered')),
        if (r.reply case final reply?) Text(reply),
      ] else ...[
        FilledButton(
          onPressed: busy == null ? () => _answer(r) : null,
          child: Text(context.tr('questionReports.answer')),
        ),
        // A question of the shared library is not in the college's bank.
        if (!r.shared)
          OutlinedButton(
            onPressed: () => context.go('/staff/questions?question=${r.question.id}'),
            child: Text(context.tr('questionReports.open')),
          ),
      ],
    ],
  );
}

class _AnswerDialog extends StatefulWidget {
  const _AnswerDialog({required this.reported, required this.send});
  final ReportedQuestion reported;
  final Future<Object?> Function(String outcome, String reply) send;

  @override
  State<_AnswerDialog> createState() => _AnswerDialogState();
}

class _AnswerDialogState extends State<_AnswerDialog> {
  String? _outcome;
  final _reply = TextEditingController();

  @override
  void dispose() {
    _reply.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final r = widget.reported;
    final hint = switch (_outcome) {
      'corrected' => 'questionReports.correctedHint',
      'retired' => 'questionReports.retiredHint',
      'nothing_wrong' => 'questionReports.nothingHint',
      _ => null,
    };
    return FormDialog(
      title: context.tr('questionReports.answer'),
      confirm: context.tr('questionReports.send'),
      keepOnConflict: true,
      check: () => _outcome == null
          ? tr('questionReports.outcome')
          : _reply.text.trim().length < 3
          ? tr('questionReports.reply')
          : null,
      send: () => widget.send(_outcome!, _reply.text.trim()),
      children: [
        ChoiceField<String>(
          label: context.tr('questionReports.outcome'),
          value: _outcome,
          options: [
            if (r.newVersion != null) ('corrected', context.tr('questionReports.corrected')),
            if (r.canRetire) ('retired', context.tr('questionReports.retired')),
            ('nothing_wrong', context.tr('questionReports.nothing_wrong')),
          ],
          onChanged: (outcome) => setState(() => _outcome = outcome),
        ),
        if (hint != null) Text(context.tr(hint), style: mutedText(context)),
        // Why the other choices are missing.
        if (r.newVersion == null && !r.shared)
          IconLine(Icons.info_outline, context.tr('questionReports.correctFirst')),
        if (!r.canRetire) IconLine(Icons.info_outline, context.tr('questionReports.retireAdmin')),
        TextField(
          controller: _reply,
          maxLength: 500,
          minLines: 2,
          maxLines: 6,
          textCapitalization: TextCapitalization.sentences,
          decoration: InputDecoration(
            labelText: context.tr('questionReports.reply'),
            helperText: context.tr('questionReports.replyHint'),
            helperMaxLines: 5,
            alignLabelWithHint: true,
          ),
        ),
      ],
    );
  }
}
