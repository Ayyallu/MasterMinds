import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../student/certificates.dart';
import '../student/exam.dart' show showMarks;
import 'attempt.dart' show textLimits;
import 'exam_controller.dart' show ExamKey;
import 'math_text.dart';
import 'question_image.dart';
import 'report_question.dart';

typedef ResultQuestion = ({
  String text,
  QuestionImageRef? image,
  List<({String text, bool chosen, bool isCorrect, QuestionImageRef? image})> options,
  bool isNumber,
  bool isWritten,
  String? number,
  String? comment,
  bool answered,
  num marks,
  num awarded,
  bool? correct,
  String? correctNumber,
  String? tolerance,
  String? explanation,

  /// Null when the server says nothing about reports (US-129).
  ({int versionId, QuestionReport? report})? reporting,
});

ResultQuestion readAnswered(Map<String, Object?> q) => (
  text: q['text'] as String? ?? '',
  image: QuestionImageRef.fromJson(q['image']),
  options: [
    for (final o in (q['options'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
      (
        text: o['text']! as String,
        chosen: o['selected']! as bool,
        isCorrect: o['is_correct'] as bool? ?? false,
        image: QuestionImageRef.fromJson(o['image']),
      ),
  ],
  isNumber: q['type'] == 'numerical',
  isWritten: textLimits.containsKey(q['type']),
  number: q['your_answer'] as String?,
  comment: q['comment'] as String?,
  answered: q['answered']! as bool,
  marks: q['marks']! as num,
  awarded: q['awarded']! as num,
  correct: q['correct'] as bool?,
  correctNumber: q['correct_answer'] as String?,
  tolerance: q['tolerance'] as String?,
  explanation: q['explanation'] as String?,
  reporting: q.containsKey('report')
      ? (versionId: q['version_id']! as int, report: readReport(q['report']))
      : null,
);

/// `GET /attempts/{id}/result`: this student's own answers, never the key,
/// except for a submitted practice test (US-106, owner decision 2026-12-29).
class Result {
  Result.fromJson(Map<String, Object?> j)
    : title = j['exam_title'] as String? ?? '',
      practice = j['practice'] as bool? ?? false,
      number = j['attempt_no'] as int?,
      total = j['total_marks']! as num,
      awarded = j['awarded_marks']! as num,
      skillTest = switch (j['skill_test']) {
        final Map<String, Object?> s => (
          skill: s['skill']! as String,
          percent: s['pass_percent']! as int,
          passed: s['passed']! as bool,
          certificate: switch (s['certificate']) {
            final Map<String, Object?> c => readCertificate(c),
            _ => null,
          },
        ),
        _ => null,
      },
      questions = [
        for (final q in (j['questions']! as List<Object?>).cast<Map<String, Object?>>()) readAnswered(q),
      ];

  final String title;
  final bool practice;
  final int? number;
  final num total;
  final num awarded;
  final List<ResultQuestion> questions;

  /// US-130: only for a skill test.
  final ({String skill, int percent, bool passed, Certificate? certificate})? skillTest;
}

/// Loaded each time it is opened, because a college can correct marks; it is
/// not kept on the phone.
final resultProvider = FutureProvider.autoDispose.family<Result, ExamKey>((ref, key) async {
  final json = await ref.watch(sessionApiProvider).get('/attempts/${key.attemptId}/result');
  try {
    return Result.fromJson(json! as Map<String, Object?>);
  } on Object {
    throw ApiException(0, tr('app.serverError'));
  }
});

/// A released result (US-78).
class ResultScreen extends ConsumerWidget {
  const ResultScreen({super.key, required this.examKey});
  final ExamKey examKey;

  @override
  Widget build(BuildContext context, WidgetRef ref) => Scaffold(
    appBar: AppBar(title: Text(context.tr('result.title'))),
    body: switch (ref.watch(resultProvider(examKey))) {
      AsyncData(value: final result) => PageColumn(
        alignment: Alignment.topCenter,
        children: [
          _Total(result),
          for (final (i, question) in result.questions.indexed)
            AnsweredQuestionCard(i + 1, question, source: (field: 'attempt_id', id: examKey.attemptId)),
          const SizedBox(height: 16),
          Text(
            context.tr(result.practice ? 'result.practiceNote' : 'result.noKeyNote'),
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ],
      ),
      // The server says why: not released, or not scored.
      AsyncError(:final error, isLoading: false) => PageColumn(
        alignment: Alignment.topCenter,
        children: [
          Notice(error is ApiException ? error.message : context.tr('result.loadFailed')),
          const SizedBox(height: 16),
          OutlinedButton(
            onPressed: () => ref.invalidate(resultProvider(examKey)),
            child: Text(context.tr('app.retry')),
          ),
        ],
      ),
      _ => Center(child: CircularProgressIndicator(semanticsLabel: context.tr('result.loading'))),
    },
  );
}

class _Total extends StatelessWidget {
  const _Total(this.result);
  final Result result;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Card(
          child: Padding(
            padding: const EdgeInsets.all(20),
            child: Row(
              spacing: 16,
              children: [
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    spacing: 6,
                    children: [
                      Text(
                        (result.title.isEmpty ? context.tr('result.exam') : result.title) +
                            (result.number == null
                                ? ''
                                : context.tr('result.attemptN', {'n': '${result.number}'})),
                        style: TextStyle(color: theme.colorScheme.onSurfaceVariant),
                      ),
                      Text(
                        '${showMarks(result.awarded)} '
                        '${context.tr('result.marksOf', {'total': showMarks(result.total)})}',
                        key: const Key('total'),
                        style: theme.textTheme.headlineSmall,
                      ),
                    ],
                  ),
                ),
                if (result.total > 0) _Percent(result.awarded / result.total),
              ],
            ),
          ),
        ),
        if (result.skillTest case final test?) ...[const SizedBox(height: 12), _SkillTest(test)],
        const SizedBox(height: 24),
        Semantics(
          header: true,
          child: Text(context.tr('result.yourAnswers'), style: theme.textTheme.titleLarge),
        ),
      ],
    );
  }
}

