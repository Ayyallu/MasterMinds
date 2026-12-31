import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/form_page.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';
import 'exam_detail.dart' show FactsCard;
import 'exams.dart';
import 'exports.dart';
import 'labels.dart';
import 'results.dart';
import 'staff.dart';

const _flagTexts = {
  'too_hard': 'itemAnalysis.flag.too_hard',
  'too_easy': 'itemAnalysis.flag.too_easy',
  'low_discrimination': 'itemAnalysis.flag.low_discrimination',
  'negative_discrimination': 'itemAnalysis.flag.negative_discrimination',
  'unused_distractor': 'itemAnalysis.flag.unused_distractor',
};

/// How hard the questions were and which outcomes were reached (US-90).
class ExamAnalysis extends ConsumerStatefulWidget {
  const ExamAnalysis({super.key, required this.session, required this.examId});
  final SignedInStaff session;
  final int examId;

  @override
  ConsumerState<ExamAnalysis> createState() => _ExamAnalysisState();
}

class _ExamAnalysisState extends ConsumerState<ExamAnalysis> {
  final _typed = TextEditingController(text: '60');
  int _target = 60;
  String? _wrong;

  ExamKey get _exam => (staff: widget.session.staff, id: widget.examId);

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  void _apply() {
    final wrong = wholeNumberProblem(tr('itemAnalysis.targetLabel'), _typed.text, max: 100) == null
        ? null
        : tr('itemAnalysis.targetRange');
    setState(() {
      _wrong = wrong;
      if (wrong == null) _target = int.parse(_typed.text);
    });
  }

  @override
  Widget build(BuildContext context) {
    final provider = analysisProvider((exam: _exam, target: _target));
    final state = ref.watch(provider);
    final analysis = state.value;
    return Scaffold(
      appBar: AppBar(
        title: Text(context.tr('app.questionAnalysis')),
        actions: [
          MoreMenu({
            'adminResults.exportCsv': () => shareFile(
              context,
              ref,
              path: '${examPath(_exam)}/analysis.csv',
              query: {'target': '$_target'},
              name: 'exam-${widget.examId}-item-analysis.csv',
            ),
            'app.openWebsite': () => openWebsite(context, ref, '/admin/results?exam=${widget.examId}'),
          }, enabled: analysis != null),
        ],
      ),
      body: SafeArea(
        child: PageList(
          onRefresh: () async {
            try {
              ref.invalidate(provider);
              await ref.read(provider.future);
            } on ApiException {
              /* shown below */
            }
          },
          children: [
            if (state.error case final error? when !state.isLoading)
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
            if (analysis == null) ...[
              if (state.isLoading) const PageLoading(),
            ] else if (analysis.students == 0)
              Text(context.tr('itemAnalysis.noScores'), style: mutedText(context))
            else
              ..._content(context, analysis),
          ],
        ),
      ),
    );
  }

  String _percent(num? value) => value == null ? '-' : '$value%';

  List<Widget> _content(BuildContext context, Analysis a) => [
    Text(
      '${context.tr('itemAnalysis.summary', {'students': '${a.students}', 'average': _percent(a.average)})} '
      '${a.hasDiscrimination ? context.tr('itemAnalysis.explain') : context.tr('itemAnalysis.tooFew', {'n': '${a.discriminationFrom}'})}',
      style: mutedText(context),
    ),
    Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      spacing: 12,
      children: [
        Expanded(
          child: NumberField(label: context.tr('itemAnalysis.targetLabel'), controller: _typed),
        ),
        OutlinedButton(onPressed: _apply, child: Text(context.tr('itemAnalysis.apply'))),
      ],
    ),
    if (_wrong case final wrong?) Notice(wrong),
    _attainment(context, context.tr('itemAnalysis.byCo', {'target': '${a.target}'}), a.outcomes, (n) => n),
    _attainment(context, context.tr('itemAnalysis.byBloom'), a.bloom, (n) => bloomText(context, n) ?? n),
    if (a.topics.any((t) => t.name != null))
      _attainment(context, context.tr('itemAnalysis.byTopic'), a.topics, (n) => n),
    PageHeading(context.tr('itemAnalysis.questionsHeading')),
    for (final q in a.questions) _question(context, q),
  ];

  Widget _attainment(
    BuildContext context,
    String title,
    List<Attainment> rows,
    String Function(String) nameOf,
  ) => InfoCard(
    title: title,
    lines: [
      for (final r in rows)
        MergeSemantics(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 4,
            children: [
              Row(
                spacing: 12,
                children: [
                  Expanded(
                    child: Text(
                      r.name == null ? context.tr('itemAnalysis.notTagged') : nameOf(r.name!),
                      style: const TextStyle(fontWeight: FontWeight.w600),
                    ),
                  ),
                  Text(
                    _percent(r.percent),
                    semanticsLabel: '${context.tr('itemAnalysis.attainment')} ${_percent(r.percent)}',
                    style: const TextStyle(fontWeight: FontWeight.w600),
                  ),
                ],
              ),
              ExcludeSemantics(
                child: LinearProgressIndicator(
                  value: ((r.percent ?? 0) / 100).clamp(0, 1).toDouble(),
                  minHeight: 6,
                  borderRadius: BorderRadius.circular(3),
                ),
              ),
              Text(
                [
                  '${context.tr('itemAnalysis.questions')}: ${r.questions}',
                  '${context.tr('itemAnalysis.average')}: ${_percent(r.average)}',
                  if (r.students > 0)
                    '${context.tr('itemAnalysis.reachedTarget')}: ${r.reached} / ${r.students}',
                ].join('\n'),
                style: mutedText(context),
              ),
            ],
          ),
        ),
    ],
  );

  Widget _question(BuildContext context, AnalysedQuestion q) => InfoCard(
    title: '${context.tr('itemAnalysis.question')} ${q.number}',
    lines: [
      MathText(q.text),
      if (q.flags.isNotEmpty)
        Wrap(
          spacing: 8,
          runSpacing: 8,
          children: [
            for (final flag in q.flags)
              StatusPill(_flagTexts[flag] == null ? flag : context.tr(_flagTexts[flag]!)),
          ],
        ),
      FactsCard.plain({
        context.tr('itemAnalysis.correct'): [
          '${q.correct} / ${q.students}',
          if (q.blank > 0) context.tr('itemAnalysis.omitted', {'n': '${q.blank}'}),
        ].join('\n'),
        context.tr('itemAnalysis.facility'): '${q.facility ?? '-'}',
        context.tr('itemAnalysis.discrimination'): '${q.discrimination ?? '-'}',
        if (q.outcome != null || q.bloom != null)
          context.tr('itemAnalysis.tags'): [?q.outcome, ?bloomText(context, q.bloom)].join(' · '),
      }),
      if (q.options.isNotEmpty)
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          shape: const Border(),
          title: Text(context.tr('itemAnalysis.showOptions')),
          children: [
            for (final o in q.options)
              ListTile(
                contentPadding: EdgeInsets.zero,
                leading: Icon(
                  o.correct ? Icons.check_circle : Icons.radio_button_unchecked,
                  color: o.correct ? Theme.of(context).colorScheme.primary : null,
                  semanticLabel: o.correct ? context.tr('itemAnalysis.key') : null,
                ),
                title: MathText(o.text),
                subtitle: Text(context.tr('itemAnalysis.chosen', {'n': '${o.chosen}', 'p': '${o.percent}'})),
              ),
          ],
        ),
    ],
  );
}
