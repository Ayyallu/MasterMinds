import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/app_update.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../auth/sign_out_button.dart';
import '../exam/exam_screen.dart' show lateNote;
import '../chat/chat.dart';
import '../exam/start_exam.dart';
import 'college_title.dart';
import 'exam.dart';
import 'exams.dart';
import 'reminder_choice.dart';
import 'reminders.dart';

/// In the phone's time zone, with its name.
String showTime(BuildContext context, DateTime time) =>
    showTimeIn(Localizations.localeOf(context).languageCode, time);

String showTimeIn(String language, DateTime time) {
  final local = time.toLocal();
  final date = DateFormat.yMMMEd(language).format(local);
  // Clock and zone read left to right in every language.
  final clock = DateFormat.jm(language == 'ur' ? 'en' : language).format(local);
  return _join(language == 'ur', [date, '$clock ${local.timeZoneName}'], ' ');
}

/// Joins texts that may be in different scripts. In a right-to-left language
/// each keeps its own direction, else numbers and names change places.
String _parts(BuildContext context, List<String> parts, [String separator = ' · ']) =>
    _join(Directionality.of(context) == TextDirection.rtl, parts, separator);

String _join(bool rightToLeft, List<String> parts, String separator) =>
    rightToLeft ? parts.map((p) => '\u2068$p\u2069').join(separator) : parts.join(separator);

/// Exams by course and released results (US-73).
class StudentHome extends ConsumerStatefulWidget {
  const StudentHome({super.key, required this.session});
  final SignedInStudent session;

  @override
  ConsumerState<StudentHome> createState() => _StudentHomeState();
}

class _StudentHomeState extends ConsumerState<StudentHome> {
  late final AppLifecycleListener _lifecycle;

  Student get _student => (userId: widget.session.me.id, collegeId: widget.session.college.id);

