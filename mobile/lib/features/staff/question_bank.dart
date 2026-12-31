import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'labels.dart';
import 'question_card.dart';
import 'question_form.dart';
import 'questions.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// Finds questions and decides on them (US-86).
class QuestionBank extends ConsumerStatefulWidget {
  const QuestionBank({
    super.key,
    required this.session,
    this.status,
    this.mine = false,
    this.jobId,
    this.questionId,
  });
  final SignedInStaff session;

  /// Null shows the questions in review, which is what a reviewer looks for.
  final String? status;
  final bool mine;
  final int? jobId;
  final int? questionId;

  @override
  ConsumerState<QuestionBank> createState() => _QuestionBankState();
}

class _QuestionBankState extends ConsumerState<QuestionBank> {
  late QuestionFilter _filter = (
    status: questionStatusTexts.containsKey(widget.status)
        ? widget.status
        : widget.jobId == null && widget.questionId == null
        ? 'in_review'
        : null,
    type: null,
    difficulty: null,
    bloom: null,
    courseId: null,
    outcomeId: null,
    topic: '',
    retired: false,
    mine: widget.mine,
    jobId: widget.jobId,
    questionId: widget.questionId,
  );
  int? _busy;

  Staff get _staff => (userId: widget.session.me.id, collegeId: widget.session.college.id);
  String get _path => '/institutions/${_staff.collegeId}';
  bool get _isAdmin => widget.session.isAdmin;

  Future<void> _send(String path, {Object? body, bool? approve}) => ref
      .read(sessionApiProvider)
      .send('POST', path, body: body, query: approve == null ? null : {'approve': '$approve'});

  /// Says how it ended and loads the list again, also after a refusal:
  /// another person may have been faster.
  void _ended(ApiException? error, String done) {
    if (!mounted) return;
    setState(() => _busy = null);
    showMessage(context, error?.message ?? tr(done), isError: error != null);
    ref
      ..invalidate(questionsProvider)
      ..invalidate(dashboardProvider(_staff));
  }

  Future<void> _do(Question q, String path, String done, {bool? approve}) async {
    setState(() => _busy = q.versionId);
    ApiException? error;
    try {
      await _send(path, approve: approve);
    } on ApiException catch (e) {
      error = e;
    }
    _ended(error, done);
  }

  Future<void> _sendBack(Question q) async {
    final sent = await askReason(
      context,
      title: tr('reviewReason.sendBackQuestion'),
      confirm: tr('reviewReason.sendBack'),
      helper: tr('reviewReason.shownToAuthor'),
      example: tr('reviewReason.questionPlaceholder'),
      send: (reason) =>
          _send('$_path/versions/${q.versionId}/review', approve: false, body: {'reason': reason}),
    );
    if (sent != null) _ended(sent.error, 'adminQuestions.versionRejected');
  }

  /// US-106: on the question itself, so no new version is made.
  Future<void> _practice(Question q, bool allowed) async {
    setState(() => _busy = q.versionId);
    ApiException? error;
    try {
      await ref
          .read(sessionApiProvider)
          .send('PUT', '$_path/questions/${q.id}/practice', body: {'allowed': allowed});
    } on ApiException catch (e) {
      error = e;
    }
    _ended(error, allowed ? 'practice.allowedSaved' : 'practice.notAllowedSaved');
  }

  Future<void> _retire(Question q) async {
    if (await askFirst(
      context,
      title: tr('retireQuestion.confirmTitle'),
      body: tr('retireQuestion.confirmMessage'),
      confirm: tr('retireQuestion.retire'),
    )) {
      await _do(q, '$_path/questions/${q.id}/retire', 'retireQuestion.retired');
    }
  }

  Future<void> _tags(Question q) async {
    final sent = await showDialog<Sent>(
      context: context,
      builder: (_) => _TagsDialog(staff: _staff, question: q),
    );
    if (sent != null) _ended(sent.error, 'adminQuestions.tagsSaved');
  }

  Future<void> _share(Question q) async {
    final sent = await showDialog<Sent>(
      context: context,
      builder: (_) => _ShareDialog(
        question: q,
        send: (body) => _send('$_path/versions/${q.versionId}/share-global', body: body),
      ),
    );
    if (sent != null) _ended(sent.error, 'adminQuestions.sharedItBecomesVisibleTo');
  }

