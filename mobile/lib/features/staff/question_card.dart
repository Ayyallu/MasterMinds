import 'package:material_ui/material_ui.dart';

import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../exam/math_text.dart';
import '../exam/question_image.dart';
import 'labels.dart';
import 'questions.dart';

/// A question with its answer, for staff only.
class QuestionCard extends StatelessWidget {
  const QuestionCard(this.question, {super.key, this.menu, this.actions});
  final Question question;
  final Widget? menu;
  final Widget? actions;

  @override
  Widget build(BuildContext context) {
    final q = question;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 10,
          children: [
            Row(
              children: [
                Expanded(
                  child: Wrap(
                    spacing: 14,
                    runSpacing: 6,
                    children: [
                      StatusPill(questionStatusText(context, q.status)),
                      if (q.retired) StatusPill(context.tr('retireQuestion.retiredBadge'), bubble: false),
                      if (q.practice) StatusPill(context.tr('practice.allowedInPractice'), bubble: false),
                      if (q.byAi) StatusPill(context.tr('questionView.ai'), bubble: false),
                    ],
                  ),
                ),
                ?menu,
              ],
            ),
            if (q.reviewNote case final note? when q.status != 'approved')
              Notice(
                '${context.tr(q.status == 'rejected' ? 'reviewReason.sentBackBecause' : 'reviewReason.lastSentBackBecause')} $note',
                isError: false,
              ),
            MathText(q.text, style: Theme.of(context).textTheme.bodyLarge),
            if (q.image case final image?) QuestionImageView(image),
            for (final (i, option) in q.options.indexed)
              Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 12,
                children: [
                  Semantics(
                    label: option.correct ? context.tr('app.correctAnswer') : null,
                    child: AnswerBubble(i, filled: option.correct),
                  ),
                  Expanded(
                    child: Padding(
                      padding: const EdgeInsets.only(top: 4),
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        spacing: 8,
                        children: [
                          MathText(option.text),
                          if (option.image case final image?) QuestionImageView(image, maxHeight: 200),
                        ],
                      ),
                    ),
                  ),
                ],
              ),
            if (q.answer case final answer?)
              Text(
                '${context.tr('questionView.answer')} $answer${q.tolerance == null ? '' : ' (±${q.tolerance})'}',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            if (q.modelAnswer case final text? when text.isNotEmpty)
              Text(
                '${context.tr('descriptive.modelAnswer')} $text',
                style: const TextStyle(fontWeight: FontWeight.w600),
              ),
            if (q.explanation case final text? when text.isNotEmpty)
              MathText('${context.tr('questionView.explanation')} $text', style: mutedText(context)),
            Text(
              joinParts(context, [
                ?typeText(context, q.type),
                ?difficultyText(context, q.difficulty),
                '${context.tr('questionForm.marks')}: ${showNumber(q.marks)}',
                ?q.outcome,
                ?bloomText(context, q.bloom),
                ?q.subject,
                ?q.grade,
                ...q.topics,
                ?q.source,
                'v${q.version}',
              ]),
              style: mutedText(context),
            ),
            ?actions,
          ],
        ),
      ),
    );
  }
}
