import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/app_update.dart';
import '../../core/format.dart';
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
import 'study_notes.dart';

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
        child: PageList(
          onRefresh: _refresh,
          children: [
            PageHeading(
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
              const PageLoading(),
          ],
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, ExamList list) {
    final running = list.exams.where((e) => e.inProgress != null).toList();
    // US-106: practice tests have their own section; the rest are marked exams.
    final practice = list.exams.where((e) => e.practice && e.inProgress == null).toList();
    final marked = list.exams.where((e) => !e.practice);
    final upcoming = marked.where((e) => e.inProgress == null && e.isUpcoming).toList();
    final byCourse = <String, List<StudentExam>>{};
    for (final exam in upcoming) {
      byCourse.putIfAbsent(exam.course, () => []).add(exam);
    }
    final courses = byCourse.keys.toList()..sort();
    final results = [
      for (final exam in marked)
        if (exam.published)
          for (final attempt in exam.finished) (exam, attempt),
    ];
    // An old version may finish an exam, and do nothing else.
    final tooOld = ref.watch(appUpdateProvider).value != null;
    final waiting = marked.where((e) => e.isWaiting && !e.isUpcoming && e.inProgress == null);
    final other = context.tr('student.otherExams');
    final notes = ref.watch(studyNotesProvider(_student.userId));
    final moved = list.exams.where((e) => wasMoved(e, notes)).length;
    // US-127: until the first real exam or a finished demo.
    final offerDemo = running.isEmpty && !notes.demoDone && marked.every((e) => e.finished.isEmpty);
    // Exams come first.
    final demoFirst = upcoming.isEmpty;

    return [
      if (list.offline)
        Notice(context.tr('app.offline', {'when': showTime(context, list.loadedAt)}), isError: false),
      if (ref.read(userStoreProvider).lateAnswers case final n when n > 0) Notice(lateNote(n)),
      if (running.isNotEmpty) ...[
        PageHeading(context.tr('app.continue')),
        for (final exam in running)
          _ExamCard(exam, student: _student, offline: list.offline, showCourse: true),
      ],
      if (!tooOld) ...[
        if (moved > 0) ...[
          Notice(context.tr('calendar.movedList', {'n': '$moved'})),
          OutlinedButton(
            onPressed: () => context.go('/student/calendar'),
            child: Text(context.tr('calendar.title')),
          ),
        ],
        if (offerDemo && demoFirst) const _DemoCard(),
        if (widget.session.me.chatColleges.contains(_student.collegeId) &&
            (ref.watch(chatInfoProvider(_student)).value?.enabled ?? false))
          const _ChatCard(),
        if (widget.session.me.marksColleges.contains(_student.collegeId)) const _MarksCard(),
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            PageHeading(context.tr('student.upcomingTitle')),
            TextButton.icon(
              icon: const Icon(Icons.calendar_month_outlined),
              label: Text(context.tr('calendar.title')),
              onPressed: () => context.go('/student/calendar'),
            ),
          ],
        ),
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
        if (offerDemo && !demoFirst) const _DemoCard(),
        if (practice.isNotEmpty) ...[
          PageHeading(context.tr('student.practiceTitle')),
          Text(context.tr('student.practiceNote'), style: mutedText(context)),
          for (final exam in practice) _PracticeCard(exam, student: _student, offline: list.offline),
        ],
        PageHeading(context.tr('student.resultsTitle')),
        if (results.isEmpty && waiting.isEmpty)
          Text(context.tr('student.noResults'), style: mutedText(context)),
        for (final (exam, attempt) in results)
          InfoCard(
            title: exam.title,
            lines: [
              Text(
                joinParts(context, [
                  exam.course.isEmpty ? other : exam.course,
                  if (exam.attemptLimit > 1) context.tr('student.attemptN', {'n': '${attempt.number}'}),
                ]),
                style: mutedText(context),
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
          InfoCard(
            title: exam.title,
            lines: [
              Text(exam.course.isEmpty ? other : exam.course, style: mutedText(context)),
              IconLine(Icons.hourglass_empty, context.tr('app.notReleased')),
            ],
          ),
        // Below the exams and results: those must stay in view.
        const _StudyCard(),
      ],
    ];
  }
}

class _ChatCard extends StatelessWidget {
  const _ChatCard();

  @override
  Widget build(BuildContext context) => InfoCard(
    title: context.tr('chat.title'),
    lines: [Text(context.tr('chat.card'), style: mutedText(context))],
    action: OutlinedButton.icon(
      icon: const Icon(Icons.auto_awesome_outlined),
      label: Text(context.tr('chat.openLink')),
      onPressed: () => context.go('/student/chat'),
    ),
  );
}

/// US-127: the real exam screen with easy questions.
class _DemoCard extends StatelessWidget {
  const _DemoCard();

  @override
  Widget build(BuildContext context) => InfoCard(
    title: context.tr('demo.title'),
    lines: [Text(context.tr('demo.card'), style: mutedText(context))],
    action: OutlinedButton.icon(
      icon: const Icon(Icons.play_circle_outline),
      label: Text(context.tr('demo.title')),
      onPressed: () => context.go('/student/try'),
    ),
  );
}

/// US-123 to US-126.
class _StudyCard extends StatelessWidget {
  const _StudyCard();

  @override
  Widget build(BuildContext context) => InfoCard(
    title: context.tr('study.title'),
    lines: [Text(context.tr('study.card'), style: mutedText(context))],
    action: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        OutlinedButton.icon(
          icon: const Icon(Icons.trending_up),
          label: Text(context.tr('study.progress')),
          onPressed: () => context.go('/student/progress'),
        ),
        OutlinedButton.icon(
          icon: const Icon(Icons.edit_outlined),
          label: Text(context.tr('study.practice')),
          onPressed: () => context.go('/student/practice'),
        ),
        OutlinedButton.icon(
          icon: const Icon(Icons.menu_book_outlined),
          label: Text(context.tr('material.title')),
          onPressed: () => context.go('/student/material'),
        ),
        OutlinedButton.icon(
          icon: const Icon(Icons.workspace_premium_outlined),
          label: Text(context.tr('certificate.title')),
          onPressed: () => context.go('/student/certificates'),
        ),
      ],
    ),
  );
}

