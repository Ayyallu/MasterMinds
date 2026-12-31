import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../staff/exports.dart';
import 'exam.dart';
import 'exams.dart';
import 'study_notes.dart';

/// The exams of a month, day by day, in the phone's time zone (US-128).
class ExamCalendar extends ConsumerStatefulWidget {
  const ExamCalendar({super.key, required this.student});
  final Student student;

  @override
  ConsumerState<ExamCalendar> createState() => _ExamCalendarState();
}

class _ExamCalendarState extends ConsumerState<ExamCalendar> {
  late DateTime _month = _monthOf(DateTime.now());

  static DateTime _monthOf(DateTime day) => DateTime(day.year, day.month);
  static DateTime _startOf(StudentExam e) => e.startAt!.toLocal();

  Future<void> _details(StudentExam exam) => showDialog<void>(
    context: context,
    builder: (_) => _Details(exam: exam, userId: widget.student.userId),
  );

  @override
  Widget build(BuildContext context) {
    final provider = examsProvider(widget.student);
    final state = ref.watch(provider);
    Future<void> again() async {
      try {
        final _ = await ref.refresh(provider.future);
      } on ApiException {
        /* shown below */
      }
    }

    final list = state.value;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('calendar.title'))),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: [
            Text(
              context.tr('calendar.subtitle', {'zone': DateTime.now().timeZoneName}),
              style: mutedText(context),
            ),
            if (state case AsyncError(:final error, isLoading: false)) ...[
              Notice(error is ApiException ? error.message : context.tr('student.loadFailed')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ] else if (list == null)
              const PageLoading()
            else ...[
              if (list.offline)
                Notice(context.tr('app.offline', {'when': showTime(context, list.loadedAt)}), isError: false),
              ..._content(context, list.exams),
            ],
          ],
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, List<StudentExam> all) {
    final language = Localizations.localeOf(context).languageCode;
    final notes = ref.watch(studyNotesProvider(widget.student.userId));
    String name(DateTime month) => DateFormat.yMMMM(language).format(month);
    final exams = all.where((e) => e.startAt != null).toList()
      ..sort((a, b) => a.startAt!.compareTo(b.startAt!));
    final here = exams.where((e) => _monthOf(_startOf(e)) == _month).toList();
    final next = exams.map(_startOf).where((d) => _monthOf(d).isAfter(_month)).firstOrNull;
    final thisMonth = _monthOf(DateTime.now());
    final moved = exams.where((e) => wasMoved(e, notes)).toList();
    void show(DateTime month) => setState(() => _month = _monthOf(month));

    return [
      if (moved.isNotEmpty) ...[
        Notice(context.tr('calendar.movedList', {'n': '${moved.length}'})),
        for (final e in moved) OutlinedButton(onPressed: () => _details(e), child: Text(e.title)),
      ],
      Row(
        children: [
          Expanded(child: Semantics(liveRegion: true, child: PageHeading(name(_month)))),
          IconButton(
            tooltip: context.tr('calendar.previous'),
            icon: const Icon(Icons.chevron_left),
            onPressed: () => show(DateTime(_month.year, _month.month - 1)),
          ),
          IconButton(
            tooltip: context.tr('calendar.today'),
            icon: const Icon(Icons.today_outlined),
            onPressed: _month == thisMonth ? null : () => show(thisMonth),
          ),
          IconButton(
            tooltip: context.tr('calendar.next'),
            icon: const Icon(Icons.chevron_right),
            onPressed: () => show(DateTime(_month.year, _month.month + 1)),
          ),
        ],
      ),
      if (here.isEmpty)
        InfoCard(
          title: context.tr('calendar.none', {'month': name(_month)}),
          icon: Icons.event_available_outlined,
          lines: [if (next == null) Text(context.tr('calendar.noneLater'), style: mutedText(context))],
          action: next == null
              ? null
              : FilledButton(
                  onPressed: () => show(next),
                  child: Text(context.tr('calendar.goTo', {'month': name(next)})),
                ),
        ),
      for (final (i, e) in here.indexed) ...[
        if (i == 0 || _startOf(here[i - 1]).day != _startOf(e).day)
          Text(
            DateFormat.MMMMEEEEd(language).format(_startOf(e)),
            style: Theme.of(context).textTheme.titleSmall,
          ),
        InfoCard(
          key: ValueKey(e.id),
          title: e.title,
          icon: e.practice ? Icons.edit_outlined : Icons.event_outlined,
          pill: e.practice ? StatusPill(context.tr('calendar.practice')) : null,
          strong: showClock(language, _startOf(e)),
          lines: [
            Text(
              joinParts(context, [
                if (e.course.isNotEmpty) e.course,
                context.tr('common.minutes', {'n': '${e.durationMinutes}'}),
              ]),
              style: mutedText(context),
            ),
          ],
          onTap: () => _details(e),
        ),
      ],
    ];
  }
}

class _Details extends ConsumerStatefulWidget {
  const _Details({required this.exam, required this.userId});
  final StudentExam exam;
  final int userId;

  @override
  ConsumerState<_Details> createState() => _DetailsState();
}

class _DetailsState extends ConsumerState<_Details> {
  bool _busy = false;
  String? _error;

  /// Gives the entry to the phone's share menu, which offers its calendars.
  Future<void> _add() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final e = widget.exam;
    final error = await shareLoaded(
      context,
      ref,
      path: '/student/exams/${e.id}/calendar.ics',
      name: 'exam-${e.id}.ics',
      mimeType: 'text/calendar',
    );
    if (error == null) await ref.read(studyNotesProvider(widget.userId).notifier).addedToCalendar(e);
    if (!mounted) return;
    setState(() {
      _busy = false;
      _error = error;
    });
  }

  @override
  Widget build(BuildContext context) {
    final e = widget.exam;
    final language = Localizations.localeOf(context).languageCode;
    final moved = wasMoved(e, ref.watch(studyNotesProvider(widget.userId)));
    // The college's zone matters only when its clock shows another time.
    final place = knownZones[e.timeZone];
    final there = place == null ? null : tz.TZDateTime.from(e.startAt!, place);
    final elsewhere = there != null && there.timeZoneOffset != e.startAt!.toLocal().timeZoneOffset;
    Widget line(String label, String value) => MergeSemantics(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(context.tr(label), style: mutedText(context)),
          Text(value),
        ],
      ),
    );
    return AlertDialog(
      scrollable: true,
      title: Text(e.title),
      content: SizedBox(
        width: 440,
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            StatusPill(context.tr(e.practice ? 'calendar.practice' : 'calendar.exam')),
            if (e.course.isNotEmpty) Text(e.course),
            line('calendar.starts', showTime(context, e.startAt!)),
            if (e.endAt case final end?) line('calendar.ends', showTime(context, end)),
            line('calendar.length', context.tr('common.minutes', {'n': '${e.durationMinutes}'})),
            if (elsewhere)
              Text(
                context.tr('calendar.zoneNote', {
                  'zone': e.timeZone!,
                  'when': '${showDay(language, there)} ${showClock(language, there)}',
                }),
                style: mutedText(context),
              ),
            if (moved) Notice(context.tr('calendar.moved')),
            if (_error case final error?) Notice(error),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: _busy ? null : () => Navigator.pop(context),
          child: Text(context.tr('integrity.close')),
        ),
        if (canAddToCalendar(e))
          SubmitButton(
            label: context.tr(moved ? 'calendar.addAgain' : 'calendar.add'),
            busy: _busy,
            onPressed: _add,
          ),
      ],
    );
  }
}
