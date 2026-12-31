import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';
import '../student/reminders.dart' show clockProvider;
import 'exams.dart';
import 'labels.dart';
import 'schedule_exam.dart';
import 'staff.dart';

/// One exam: its settings, its questions without keys, and what this person
/// may do with it now (US-83). The server decides again on every action.
class ExamDetailScreen extends ConsumerStatefulWidget {
  const ExamDetailScreen({super.key, required this.session, required this.examId});
  final SignedInStaff session;
  final int examId;

  @override
  ConsumerState<ExamDetailScreen> createState() => _ExamDetailScreenState();
}

class _ExamDetailScreenState extends ConsumerState<ExamDetailScreen> {
  String? _busy;
  String? _error;
  Timer? _timer;
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: () => ref.invalidate(examDetailProvider(_key)));
  }

  @override
  void dispose() {
    _timer?.cancel();
    _lifecycle.dispose();
    super.dispose();
  }

  /// Asks for the status again when the exam should start or end. The server
  /// decides it, so with a wrong phone clock it is asked a little later again.
  void _watchClock(ExamDetail exam) {
    _timer?.cancel();
    final next = switch (exam.status) {
      'scheduled' => exam.startAt,
      'live' => exam.endAt,
      _ => null,
    };
    if (next == null) return;
    final left = next.difference(ref.read(clockProvider)()) + const Duration(seconds: 2);
    if (left > const Duration(days: 1)) return;
    const soon = Duration(seconds: 30);
    _timer = Timer(left.isNegative ? soon : left, () {
      if (mounted) unawaited(_refresh());
    });
  }

  Staff get _staff => (userId: widget.session.me.id, collegeId: widget.session.college.id);
  ExamKey get _key => (staff: _staff, id: widget.examId);

  Future<void> _refresh() async {
    ref.invalidate(examPreviewProvider(_key));
    try {
      ref.invalidate(examDetailProvider(_key));
      await ref.read(examDetailProvider(_key).future);
    } on ApiException {
      /* shown by build */
    }
  }

  Future<Object?> _post(String action, [Object? body]) =>
      ref.read(sessionApiProvider).post('${examPath(_key)}/$action', body: body);

  /// Afterwards the exam is loaded again in any case: another person may have
  /// been faster, or the answer was lost on the way.
  Future<void> _ended(ApiException? error, String done) async {
    if (!mounted) return;
    setState(() {
      _busy = null;
      _error = error?.message;
    });
    if (error == null) {
      showMessage(context, tr(done));
    }
    ref
      ..invalidate(dashboardProvider(_staff))
      ..invalidate(staffExamsProvider(_staff));
    await _refresh();
  }

  Future<void> _do(String action, String done, [Object? body]) async {
    setState(() {
      _busy = action;
      _error = null;
    });
    ApiException? error;
    try {
      await _post(action, body);
    } on ApiException catch (e) {
      error = e;
    }
    await _ended(error, done);
  }

  Future<void> _edit() async {
    await context.push('/staff/exams/${widget.examId}/edit');
    if (mounted) await _refresh();
  }

  Future<void> _sendBack() async {
    final sent = await askReason(
      context,
      title: tr('reviewReason.sendBackExam'),
      confirm: tr('reviewReason.sendBack'),
      helper: tr('reviewReason.shownToAuthor'),
      example: tr('reviewReason.examPlaceholder'),
      send: (reason) => _post('reject', {'reason': reason}),
    );
    if (sent != null) await _ended(sent.error, 'adminExamsExamId.examRejected');
  }

  Future<void> _schedule(ExamDetail exam) async {
    var zone = exam.zone;
    if (exam.startAt == null) {
      // The college's zone, as on the website.
      setState(() => _busy = 'schedule');
      try {
        final profile = await ref.read(sessionApiProvider).get('/institutions/${_staff.collegeId}/profile');
        if (profile case {'time_zone': final String own}) zone = own;
      } on ApiException {
        /* the exam's own zone does as well */
      }
      if (!mounted) return;
      setState(() => _busy = null);
    }
    final sent = await showDialog<Sent>(
      context: context,
      builder: (_) => ScheduleDialog(exam: exam, zone: zone, send: (body) => _post('schedule', body)),
    );
    if (sent != null) await _ended(sent.error, 'adminExamsExamId.examScheduled');
  }

  Future<void> _reopen() async {
    if (await askFirst(
      context,
      title: tr('app.reopenTitle'),
      body: tr('app.reopenBody'),
      confirm: tr('adminExamsExamId.reopen'),
    )) {
      await _do('reopen', 'adminExamsExamId.examReopened');
    }
  }

  Future<void> _close() async {
    if (await askFirst(
      context,
      title: tr('adminExamsExamId.closeThisExamNow'),
      body: tr('adminExamsExamId.studentsCanNoLongerStart'),
      confirm: tr('adminExamsExamId.closeExam'),
    )) {
      await _do('close', 'adminExamsExamId.examClosed');
    }
  }

  Future<void> _cancel(ExamDetail exam) async {
    if (exam.status == 'live') {
      final close = await askFirst(
        context,
        title: tr('adminExamsExamId.cancelExam'),
        body: tr('app.closeInstead'),
        confirm: tr('adminExamsExamId.closeExamNow'),
      );
      if (close && mounted) await _close();
      return;
    }
    final sent = await askReason(
      context,
      title: tr('adminExamsExamId.cancelThisExam'),
      body: tr('adminExamsExamId.studentsWillNoLongerSee'),
      confirm: tr('adminExamsExamId.cancelExam'),
      example: tr('adminExamsExamId.eGExamMovedTo'),
      helper: tr('adminExamsExamId.keptInTheAuditLog'),
      send: (reason) => _post('cancel', {'reason': reason}),
    );
    if (sent != null) await _ended(sent.error, 'adminExamsExamId.examCancelled');
  }

  Future<void> _archive() async {
    if (await askFirst(
      context,
      title: tr('adminExamsExamId.archiveThisExam'),
      body: tr('adminExamsExamId.itMovesOutOfThe'),
      confirm: tr('adminExamsExamId.archive'),
    )) {
      await _do('archive', 'adminExamsExamId.examArchived');
    }
  }

  /// The rarer and heavier actions, in the menu at the top.
  Map<String, Future<void> Function()> _more(ExamDetail exam) => !widget.session.isAdmin
      ? const {}
      : {
          if (const {'approved', 'scheduled'}.contains(exam.status)) 'adminExamsExamId.reopen': _reopen,
          if (exam.status == 'scheduled') 'adminExamsExamId.closeExamNow': _close,
          if (const {'draft', 'awaiting_approval', 'approved', 'scheduled', 'live'}.contains(exam.status))
            'adminExamsExamId.cancelExam': () => _cancel(exam),
        };

  @override
  Widget build(BuildContext context) {
    ref.listen(examDetailProvider(_key), (_, next) {
      if (next.value case final exam? when !next.isLoading) _watchClock(exam);
    });
    final state = ref.watch(examDetailProvider(_key));
    final exam = state.value;
    final more = exam == null ? const <String, Future<void> Function()>{} : _more(exam);
    final actions = exam == null ? const <Widget>[] : _actions(context, exam);
    return Scaffold(
      appBar: AppBar(
        title: Text(context.tr('adminExamsExamId.exam')),
        actions: [
          IconButton(
            tooltip: context.tr('app.openWebsite'),
            icon: const Icon(Icons.open_in_new),
            onPressed: () => openWebsite(context, ref, '/admin/exams/${widget.examId}'),
          ),
          if (more.isNotEmpty) MoreMenu(more, enabled: _busy == null),
        ],
      ),
      bottomNavigationBar: actions.isEmpty ? null : ActionBar(actions),
      body: SafeArea(
        child: PageList(
          onRefresh: _refresh,
          children: [
            if (_error case final error?) Notice(error),
            if (state.error case final error? when !state.isLoading) ...[
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              FilledButton(onPressed: _refresh, child: Text(context.tr('app.retry'))),
            ],
            if (exam != null) ..._content(context, exam) else if (state.isLoading) const PageLoading(),
          ],
        ),
      ),
    );
  }

  List<Widget> _actions(BuildContext context, ExamDetail exam) => [
    if (exam.status == 'draft') ...[
      OutlinedButton(
        onPressed: _busy == null ? _edit : null,
        child: Text(context.tr('adminExamsExamId.edit')),
      ),
      SubmitButton(
        label: context.tr('adminExamsExamId.submitForApproval'),
        busy: _busy == 'submit',
        onPressed: () => _do('submit', 'adminExamsExamId.submittedForApproval'),
      ),
    ],
    if (exam.status == 'awaiting_approval' && widget.session.decidesFor(exam.departmentId)) ...[
      OutlinedButton(
        onPressed: _busy == null ? _sendBack : null,
        child: Text(context.tr('reviewReason.sendBack')),
      ),
      SubmitButton(
        label: context.tr('adminExamsExamId.approve'),
        busy: _busy == 'approve',
        onPressed: () => _do('approve', 'adminExamsExamId.examApproved'),
      ),
    ],
    if (widget.session.isAdmin && exam.status == 'approved')
      SubmitButton(
        label: context.tr('adminExamsExamId.schedule'),
        busy: _busy != null,
        onPressed: () => _schedule(exam),
      ),
    if (widget.session.isAdmin && exam.status == 'live')
      SubmitButton(
        label: context.tr('adminExamsExamId.closeExamNow'),
        busy: _busy != null,
        onPressed: _close,
      ),
    if (widget.session.isAdmin && exam.status == 'published')
      SubmitButton(label: context.tr('adminExamsExamId.archive'), busy: _busy != null, onPressed: _archive),
  ];

  List<Widget> _content(BuildContext context, ExamDetail exam) {
    String yes(bool value) => context.tr(value ? 'adminExamsExamId.yes' : 'adminExamsExamId.no');
    String time(DateTime? value) => value == null
        ? context.tr('adminExamsExamId.notScheduled')
        : showTimeInZone(context, value, exam.zone);
    final notSet = context.tr('adminExamsExamId.notSet');
    final preview = ref.watch(examPreviewProvider(_key));
    return [
      PageHeading(exam.title, large: true),
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: StatusPill(statusText(context, exam.status), live: exam.status == 'live'),
      ),
      if (exam.sentBackBecause case final reason?
          when const {'draft', 'awaiting_approval'}.contains(exam.status))
        Notice('${context.tr('reviewReason.examSentBack')} $reason', isError: false),
      if (const {'live', 'closed', 'results_pending', 'published', 'archived'}.contains(exam.status))
        FilledButton.tonalIcon(
          onPressed: () => context.push('/staff/exams/${exam.id}/results'),
          icon: const Icon(Icons.bar_chart),
          label: Text(context.tr('app.results')),
        ),
      FactsCard({
        context.tr('adminExamsExamId.courseOffering'): exam.offering ?? context.tr('adminExamsExamId.none'),
        context.tr('adminExamsExamId.examType'): exam.type ?? notSet,
        if (exam.originalId != null) ...{
          context.tr('adminExamsExamId.supplements'):
              exam.originalTitle ?? context.tr('adminExamsExamId.none'),
          context.tr('adminExamsExamId.passMark'): exam.passMark == null
              ? notSet
              : showNumber(exam.passMark!),
          context.tr('adminExamsExamId.reaches'): context.tr('adminExamsExamId.studentCount', {
            'n': '${exam.reaches ?? 0}',
          }),
        } else
          context.tr('adminExamsExamId.weightage'): exam.weightage == null
              ? notSet
              : '${showNumber(exam.weightage!)}%',
        if (exam.skill case final skill?) ...{
          context.tr('examForm.skillName'): skill,
          context.tr('adminExamsExamId.passMark'): '${exam.passPercent}%',
        },
        context.tr('adminExamsExamId.questions'): '${exam.questions}',
        context.tr('adminExamsExamId.duration'): context.tr('common.minutes', {'n': '${exam.minutes}'}),
        context.tr('adminExamsExamId.attempts'): '${exam.attempts}',
        context.tr('examForm.lateEntryMin'): exam.lateEntry == 0
            ? context.tr('app.lateEntryAny')
            : '${exam.lateEntry}',
        context.tr('examForm.negativeMarking'): yes(exam.negativeMarking),
        context.tr('adminExamsExamId.randomizePerStudent'): yes(exam.randomize),
        context.tr('adminExamsExamId.release'): context.tr(
          exam.releasedAfterClose ? 'adminExamsExamId.autoAfterClose' : 'adminExamsExamId.manual',
        ),
        context.tr('adminExamsExamId.starts'): time(exam.startAt),
        context.tr('adminExamsExamId.ends'): time(exam.endAt),
      }),
      if (exam.rules.isNotEmpty) ...[
        PageHeading(context.tr('app.questionRules')),
        InfoCard(
          title: context.tr('examForm.blueprintQuestion', {'totalQuestions': '${exam.questions}'}),
          lines: [
            for (final rule in exam.rules)
              Text(
                joinParts(context, [
                  '${rule.count} × ${typeText(context, rule.type) ?? context.tr('examForm.anyType')}',
                  ?difficultyText(context, rule.difficulty),
                  ?bloomText(context, rule.bloom),
                  ?rule.outcome,
                  if (rule.topic case final topic?)
                    topic
                  else if (rule.topicId != null)
                    context.tr('questionForm.topic'),
                ]),
              ),
          ],
        ),
      ],
      PageHeading(context.tr('adminExamsExamId.questionPreview')),
      ...switch (preview) {
        AsyncData(:final value) when value.questions.isEmpty => [
          Text(context.tr('adminExamsExamId.noQuestionsPinnedYetQuestions'), style: mutedText(context)),
        ],
        AsyncData(:final value) => [
          if (value.coverage.marks > 0)
            CoverageCard(value.coverage)
          else
            Notice(context.tr('examChoice.previewBefore'), isError: false),
          for (final (i, question) in value.questions.indexed) _Question(question, number: i + 1),
        ],
        AsyncError(isLoading: false) => [
          Notice(context.tr('adminExamsExamId.couldNotLoadPreview')),
          OutlinedButton(
            onPressed: () => ref.invalidate(examPreviewProvider(_key)),
            child: Text(context.tr('app.retry')),
          ),
        ],
        _ => [const PageLoading()],
      },
    ];
  }
}

