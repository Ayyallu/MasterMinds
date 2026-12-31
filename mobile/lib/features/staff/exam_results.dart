import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exam_detail.dart' show FactsCard;
import 'exam_form.dart' show skillTest;
import 'exams.dart';
import 'exports.dart';
import 'labels.dart';
import 'mark_sheet.dart';
import 'results.dart';
import 'staff.dart';

/// Reads, corrects and publishes the results of an exam (US-89).
class ExamResults extends ConsumerStatefulWidget {
  const ExamResults({super.key, required this.session, required this.examId});
  final SignedInStaff session;
  final int examId;

  @override
  ConsumerState<ExamResults> createState() => _ExamResultsState();
}

class _ExamResultsState extends ConsumerState<ExamResults> {
  String? _busy;
  String _search = '';

  Staff get _staff => (userId: widget.session.me.id, collegeId: widget.session.college.id);
  ExamKey get _key => (staff: _staff, id: widget.examId);

  Future<void> _refresh() async {
    try {
      ref.invalidate(reportProvider(_key));
      await ref.read(reportProvider(_key).future);
    } on ApiException {
      /* shown by build */
    }
  }

  void _ended(ApiException? error, String done) {
    if (!mounted) return;
    setState(() => _busy = null);
    showMessage(context, error?.message ?? done, isError: error != null);
    ref
      ..invalidate(reportProvider(_key))
      ..invalidate(examDetailProvider(_key))
      ..invalidate(staffExamsProvider(_staff))
      ..invalidate(dashboardProvider(_staff));
  }

  Future<Object?> _do(String action) async {
    setState(() => _busy = action);
    return ref.read(sessionApiProvider).post('${examPath(_key)}/$action');
  }

  Future<void> _score() async {
    try {
      final reply = await _do('score');
      final kept = reply is Map ? reply['kept_corrections'] : null;
      final done = tr('adminResults.attemptsScored');
      _ended(
        null,
        kept is int && kept > 0
            ? tr('adminResults.manuallyCorrectedScoreKept', {'label': done, 'kept': '$kept'})
            : done,
      );
    } on ApiException catch (e) {
      _ended(e, '');
    }
  }

  Future<void> _publish(String title) async {
    if (!await askFirst(
      context,
      title: tr('adminResults.publishResults3'),
      body: tr('adminResults.studentsInWillSeeTheir', {'v': title}),
      confirm: tr('adminResults.publishResults'),
    )) {
      return;
    }
    try {
      await _do('publish-results');
      _ended(null, tr('adminResults.resultsPublished2'));
    } on ApiException catch (e) {
      _ended(e, '');
    }
  }

  Future<void> _correct(ReportRow row) async {
    int? marks;
    final sent = await showDialog<Sent>(
      context: context,
      builder: (_) => _CorrectDialog(
        row: row,
        send: (value, reason) {
          marks = value;
          return ref
              .read(sessionApiProvider)
              .post(
                '/institutions/${_staff.collegeId}/attempts/${row.attemptId}/correct',
                body: {'awarded_marks': value, 'reason': reason},
              );
        },
      ),
    );
    if (sent != null) {
      _ended(
        sent.error,
        tr('scoreCorrection.scoreCorrectedTo', {'value': '$marks', 'total': '${row.total}'}),
      );
    }
  }

  Future<void> _open(Widget dialog) => showDialog<void>(context: context, builder: (_) => dialog);

  Map<String, Future<void> Function()> _more(ExamReport report, ReportRow row) {
    final key = (staff: _staff, attemptId: row.attemptId);
    return {
      if (widget.session.isAdmin && row.marks != null) 'reportView.correctScore': () => _correct(row),
      if (row.marks != null) 'reportView.history': () => _open(_HistoryDialog(row.name, key)),
      if (report.showsIntegrity) 'reportView.integrity': () => _open(_IntegrityDialog(row.name, key)),
    };
  }