  @override
  void initState() {
    super.initState();
    // An exam may have opened, or a result come out, in the meantime.
    _lifecycle = AppLifecycleListener(
      onResume: () {
        unawaited(ref.read(remindersProvider.notifier).check());
        ref.invalidate(examsProvider(_student));
        ref.invalidate(chatInfoProvider(_student));
        if (ref.read(appUpdateProvider).hasError) ref.invalidate(appUpdateProvider);
      },
    );
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    try {
      ref.invalidate(examsProvider(_student));
      await ref.read(examsProvider(_student).future);
    } on ApiException {
      /* shown by build */
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(examsProvider(_student));
    final list = state.value;
    final error = state.error;
    return Scaffold(
      appBar: AppBar(
        title: CollegeTitle(session: widget.session),
        actions: [
          IconButton(
            tooltip: context.tr('student.profile'),
            icon: const Icon(Icons.person_outline),
            onPressed: () => context.go('/student/profile'),
          ),
          const SignOutButton(),
        ],
      ),
      body: SafeArea(
        child: RefreshIndicator(
          onRefresh: _refresh,
          child: ListView(
            // Can be pulled down even when it is short.
            physics: const AlwaysScrollableScrollPhysics(),
            padding: const EdgeInsets.all(16),
            children: [
              for (final child in [
                _Heading(
                  context.tr('student.welcome', {'name': widget.session.me.fullName.split(' ').first}),
                  large: true,
                ),
                const UpdateNotice(),
                if (error != null && !state.isLoading) ...[
                  Notice(error is ApiException ? error.message : context.tr('student.loadFailed')),
                  FilledButton(onPressed: _refresh, child: Text(context.tr('app.retry'))),
                ],
                if (list != null)
                  ..._content(context, list)
                else if (error == null || state.isLoading)
                  Padding(
                    padding: const EdgeInsets.all(48),
                    child: Center(
                      child: CircularProgressIndicator(semanticsLabel: context.tr('common.loading')),
                    ),
                  ),
              ])
                Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 640),
                    child: Padding(
                      padding: const EdgeInsets.only(bottom: 12),
                      child: SizedBox(width: double.infinity, child: child),
                    ),
                  ),
                ),
            ],
          ),
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, ExamList list) {
    final running = list.exams.where((e) => e.inProgress != null).toList();
    final upcoming = list.exams.where((e) => e.inProgress == null && e.isUpcoming).toList();
    final byCourse = <String, List<StudentExam>>{};
    for (final exam in upcoming) {
      byCourse.putIfAbsent(exam.course, () => []).add(exam);
    }
    final courses = byCourse.keys.toList()..sort();
    final results = [
      for (final exam in list.exams)
        if (exam.published)
          for (final attempt in exam.finished) (exam, attempt),
    ];
    // An old version may finish an exam, and do nothing else.
    final tooOld = ref.watch(appUpdateProvider).value != null;
    final waiting = list.exams.where((e) => e.isWaiting && !e.isUpcoming && e.inProgress == null);
    final other = context.tr('student.otherExams');

    return [
      if (list.offline)
        Notice(context.tr('app.offline', {'when': showTime(context, list.loadedAt)}), isError: false),
      if (ref.read(userStoreProvider).lateAnswers case final n when n > 0) Notice(lateNote(n)),
      if (running.isNotEmpty) ...[
        _Heading(context.tr('app.continue')),
        for (final exam in running)
          _ExamCard(exam, student: _student, offline: list.offline, showCourse: true),
      ],
      if (!tooOld) ...[
        if (widget.session.me.chatColleges.contains(_student.collegeId) &&
            (ref.watch(chatInfoProvider(_student)).value?.enabled ?? false))
          const _ChatCard(),
        _Heading(context.tr('student.upcomingTitle')),
        if (upcoming.isEmpty && running.isEmpty)
          _Empty(context.tr('student.noUpcoming'), context.tr('student.noUpcomingBody'))
        else
          IconLine(Icons.info_outline, context.tr('app.recorded')),
        if (upcoming.any((e) => e.status == 'scheduled') && !ref.watch(remindersProvider).isChosen)
          const RemindMeButton(),
        for (final course in courses) ...[
          Text(course.isEmpty ? other : course, style: Theme.of(context).textTheme.titleSmall),
          for (final exam in byCourse[course]!) _ExamCard(exam, student: _student, offline: list.offline),
        ],
        _Heading(context.tr('student.resultsTitle')),
        if (results.isEmpty && waiting.isEmpty) Text(context.tr('student.noResults'), style: _muted(context)),
        for (final (exam, attempt) in results)
          _Row(
            title: exam.title,
            lines: [
              Text(
                _parts(context, [
                  exam.course.isEmpty ? other : exam.course,
                  if (exam.attemptLimit > 1) context.tr('student.attemptN', {'n': '${attempt.number}'}),
                ]),
                style: _muted(context),
              ),
            ],
            strong: attempt.marks != null && attempt.total != null
                ? context.tr('app.marks', {
                    'marks': showMarks(attempt.marks!),
                    'total': showMarks(attempt.total!),
                  })
                : null,
            action: OutlinedButton(
              onPressed: () => context.go('/student/results/${attempt.id}'),
              child: Text(
                context.tr('app.viewResult'),
                semanticsLabel: context.tr('student.viewResultOf', {'title': exam.title}),
              ),
            ),
          ),
        for (final exam in waiting)
          _Row(
            title: exam.title,
            lines: [
              Text(exam.course.isEmpty ? other : exam.course, style: _muted(context)),
              IconLine(Icons.hourglass_empty, context.tr('app.notReleased')),
            ],
          ),
      ],
    ];
  }
}

TextStyle _muted(BuildContext context) => TextStyle(color: Theme.of(context).colorScheme.onSurfaceVariant);

class _ChatCard extends StatelessWidget {
  const _ChatCard();

