import 'package:flutter/widgets.dart';

import '../../core/strings.dart';

/// Words for the server's values. A value that a newer server has is shown as
/// it is.
const statusTexts = {
  'draft': 'app.statusDraft',
  'awaiting_approval': 'admin.awaitingApproval',
  'approved': 'app.statusApproved',
  'scheduled': 'admin.scheduled',
  'live': 'admin.live',
  'closed': 'app.statusClosed',
  'results_pending': 'app.statusPending',
  'published': 'app.statusPublished',
  'archived': 'app.statusArchived',
  'cancelled': 'app.statusCancelled',
};
const typeTexts = {
  'single_mcq': 'questionForm.singleChoice',
  'multi_mcq': 'questionForm.multiSelect',
  'true_false': 'questionForm.trueFalse',
  'numerical': 'questionForm.numerical',
};

/// US-11: answered in words and marked by staff; never made by AI, so not in
/// [typeTexts], which the AI screens offer.
const writtenTypeTexts = {'short_answer': 'descriptive.shortAnswer', 'essay': 'descriptive.essay'};
const allTypeTexts = {...typeTexts, ...writtenTypeTexts};
const difficultyTexts = {
  'easy': 'questionForm.easy',
  'medium': 'questionForm.medium',
  'hard': 'questionForm.hard',
};

/// Lowest to highest.
const bloomTexts = {
  'remember': 'app.bloomRemember',
  'understand': 'app.bloomUnderstand',
  'apply': 'app.bloomApply',
  'analyze': 'app.bloomAnalyze',
  'evaluate': 'app.bloomEvaluate',
  'create': 'app.bloomCreate',
};

String? _word(BuildContext context, Map<String, String> texts, String? value) => switch (texts[value]) {
  final key? => context.tr(key),
  null => value,
};

String statusText(BuildContext context, String status) => _word(context, statusTexts, status)!;
String? typeText(BuildContext context, String? type) => _word(context, allTypeTexts, type);
String? difficultyText(BuildContext context, String? value) => _word(context, difficultyTexts, value);
String? bloomText(BuildContext context, String? level) => _word(context, bloomTexts, level);

const questionStatusTexts = {
  'draft': 'adminQuestions.draft',
  'in_review': 'adminQuestions.inReview',
  'approved': 'adminQuestions.approved',
  'rejected': 'adminQuestions.rejected',
};

String questionStatusText(BuildContext context, String status) =>
    _word(context, questionStatusTexts, status)!;

/// The entries of a choice, in the order of [texts].
List<(String, String)> choices(BuildContext context, Map<String, String> texts) => [
  for (final MapEntry(:key, :value) in texts.entries) (key, context.tr(value)),
];

String attemptStatusText(BuildContext context, String status) => _word(context, const {
  'in_progress': 'app.attemptWriting',
  'submitted': 'app.attemptSubmitted',
  'expired': 'app.attemptExpired',
}, status)!;

String memberStatusText(BuildContext context, String status) => _word(context, const {
  'active': 'adminPeople.active',
  'pending': 'adminPeople.pendingApproval',
  'rejected': 'adminPeople.rejectedDisabled',
  'disabled': 'adminPeople.rejectedDisabled',
}, status)!;