  bool _found(String name, String? number) =>
      '$name ${number ?? ''}'.toLowerCase().contains(_search.trim().toLowerCase());

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(reportProvider(_key));
    final report = state.value;
    return Scaffold(
      appBar: AppBar(
        title: Text(context.tr('app.results')),
        actions: [
          MoreMenu({
            if (report != null)
              'adminResults.exportCsv': () => shareFile(
                context,
                ref,
                path: '${examPath(_key)}/report.csv',
                name: fileName(report.title, '-report.csv'),
              ),
            'app.openWebsite': () => openWebsite(context, ref, '/admin/results?exam=${widget.examId}'),
          }),
        ],
      ),
      bottomNavigationBar:
          report == null ||
              !widget.session.isAdmin ||
              !const {'closed', 'results_pending'}.contains(report.status)
          ? null
          : ActionBar([
              OutlinedButton(
                onPressed: _busy == null ? _score : null,
                child: Text(context.tr('adminResults.scoreAttempts')),
              ),
              SubmitButton(
                label: context.tr('adminResults.publishResults'),
                busy: _busy == 'publish-results',
                onPressed: () => _publish(report.title),
              ),
            ]),
      body: SafeArea(
        child: PageList(
          onRefresh: _refresh,
          children: [
            if (state.error case final error? when !state.isLoading) ...[
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              FilledButton(onPressed: _refresh, child: Text(context.tr('app.retry'))),
            ],
            if (report != null) ..._content(context, report) else if (state.isLoading) const PageLoading(),
          ],
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, ExamReport report) {
    final rows = report.rows.where((r) => _found(r.name, r.rollNumber)).toList();
    final absent = report.absentees.where((a) => _found(a.name, a.rollNumber)).toList();
    return [
      PageHeading(report.title, large: true),
      Align(
        alignment: AlignmentDirectional.centerStart,
        child: StatusPill(
          report.published ? context.tr('adminResults.resultsPublished') : statusText(context, report.status),
          live: report.status == 'live',
        ),
      ),
      ReportFacts(report),
      if (!report.published && report.needsMarking > 0)
        Notice(context.tr('descriptive.publishWaits', {'n': '${report.needsMarking}'})),
      ButtonRow([
        // US-11: marking stays on the website, where the answer has room.
        if (report.hasWritten)
          OutlinedButton(
            onPressed: () => openWebsite(context, ref, '/admin/results/marking?exam=${widget.examId}'),
            child: Text(context.tr('descriptive.markAnswers')),
          ),
        OutlinedButton(
          onPressed: () => context.push('/staff/exams/${widget.examId}/analysis'),
          child: Text(context.tr('app.questionAnalysis')),
        ),
        if (report.published && report.sheet?.examType == skillTest)
          OutlinedButton(
            onPressed: () => context.push('/staff/exams/${widget.examId}/certificates'),
            child: Text(context.tr('certificates.title')),
          ),
        if (report.sheet case final sheet?)
          OutlinedButton(
            onPressed: () => openFileScreen(context, () async {
              final files = ref.read(phoneFilesProvider);
              final pdf = await markSheetPdf(context, report, sheet);
              await files.printPdf(fileName(report.title, '-mark-sheet'), pdf);
            }),
            child: Text(context.tr('marksheet.open')),
          ),
      ]),
      if (report.rows.length + report.absentees.length > 8)
        TextField(
          decoration: InputDecoration(
            labelText: context.tr('app.findStudent'),
            prefixIcon: const Icon(Icons.search),
          ),
          onChanged: (text) => setState(() => _search = text),
        ),
      PageHeading(context.tr('reportView.perStudentResults')),
      if (report.rows.isEmpty) Text(context.tr('reportView.noParticipantsYet'), style: mutedText(context)),
      for (final row in rows)
        ReportCard(
          key: ValueKey(row.attemptId),
          report,
          row,
          menu: switch (_more(report, row)) {
            final more when more.isNotEmpty => MoreMenu(more, enabled: _busy == null),
            _ => null,
          },
        ),
      if (absent.isNotEmpty) ...[
        PageHeading(context.tr(report.held ? 'reportView.absentStudents' : 'reportView.notStartedStudents')),
        for (final a in absent)
          InfoCard(
            title: a.name,
            lines: [if (a.rollNumber case final number?) IconLine(Icons.badge_outlined, number)],
          ),
      ],
    ];
  }
}

/// The numbers at the top of a report.
class ReportFacts extends StatelessWidget {
  const ReportFacts(this.report, {super.key});
  final ExamReport report;

  @override
  Widget build(BuildContext context) {
    final missing = context.tr(report.held ? 'reportView.absent' : 'reportView.notStarted');
    return FactsCard({
      context.tr('reportView.participants'): '${report.rows.length}',
      context.tr('reportView.completed'): '${report.completed}',
      missing:
          '${report.absentees.length} ${context.tr('reportView.ofExpected', {'n': '${report.expected}'})}',
      context.tr('reportView.averageScore'): report.average == null ? '-' : '${report.average}%',
      if (report.hasWritten) context.tr('descriptive.needsMarking'): '${report.needsMarking}',
    });
  }
}

/// One attempt in a report.
class ReportCard extends StatelessWidget {
  const ReportCard(this.report, this.row, {super.key, this.menu});
  final ExamReport report;
  final ReportRow row;
  final Widget? menu;

  @override
  Widget build(BuildContext context) {
    final total = row.total ?? 0;
    return InfoCard(
      title: row.name,
      menu: menu,
      lines: [
        if (row.rollNumber case final number?) IconLine(Icons.badge_outlined, number),
        Text(
          joinParts(context, [
            attemptStatusText(context, row.status),
            if (row.attemptNo > 1) '${context.tr('reportView.attempt')} ${row.attemptNo}',
            if (row.corrected) context.tr('reportView.corrected'),
            if (row.needsMarking > 0)
              context.tr('descriptive.needsMarkingCount', {'n': '${row.needsMarking}'}),
          ]),
          style: mutedText(context),
        ),
        if (report.showsIntegrity && row.leftApp > 0)
          IconLine(Icons.logout, context.tr('app.leftExam', {'n': '${row.leftApp}'})),
      ],
      strong: row.marks == null
          ? null
          : '${row.marks} / $total${total > 0 ? ' (${(row.marks! / total * 100).round()}%)' : ''}',
    );
  }
}

class _CorrectDialog extends StatefulWidget {
  const _CorrectDialog({required this.row, required this.send});
  final ReportRow row;
  final Future<Object?> Function(int marks, String reason) send;

  @override
  State<_CorrectDialog> createState() => _CorrectDialogState();
}

class _CorrectDialogState extends State<_CorrectDialog> {
  late final _marks = TextEditingController(text: '${widget.row.marks ?? ''}');
  final _reason = TextEditingController();

  int get _total => widget.row.total ?? 0;

  @override
  void dispose() {
    _marks.dispose();
    _reason.dispose();
    super.dispose();
  }

  String? _check() {
    final marks = int.tryParse(_marks.text);
    if (marks == null || marks > _total) {
      return tr('scoreCorrection.enterAWholeNumberFrom', {'total': '$_total'});
    }
    return _reason.text.trim().isEmpty ? tr('scoreCorrection.aReasonIsRequired') : null;
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('scoreCorrection.correctScore', {'v': widget.row.name}),
    confirm: context.tr('scoreCorrection.saveCorrection'),
    check: _check,
    send: () => widget.send(int.parse(_marks.text), _reason.text.trim()),
    children: [
      Text(
        '${context.tr('scoreCorrection.currentScore')} ${widget.row.marks} / $_total'
        '${context.tr('scoreCorrection.theChangeIsRecordedIn')}',
      ),
      TextField(
        controller: _marks,
        keyboardType: TextInputType.number,
        inputFormatters: [FilteringTextInputFormatter.allow(RegExp('[0-9]'))],
        maxLength: 6,
        decoration: InputDecoration(
          labelText: context.tr('scoreCorrection.newScore0', {'total': '$_total'}),
          counterText: '',
        ),
      ),
      TextField(
        controller: _reason,
        minLines: 2,
        maxLines: 6,
        maxLength: 500,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('scoreCorrection.reason'),
          helperText: context.tr('scoreCorrection.requiredForExampleQ3Answer'),
          helperMaxLines: 3,
        ),
      ),
    ],
  );
}

class _HistoryDialog extends ConsumerWidget {
  const _HistoryDialog(this.name, this.attempt);
  final String name;
  final AttemptKey attempt;