/// US-130: whether the student passed, and the certificate.
class _SkillTest extends StatelessWidget {
  const _SkillTest(this.test);
  final ({String skill, int percent, bool passed, Certificate? certificate}) test;

  @override
  Widget build(BuildContext context) {
    final title = context.tr('certificate.skillTest', {'skill': test.skill});
    final lines = [
      Text(
        joinParts(context, [
          context.tr(test.passed ? 'certificate.passed' : 'certificate.notPassed'),
          context.tr('certificate.needed', {'percent': '${test.percent}'}),
        ]),
      ),
      if (!test.passed && test.certificate?.valid != null) Text(context.tr('certificate.otherAttempt')),
    ];
    return switch (test.certificate) {
      final certificate? => CertificateCard(certificate, title: title, lines: lines),
      null => InfoCard(title: title, icon: Icons.workspace_premium_outlined, lines: lines),
    };
  }
}

/// The share of the marks, as on the website.
class _Percent extends StatelessWidget {
  const _Percent(this.share);
  final double share;

  @override
  Widget build(BuildContext context) => SizedBox.square(
    dimension: 76,
    child: Stack(
      fit: StackFit.expand,
      children: [
        ExcludeSemantics(
          child: CircularProgressIndicator(
            value: share.clamp(0, 1),
            strokeWidth: 7,
            strokeCap: StrokeCap.round,
            backgroundColor: Theme.of(context).colorScheme.surfaceContainerHighest,
          ),
        ),
        Padding(
          padding: const EdgeInsets.all(14),
          child: FittedBox(
            child: Text(
              '${(share * 100).round()}%',
              textDirection: TextDirection.ltr,
              style: Theme.of(context).textTheme.titleMedium,
            ),
          ),
        ),
      ],
    ),
  );
}