  /// A page of its own that nothing leads to later: the entries hold the
  /// answer, so they are not kept on the phone.
  Future<void> _write([Question? q]) async {
    final saved = await Navigator.push<bool>(
      context,
      MaterialPageRoute(
        builder: (_) => QuestionForm(staff: _staff, question: q),
      ),
    );
    if (saved != true || !mounted) return;
    // A new question and a new version are drafts.
    setState(() => _filter = _withStatus('draft'));
    _ended(null, q == null ? 'adminQuestions.questionCreatedAsDraft' : 'adminQuestions.savedAsANewDraft');
  }

  Map<String, Future<void> Function()> _more(Question q) => q.retired
      ? {
          'adminQuestions.edit': () async => showMessage(context, tr('app.restoreFirst'), isError: true),
          if (_isAdmin)
            'retireQuestion.restore': () =>
                _do(q, '$_path/questions/${q.id}/restore', 'retireQuestion.restored'),
        }
      : {
          'adminQuestions.edit': () => _write(q),
          if (q.practice)
            'app.stopPractice': () => _practice(q, false)
          // Short-answer and essay questions need marking (US-11), and hard ones are too hard (US-133).
          else if (!writtenTypeTexts.containsKey(q.type) && q.difficulty != 'hard')
            'app.allowPractice': () => _practice(q, true),
          if (_isAdmin || q.status == 'draft' || q.status == 'rejected')
            'adminQuestions.tags': () => _tags(q),
          if (_isAdmin && q.status == 'approved' && q.byAi)
            'adminQuestions.shareToGlobalLibrary': () => _share(q),
          if (_isAdmin) 'retireQuestion.retire': () => _retire(q),
        };

  Widget _row(Question q) {
    final more = _more(q);
    final idle = _busy == null;
    return QuestionCard(
      q,
      key: ValueKey(q.versionId),
      menu: more.isEmpty ? null : MoreMenu(more, enabled: idle),
      actions: q.retired
          ? null
          : q.status == 'draft'
          ? SubmitButton(
              label: context.tr('adminQuestions.submitForReview'),
              busy: _busy == q.versionId,
              onPressed: () => idle
                  ? _do(q, '$_path/versions/${q.versionId}/submit', 'adminQuestions.submittedForReview')
                  : null,
            )
          : q.status != 'in_review' || !q.canReview
          ? null
          : ButtonRow([
              OutlinedButton(
                onPressed: idle ? () => _sendBack(q) : null,
                child: Text(context.tr('reviewReason.sendBack')),
              ),
              SubmitButton(
                label: context.tr('adminQuestions.approve'),
                busy: _busy == q.versionId,
                onPressed: () => _do(
                  q,
                  '$_path/versions/${q.versionId}/review',
                  'adminQuestions.versionApproved',
                  approve: true,
                ),
              ),
            ]),
    );
  }

  Future<void> _openFilters() async {
    final chosen = await showDialog<QuestionFilter>(
      context: context,
      builder: (_) => _FilterDialog(staff: _staff, filter: _filter),
    );
    if (chosen != null && mounted) setState(() => _filter = chosen);
  }

  QuestionFilter _withStatus(String? status) => (
    status: status,
    type: _filter.type,
    difficulty: _filter.difficulty,
    bloom: _filter.bloom,
    courseId: _filter.courseId,
    outcomeId: _filter.outcomeId,
    topic: _filter.topic,
    retired: _filter.retired,
    mine: _filter.mine,
    jobId: _filter.jobId,
    questionId: _filter.questionId,
  );

  @override
  Widget build(BuildContext context) {
    final provider = questionsProvider((staff: _staff, filter: _filter));
    final set =
        [
          _filter.type, _filter.difficulty, _filter.bloom, _filter.courseId, _filter.outcomeId, //
        ].nonNulls.length +
        [
          _filter.topic.isNotEmpty,
          _filter.retired,
          _filter.mine,
          _filter.jobId != null,
          _filter.questionId != null,
        ].where((on) => on).length;
    return ListPage<Question>(
      title: context.tr('adminQuestions.questionBank'),
      // What this person can decide comes first.
      state: ref
          .watch(provider)
          .whenData((all) => [...all.where((q) => q.canReview), ...all.where((q) => !q.canReview)]),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/questions',
      empty: context.tr('adminQuestions.noQuestionsMatch'),
      row: _row,
      add: (context.tr('adminQuestions.newQuestion'), _write),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 8,
        children: [
          if (_filter.questionId != null) Notice(context.tr('adminQuestions.onlyThis'), isError: false),
          if (_filter.jobId case final id?)
            Notice(context.tr('aiJobs.onlyThese', {'id': '$id'}), isError: false),
          FilterChips(
            values: const [
              null,
              ...['in_review', 'draft', 'approved', 'rejected'],
            ],
            chosen: _filter.status,
            label: (status) =>
                status == null ? context.tr('app.allStatuses') : questionStatusText(context, status),
            onChosen: (status) => setState(() => _filter = _withStatus(status)),
          ),
          FilterButton(count: set, onPressed: _openFilters),
        ],
      ),
    );
  }
}