class _MarksCard extends StatelessWidget {
  const _MarksCard();

  @override
  Widget build(BuildContext context) => InfoCard(
    title: context.tr('myMarks.title'),
    lines: [Text(context.tr('myMarks.card'), style: mutedText(context))],
    action: OutlinedButton.icon(
      icon: const Icon(Icons.bar_chart_outlined),
      label: Text(context.tr('myMarks.open')),
      onPressed: () => context.go('/student/marks'),
    ),
  );
}

class _Empty extends StatelessWidget {
  const _Empty(this.title, this.body);
  final String title;
  final String body;

  @override
  Widget build(BuildContext context) => InfoCard(
    title: title,
    icon: Icons.event_available_outlined,
    lines: [Text(body, style: mutedText(context))],
  );
}

/// US-106: a practice test with its latest score, "Practice again" and the
/// latest result (which shows the correct answers).
class _PracticeCard extends StatelessWidget {
  const _PracticeCard(this.exam, {required this.student, required this.offline});
  final StudentExam exam;
  final Student student;
  final bool offline;

  @override
  Widget build(BuildContext context) {
    final done = exam.finished.toList();
    final last = done.lastOrNull;
    return InfoCard(
      title: exam.title,
      lines: [
        Text(
          joinParts(context, [
            exam.course.isEmpty ? context.tr('student.otherExams') : exam.course,
            if (done.isNotEmpty) context.tr('student.practiceTries', {'n': '${done.length}'}),
          ]),
          style: mutedText(context),
        ),
        if (!exam.canStart && last == null)
          IconLine(
            Icons.info_outline,
            context.tr(exam.entryClosed ? 'student.entryClosed' : 'student.notOpen'),
          ),
      ],
      strong: last?.marks != null && last?.total != null
          ? context.tr('app.marks', {'marks': showMarks(last!.marks!), 'total': showMarks(last.total!)})
          : null,
      action: Wrap(
        spacing: 8,
        runSpacing: 8,
        children: [
          if (exam.canStart) StartButton(exam: exam, student: student, enabled: !offline),
          if (last != null)
            OutlinedButton(
              onPressed: () => context.go('/student/results/${last.id}'),
              child: Text(
                context.tr('app.viewResult'),
                semanticsLabel: context.tr('student.viewResultOf', {'title': exam.title}),
              ),
            ),
        ],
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
    return InfoCard(
      title: exam.title,
      pill: switch (exam.status) {
        'live' => StatusPill(context.tr('app.live'), live: true),
        'scheduled' => StatusPill(context.tr('app.scheduled')),
        _ => null,
      },
      lines: [
        if (showCourse && exam.course.isNotEmpty) Text(exam.course, style: mutedText(context)),
        IconLine(
          Icons.timer_outlined,
          joinParts(context, [
            ?exam.type,
            context.tr('common.minutes', {'n': '${exam.durationMinutes}'}),
          ]),
        ),
        if (exam.passPercent case final percent?)
          IconLine(
            Icons.workspace_premium_outlined,
            context.tr('certificate.needed', {'percent': '$percent'}),
          ),
        if (exam.aiMarking) IconLine(Icons.info_outline, context.tr('student.aiMarkingNotice')),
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
          IconLine(
            Icons.info_outline,
            context.tr(exam.entryClosed ? 'student.entryClosed' : 'student.notOpen'),
          ),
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