/// One question after it was answered: in a result, and in practice, where
/// marks do not matter (US-124).
class AnsweredQuestionCard extends StatelessWidget {
  const AnsweredQuestionCard(
    this.number,
    this.question, {
    super.key,
    required this.source,
    this.withMarks = true,
  });
  final ReportSource source;
  final bool withMarks;
  final int number;
  final ResultQuestion question;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final scheme = theme.colorScheme;
    final (icon, label) = switch (question.correct) {
      _ when question.isWritten => (Icons.rate_review, 'result.marked'),
      true => (Icons.check_circle, 'result.correct'),
      false => (Icons.cancel, 'result.incorrect'),
      null => (Icons.info, 'result.reviewed'),
    };
    return Card(
      margin: const EdgeInsets.only(top: 12),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 10,
          children: [
            Wrap(
              alignment: WrapAlignment.spaceBetween,
              spacing: 12,
              runSpacing: 4,
              children: [
                Text(
                  context.tr('result.questionN', {'n': '$number'}),
                  style: TextStyle(color: scheme.onSurfaceVariant),
                ),
                Wrap(
                  spacing: 6,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    Icon(
                      icon,
                      size: 18,
                      color: question.correct == false && !question.isWritten ? scheme.error : scheme.primary,
                    ),
                    Text(context.tr(label)),
                    if (withMarks)
                      Text(
                        '${showMarks(question.awarded)} / ${showMarks(question.marks)}',
                        textDirection: TextDirection.ltr,
                        style: const TextStyle(fontWeight: FontWeight.w600),
                      ),
                  ],
                ),
              ],
            ),
            MathText(question.text, style: theme.textTheme.bodyLarge),
            if (question.image case final image?) QuestionImageView(image),
            for (final option in question.options)
              withZoomButton(
                option.image,
                MergeSemantics(
                  child: Container(
                    padding: const EdgeInsets.all(12),
                    decoration: BoxDecoration(
                      borderRadius: BorderRadius.circular(12),
                      border: Border.all(
                        color: option.chosen ? scheme.primary : scheme.outlineVariant,
                        width: option.chosen ? 2 : 1,
                      ),
                    ),
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        MathText(option.text, style: theme.textTheme.bodyLarge),
                        if (option.image case final image?)
                          QuestionImageView(image, maxHeight: 200, zoom: false),
                        if (option.isCorrect)
                          Text(
                            context.tr('result.correctAnswer'),
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: scheme.tertiary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                        if (option.chosen)
                          Text(
                            context.tr('result.yourAnswer'),
                            style: theme.textTheme.bodySmall?.copyWith(
                              color: scheme.primary,
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                      ],
                    ),
                  ),
                ),
              ),
            if (!question.answered)
              Text(context.tr('result.notAnswered'), style: TextStyle(color: scheme.onSurfaceVariant))
            else if (question.isNumber)
              Text('${context.tr('result.yourAnswerIs')}\u2068${question.number}\u2069')
            else if (question.isWritten)
              Container(
                key: const Key('written'),
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  borderRadius: BorderRadius.circular(12),
                  border: Border.all(color: scheme.outlineVariant),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  children: [
                    Text(context.tr('result.yourAnswer'), style: theme.textTheme.bodySmall),
                    Text(question.number ?? '', style: theme.textTheme.bodyLarge),
                  ],
                ),
              ),
            if (question.isNumber && question.correctNumber != null)
              Text(
                '${context.tr('result.correctAnswerIs')}\u2068${question.correctNumber}'
                '${question.tolerance != null && num.tryParse(question.tolerance!) != 0 ? ' \u00b1 ${question.tolerance}' : ''}\u2069',
              ),
            if (question.explanation case final explanation? when explanation.isNotEmpty)
              Container(
                padding: const EdgeInsets.all(12),
                decoration: BoxDecoration(
                  color: scheme.surfaceContainerHighest,
                  borderRadius: BorderRadius.circular(12),
                ),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 4,
                  children: [
                    Text(context.tr('result.explanation'), style: TextStyle(color: scheme.onSurfaceVariant)),
                    MathText(explanation, style: theme.textTheme.bodyMedium),
                  ],
                ),
              ),
            if (question.comment case final comment?)
              Text('${context.tr('result.teacherComment')} $comment', key: const Key('comment')),
            if (question.reporting case final reporting?)
              ReportQuestion(
                source: source,
                versionId: reporting.versionId,
                number: number,
                report: reporting.report,
              ),
          ],
        ),
      ),
    );
  }
}