class _FilterDialog extends ConsumerStatefulWidget {
  const _FilterDialog({required this.staff, required this.filter});
  final Staff staff;
  final QuestionFilter filter;

  @override
  ConsumerState<_FilterDialog> createState() => _FilterDialogState();
}

class _FilterDialogState extends ConsumerState<_FilterDialog> {
  late var _course = widget.filter.courseId;
  late var _outcome = widget.filter.outcomeId;
  late var _bloom = widget.filter.bloom;
  late var _type = widget.filter.type;
  late var _difficulty = widget.filter.difficulty;
  late var _retired = widget.filter.retired;
  late var _mine = widget.filter.mine;
  late final _topic = TextEditingController(text: widget.filter.topic);

  @override
  void dispose() {
    _topic.dispose();
    super.dispose();
  }

  void _close({bool clear = false}) => Navigator.pop<QuestionFilter>(context, (
    status: widget.filter.status,
    type: clear ? null : _type,
    difficulty: clear ? null : _difficulty,
    bloom: clear ? null : _bloom,
    courseId: clear ? null : _course,
    outcomeId: clear ? null : _outcome,
    topic: clear ? '' : _topic.text.trim(),
    retired: !clear && _retired,
    mine: !clear && _mine,
    jobId: clear ? null : widget.filter.jobId,
    questionId: clear ? null : widget.filter.questionId,
  ));

  @override
  Widget build(BuildContext context) {
    final courses = ref.watch(coursesProvider(widget.staff)).value ?? const [];
    final any = context.tr('adminQuestions.any');
    return AlertDialog(
      scrollable: true,
      title: Text(context.tr('app.filters')),
      content: SizedBox(
        width: 440,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          spacing: 16,
          children: [
            ChoiceField(
              label: context.tr('adminQuestions.course'),
              value: _course,
              options: courses,
              none: context.tr('adminQuestions.anyCourse'),
              onChanged: (id) => setState(() {
                _course = id;
                _outcome = null;
              }),
            ),
            if (_course case final course?)
              OutcomeField(
                staff: widget.staff,
                courseId: course,
                value: _outcome,
                none: context.tr('adminQuestions.anyOutcome'),
                onChanged: (id) => setState(() => _outcome = id),
              ),
            ChoiceField(
              label: context.tr('adminQuestions.bloomsLevel'),
              value: _bloom,
              options: choices(context, bloomTexts),
              none: context.tr('adminQuestions.anyLevel'),
              onChanged: (level) => setState(() => _bloom = level),
            ),
            ChoiceField(
              label: context.tr('adminQuestions.type'),
              value: _type,
              options: choices(context, allTypeTexts),
              none: context.tr('adminQuestions.allTypes'),
              onChanged: (type) => setState(() => _type = type),
            ),
            ChoiceField(
              label: context.tr('adminQuestions.difficulty'),
              value: _difficulty,
              options: choices(context, difficultyTexts),
              none: any,
              onChanged: (difficulty) => setState(() => _difficulty = difficulty),
            ),
            TextField(
              controller: _topic,
              maxLength: 128,
              decoration: InputDecoration(labelText: context.tr('questionForm.topic'), counterText: ''),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(context.tr('app.onlyMine')),
              value: _mine,
              onChanged: (on) => setState(() => _mine = on),
            ),
            SwitchListTile(
              contentPadding: EdgeInsets.zero,
              title: Text(context.tr('retireQuestion.retiredQuestions')),
              value: _retired,
              onChanged: (on) => setState(() => _retired = on),
            ),
          ],
        ),
      ),
      actions: [
        TextButton(onPressed: () => _close(clear: true), child: Text(context.tr('app.clearFilters'))),
        FilledButton(onPressed: _close, child: Text(context.tr('adminQuestions.search'))),
      ],
    );
  }
}