  @override
  Widget build(BuildContext context, WidgetRef ref) => LoadedDialog(
    title: context.tr('scoreCorrection.scoreHistory', {'v': name}),
    state: ref.watch(scoreHistoryProvider(attempt)),
    onRetry: () => ref.invalidate(scoreHistoryProvider(attempt)),
    content: (history) => [
      for (final change in history.changes)
        TimelineEntry(
          title:
              '${change.before == null || !change.byHand ? '' : '${change.before} → '}${change.marks} / ${change.total}',
          lines: [
            joinParts(context, [
              context.tr(change.byHand ? 'scoreCorrection.correction' : 'scoreCorrection.automatic'),
              change.by ?? context.tr('scoreCorrection.system'),
            ]),
            ?change.reason,
            showTimeInZone(context, change.at, history.zone),
          ],
        ),
    ],
  );
}

class _IntegrityDialog extends ConsumerWidget {
  const _IntegrityDialog(this.name, this.attempt);
  final String name;
  final AttemptKey attempt;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // With seconds, since times are compared here.
    String clock(DateTime time) => DateFormat.Hms('en').format(time.toLocal());
    String length(int seconds) => seconds < 60
        ? context.tr('integrity.sec', {'s': '$seconds'})
        : context.tr('integrity.minSec', {'m': '${seconds ~/ 60}', 's': '${seconds % 60}'});
    return LoadedDialog(
      title: context.tr('integrity.title', {'name': name}),
      state: ref.watch(integrityProvider(attempt)),
      onRetry: () => ref.invalidate(integrityProvider(attempt)),
      content: (timeline) => [
        Text(context.tr('integrity.explain'), style: mutedText(context)),
        Text(
          context.tr('integrity.summary', {
            'n': '${timeline.leftCount}',
            'total': length(timeline.leftSeconds),
            'devices': '${timeline.devices}',
          }),
        ),
        TimelineEntry(
          title: context.tr('integrity.started'),
          lines: [showTime(context, timeline.started), clock(timeline.started)],
        ),
        for (final event in timeline.events)
          TimelineEntry(
            title: event.left
                ? '${context.tr('integrity.leftTab')}: ${length(event.seconds)}'
                : context.tr('integrity.device'),
            lines: [if (!event.left && event.device.isNotEmpty) event.device, clock(event.at)],
          ),
        if (timeline.submitted case final submitted?)
          TimelineEntry(title: context.tr('integrity.submitted'), lines: [clock(submitted)]),
      ],
    );
  }
}