/// Names and values below each other, so that long ones wrap.
class FactsCard extends StatelessWidget {
  const FactsCard(this.facts, {super.key}) : _plain = false;

  /// Without a card, for use inside one.
  const FactsCard.plain(this.facts, {super.key}) : _plain = true;
  final Map<String, String> facts;
  final bool _plain;

  @override
  Widget build(BuildContext context) {
    final rows = Column(
      spacing: 10,
      children: [
        for (final MapEntry(:key, :value) in facts.entries)
          MergeSemantics(
            child: Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 12,
              children: [
                Expanded(flex: 4, child: Text(key, style: mutedText(context))),
                Expanded(
                  flex: 5,
                  child: Text(value, style: const TextStyle(fontWeight: FontWeight.w600)),
                ),
              ],
            ),
          ),
      ],
    );
    return _plain
        ? rows
        : Card(
            child: Padding(padding: const EdgeInsets.all(16), child: rows),
          );
  }
}

/// Marks per course outcome and Bloom's level; levels without questions are
/// left out, outcomes without questions are what one looks for.
class CoverageCard extends StatelessWidget {
  const CoverageCard(this.coverage, {super.key});
  final Coverage coverage;

  @override
  Widget build(BuildContext context) {
    Widget rows(String title, Iterable<CoverageRow> rows) => Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 10,
      children: [
        Text(title, style: Theme.of(context).textTheme.titleSmall),
        for (final row in rows)
          MergeSemantics(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 4,
              children: [
                Text(
                  joinParts(context, [
                    row.code ?? bloomText(context, row.level) ?? context.tr('examCoverage.notTagged'),
                    '${context.tr('examCoverage.questions')}: ${row.questions}',
                    '${context.tr('examCoverage.marks')}: ${showNumber(row.marks)}',
                    '${showNumber(row.percent)}%',
                  ]),
                ),
                ExcludeSemantics(
                  child: LinearProgressIndicator(
                    value: (row.percent / 100).clamp(0, 1).toDouble(),
                    minHeight: 6,
                    borderRadius: BorderRadius.circular(3),
                  ),
                ),
              ],
            ),
          ),
      ],
    );
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 16,
          children: [
            Text(
              context.tr('examCoverage.coverageMarks', {'total_marks': showNumber(coverage.marks)}),
              style: Theme.of(context).textTheme.titleMedium,
            ),
            if (coverage.outcomes.isNotEmpty)
              rows(context.tr('examCoverage.byCourseOutcome'), coverage.outcomes),
            rows(context.tr('examCoverage.byBloomsLevel'), coverage.bloom.where((r) => r.questions > 0)),
          ],
        ),
      ),
    );
  }
}

class _Question extends StatelessWidget {
  const _Question(this.question, {required this.number});
  final PreviewQuestion question;
  final int number;

  @override
  Widget build(BuildContext context) => Card(
    child: Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 8,
        children: [
          Text(
            joinParts(context, [
              '$number',
              ?typeText(context, question.type),
              ?difficultyText(context, question.difficulty),
              '${context.tr('questionForm.marks')}: ${showNumber(question.marks)}',
              ?question.outcome,
              ?bloomText(context, question.bloom),
            ]),
            style: mutedText(context),
          ),
          MathText(question.text, style: Theme.of(context).textTheme.bodyLarge),
          for (final (i, option) in question.options.indexed)
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              spacing: 8,
              children: [
                Text('${String.fromCharCode(65 + i)}.', style: mutedText(context)),
                Expanded(child: MathText(option)),
              ],
            ),
        ],
      ),
    ),
  );
}