/// The course outcomes of a course; says so when they cannot be loaded.
class OutcomeField extends ConsumerWidget {
  const OutcomeField({
    super.key,
    required this.staff,
    required this.courseId,
    required this.value,
    required this.none,
    required this.onChanged,
  });
  final Staff staff;
  final int courseId;
  final int? value;
  final String none;
  final ValueChanged<int?> onChanged;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(outcomesProvider((staff: staff, courseId: courseId)));
    return switch (state) {
      AsyncError(:final error) => Notice(
        error is ApiException ? error.message : context.tr('app.serverError'),
      ),
      _ => ChoiceField(
        label: context.tr('adminQuestions.courseOutcome'),
        value: value,
        options: [for (final o in state.value ?? const <Outcome>[]) (o.id, '${o.code}: ${o.description}')],
        none: none,
        onChanged: state.hasValue ? onChanged : null,
      ),
    };
  }
}

class _TagsDialog extends ConsumerStatefulWidget {
  const _TagsDialog({required this.staff, required this.question});
  final Staff staff;
  final Question question;

  @override
  ConsumerState<_TagsDialog> createState() => _TagsDialogState();
}

class _TagsDialogState extends ConsumerState<_TagsDialog> {
  late var _bloom = widget.question.bloom;
  late var _outcome = widget.question.outcomeId;

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminQuestions.bloomsLevelAndCourseOutcome'),
    confirm: context.tr('adminQuestions.saveTags'),
    check: () => null,
    send: () => ref
        .read(sessionApiProvider)
        .put(
          '/institutions/${widget.staff.collegeId}/versions/${widget.question.versionId}/tags',
          body: {'bloom_level': _bloom, 'co_id': _outcome},
        ),
    children: [
      ChoiceField(
        label: context.tr('adminQuestions.bloomsLevel'),
        value: _bloom,
        options: choices(context, bloomTexts),
        none: context.tr('adminQuestions.notTagged'),
        onChanged: (level) => setState(() => _bloom = level),
      ),
      if (widget.question.courseId case final course?)
        OutcomeField(
          staff: widget.staff,
          courseId: course,
          value: _outcome,
          none: context.tr('adminQuestions.notTagged'),
          onChanged: (id) => setState(() => _outcome = id),
        )
      else
        Text(context.tr('adminQuestions.thisQuestionHasNoCourse'), style: mutedText(context)),
    ],
  );
}

class _ShareDialog extends StatefulWidget {
  const _ShareDialog({required this.question, required this.send});
  final Question question;
  final Future<void> Function(Map<String, Object?> body) send;

  @override
  State<_ShareDialog> createState() => _ShareDialogState();
}

class _ShareDialogState extends State<_ShareDialog> {
  late final _subject = TextEditingController(text: widget.question.subject);
  late final _grade = TextEditingController(text: widget.question.grade);
  late final _topics = TextEditingController(text: widget.question.topics.join(', '));

  @override
  void dispose() {
    _subject.dispose();
    _grade.dispose();
    _topics.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminQuestions.shareToGlobalLibrary'),
    confirm: context.tr('adminQuestions.share'),
    check: () => _subject.text.trim().isEmpty ? tr('app.subjectNeeded') : null,
    send: () => widget.send({
      'subject': _subject.text.trim(),
      'grade': _grade.text.trim().isEmpty ? null : _grade.text.trim(),
      'topics': [
        for (final topic in _topics.text.split(','))
          if (topic.trim().isNotEmpty) topic.trim(),
      ],
    }),
    children: [
      Text(context.tr('adminQuestions.anAnonymousCopyGoesTo')),
      TextField(
        controller: _subject,
        maxLength: 128,
        decoration: InputDecoration(labelText: context.tr('adminQuestions.subject'), counterText: ''),
      ),
      TextField(
        controller: _grade,
        maxLength: 64,
        decoration: InputDecoration(labelText: context.tr('adminQuestions.levelOptional'), counterText: ''),
      ),
      TextField(
        controller: _topics,
        decoration: InputDecoration(
          labelText: context.tr('adminQuestions.topicsOptional'),
          helperText: context.tr('adminQuestions.commaSeparated'),
        ),
      ),
    ],
  );
}