  @override
  Widget build(BuildContext context) => _Row(
    title: context.tr('chat.title'),
    lines: [Text(context.tr('chat.card'), style: _muted(context))],
    action: OutlinedButton.icon(
      icon: const Icon(Icons.auto_awesome_outlined),
      label: Text(context.tr('chat.openLink')),
      onPressed: () => context.go('/student/chat'),
    ),
  );
}

class _Heading extends StatelessWidget {
  const _Heading(this.text, {this.large = false});
  final String text;
  final bool large;

  @override
  Widget build(BuildContext context) => Semantics(
    header: true,
    child: Padding(
      padding: EdgeInsets.only(top: large ? 4 : 12),
      child: Text(
        text,
        style: large ? Theme.of(context).textTheme.headlineSmall : Theme.of(context).textTheme.titleLarge,
      ),
    ),
  );
}

class _Empty extends StatelessWidget {
  const _Empty(this.title, this.body);
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) => _Row(
    title: title,
    icon: Icons.event_available_outlined,
    lines: [Text(body, style: _muted(context))],
  );
}

/// A card with its text above its action, so that nothing is cut off when the
/// text is large.
class _Row extends StatelessWidget {
  const _Row({required this.title, required this.lines, this.pill, this.icon, this.strong, this.action});
  final String title;
  final List<Widget> lines;
  final Widget? pill;
  final IconData? icon;
  final String? strong;
  final Widget? action;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            if (icon case final icon?)
              Align(
                alignment: AlignmentDirectional.centerStart,
                child: Icon(icon, color: theme.colorScheme.onSurfaceVariant),
              ),
            if (pill case final pill?) Align(alignment: AlignmentDirectional.centerStart, child: pill),
            Text(title, style: theme.textTheme.titleMedium),
            ...lines,
            if (strong case final strong?)
              Text(strong, style: theme.textTheme.titleLarge?.copyWith(color: theme.colorScheme.primary)),
            if (action case final action?) Padding(padding: const EdgeInsets.only(top: 8), child: action),
          ],
        ),
      ),
    );
  }
}

class _ExamCard extends ConsumerWidget {
  const _ExamCard(this.exam, {required this.student, required this.offline, this.showCourse = false});
  final StudentExam exam;
  final Student student;
  final bool offline;
  final bool showCourse;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final running = exam.inProgress;
    final left = exam.attempts.length < exam.attemptLimit;
    return _Row(
      title: exam.title,
      pill: switch (exam.status) {
        'live' => StatusPill(context.tr('app.live'), live: true),
        'scheduled' => StatusPill(context.tr('app.scheduled')),
        _ => null,
      },
      lines: [
        if (showCourse && exam.course.isNotEmpty) Text(exam.course, style: _muted(context)),
        IconLine(
          Icons.timer_outlined,
          _parts(context, [
            ?exam.type,
            context.tr('common.minutes', {'n': '${exam.durationMinutes}'}),
          ]),
        ),
        if (exam.startAt case final start?)
          IconLine(
            Icons.calendar_today_outlined,
            context.tr('student.opens', {'when': showTime(context, start)}),
          ),
        if (exam.endAt case final end?)
          IconLine(Icons.event_busy_outlined, context.tr('app.closes', {'when': showTime(context, end)})),
        if (exam.isWaiting) IconLine(Icons.hourglass_empty, context.tr('app.notReleased')),
        if (running == null && !left)
          IconLine(Icons.info_outline, context.tr('app.noAttempts'))
        else if (running == null && !exam.canStart)
          IconLine(Icons.info_outline, context.tr('student.notOpen')),
      ],
      action: running != null
          ? FilledButton(
              // Offline only with the questions kept on this phone.
              onPressed: offline && !ref.read(userStoreProvider).hasAttempt(student.userId, running.id)
                  ? null
                  : () => context.go('/student/attempts/${running.id}'),
              child: Text(context.tr('student.resume')),
            )
          : exam.canStart
          ? StartButton(exam: exam, student: student, enabled: !offline)
          : null,
    );
  }
}
