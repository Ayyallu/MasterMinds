import 'package:flutter/foundation.dart' show listEquals;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exam.dart';

typedef ProgressLine = ({
  int attemptId,
  String title,
  String? type,
  DateTime? date,
  String zone,
  num marks,
  num outOf,
  num percent,
});

/// A topic or a course outcome; no level when there are too few questions.
typedef ProgressArea = ({
  String? topic,
  int? outcome,
  String name,
  num marks,
  num outOf,
  num? percent,
  String? level,
  int practice,
});

typedef CourseProgress = ({
  int id,
  String name,
  List<ProgressLine> exams,
  List<ProgressLine> tests,
  int practised,
  int right,
  List<ProgressArea> topics,
  List<ProgressArea> outcomes,
});

typedef Progress = ({List<CourseProgress> courses, int least, num weak, num strong});

/// Topics are stored in lower case.
String topicName(String topic) => topic.isEmpty ? topic : topic[0].toUpperCase() + topic.substring(1);

Iterable<Map<String, Object?>> _maps(Object? list) => (list! as List<Object?>).cast();

ProgressLine _line(Map<String, Object?> e) => (
  attemptId: e['attempt_id']! as int,
  title: e['title']! as String,
  type: e['exam_type'] as String?,
  date: DateTime.tryParse('${e['date'] ?? ''}'),
  zone: e['time_zone']! as String,
  marks: e['marks']! as num,
  outOf: e['out_of']! as num,
  percent: e['percent']! as num,
);

ProgressArea _area(Map<String, Object?> a) {
  final topic = a['name'] as String?;
  return (
    topic: topic,
    outcome: a['co_id'] as int?,
    name: topic == null ? '${a['code']} ${a['description']}' : topicName(topic),
    marks: a['marks']! as num,
    outOf: a['out_of']! as num,
    percent: a['percent'] as num?,
    level: a['level'] as String?,
    practice: a['practice']! as int,
  );
}

/// Loaded each time it is opened, because marks can be corrected; not kept on
/// the phone.
final progressProvider = FutureProvider.autoDispose.family<Progress, Student>(
  (ref, student) async => readJson(
    await ref
        .watch(sessionApiProvider)
        .get('/student/progress', query: {'institution_id': '${student.collegeId}'}),
    (j) => (
      least: j['min_questions']! as int,
      weak: j['weak_below']! as num,
      strong: j['strong_from']! as num,
      courses: [
        for (final c in _maps(j['courses']))
          (
            id: c['course_id']! as int,
            name: '${c['course_code']} ${c['course_name']}',
            exams: [..._maps(c['exams']).map(_line)],
            tests: [..._maps(c['practice_tests']).map(_line)],
            practised: (c['practice']! as Map<String, Object?>)['answered']! as int,
            right: (c['practice']! as Map<String, Object?>)['right']! as int,
            topics: [..._maps(c['topics']).map(_area)],
            outcomes: [..._maps(c['outcomes']).map(_area)],
          ),
      ],
    ),
  ),
);

/// Published results over time, and what to study next (US-123).
class MyProgress extends ConsumerStatefulWidget {
  const MyProgress({super.key, required this.student});
  final Student student;

  @override
  ConsumerState<MyProgress> createState() => _MyProgressState();
}

class _MyProgressState extends ConsumerState<MyProgress> {
  int? _chosen;

  @override
  Widget build(BuildContext context) {
    final provider = progressProvider(widget.student);
    final state = ref.watch(provider);
    Future<void> again() async {
      try {
        final _ = await ref.refresh(provider.future);
      } on ApiException {
        /* shown below */
      }
    }

    return Scaffold(
      appBar: AppBar(title: Text(context.tr('study.progress'))),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: switch (state) {
            AsyncError(:final error, isLoading: false) => [
              Notice(error is ApiException ? error.message : context.tr('progress.loadFailed')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ],
            AsyncData(:final value) when value.courses.isEmpty => [
              Notice(context.tr('progress.noCourses'), isError: false),
            ],
            AsyncData(:final value) => _content(context, value),
            _ => const [PageLoading()],
          },
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, Progress data) {
    // Without a choice, the first course that has a result.
    final course =
        data.courses.where((c) => c.id == _chosen).firstOrNull ??
        data.courses.where((c) => c.exams.isNotEmpty).firstOrNull ??
        data.courses.first;
    final detail = course.topics.isNotEmpty || course.outcomes.isNotEmpty;
    return [
      Text(context.tr('progress.subtitle'), style: mutedText(context)),
      if (data.courses.length > 1)
        ChoiceField<int>(
          label: context.tr('progress.course'),
          value: course.id,
          options: [for (final c in data.courses) (c.id, c.name)],
          onChanged: (id) => setState(() => _chosen = id),
        )
      else
        Text(course.name, style: Theme.of(context).textTheme.titleMedium),
      PageHeading(context.tr('progress.results')),
      if (course.exams.isEmpty)
        InfoCard(
          title: context.tr('progress.none'),
          icon: Icons.trending_up,
          lines: [Text(context.tr('progress.noneBody'), style: mutedText(context))],
        )
      else
        _Results(course.exams, chart: course.exams.length > 1),
      if (course.exams.isNotEmpty && !detail)
        Text(context.tr('progress.noDetail'), style: mutedText(context)),
      if (course.topics.isNotEmpty) ...[
        PageHeading(context.tr('progress.topics')),
        _Areas(course.topics, course: course.id),
      ],
      if (course.outcomes.isNotEmpty) ...[
        PageHeading(context.tr('progress.outcomes')),
        _Areas(course.outcomes, course: course.id),
      ],
      if (detail)
        Text(
          context.tr('progress.levels', {
            'weak': showNumber(data.weak),
            'strong': showNumber(data.strong),
            'n': '${data.least}',
          }),
          style: mutedText(context),
        ),
      if (course.practised > 0 || course.tests.isNotEmpty) PageHeading(context.tr('progress.practice')),
      if (course.practised > 0)
        Text(
          context.tr('progress.practiceLine', {
            'right': '${course.right}',
            'answered': '${course.practised}',
          }),
        ),
      if (course.tests.isNotEmpty) _Results(course.tests, chart: false),
    ];
  }
}

class _Results extends StatelessWidget {
  const _Results(this.lines, {required this.chart});
  final List<ProgressLine> lines;
  final bool chart;

  @override
  Widget build(BuildContext context) {
    final language = Localizations.localeOf(context).languageCode;
    String day(ProgressLine e) {
      final place = knownZones[e.zone];
      return showDay(language, place == null ? e.date!.toLocal() : tz.TZDateTime.from(e.date!, place));
    }

    return Card(
      clipBehavior: Clip.antiAlias,
      child: Column(
        children: [
          // The list below says the same in words.
          if (chart) ExcludeSemantics(child: _Chart([for (final e in lines) e.percent.toDouble()])),
          for (final (i, e) in lines.indexed) ...[
            if (chart || i > 0) const Divider(height: 1),
            MergeSemantics(
              child: ListTile(
                title: Text(chart ? '${i + 1}. ${e.title}' : e.title),
                subtitle: Text(
                  joinParts(context, [
                    ?e.type,
                    if (e.date != null) day(e),
                    context.tr('myMarks.marks', {'marks': showMarks(e.marks), 'out_of': showMarks(e.outOf)}),
                  ]),
                ),
                trailing: Text(
                  '${showNumber(e.percent)}%',
                  textDirection: TextDirection.ltr,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                onTap: () => context.push('/student/results/${e.attemptId}'),
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _Chart extends StatelessWidget {
  const _Chart(this.percents);
  final List<double> percents;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
      child: SizedBox(
        height: 190,
        width: double.infinity,
        child: CustomPaint(
          key: const Key('progress-chart'),
          painter: _ChartPainter(
            percents,
            line: theme.colorScheme.primary,
            surface: theme.colorScheme.surfaceContainerLow,
            grid: theme.colorScheme.outlineVariant,
            label: theme.textTheme.bodySmall!.copyWith(color: theme.colorScheme.onSurfaceVariant),
            value: theme.textTheme.bodySmall!.copyWith(
              color: theme.colorScheme.onSurface,
              fontWeight: FontWeight.w600,
            ),
            scaler: MediaQuery.textScalerOf(context).clamp(maxScaleFactor: 1.3),
          ),
        ),
      ),
    );
  }
}

/// Time runs from left to right in every language.
class _ChartPainter extends CustomPainter {
  const _ChartPainter(
    this.percents, {
    required this.line,
    required this.surface,
    required this.grid,
    required this.label,
    required this.value,
    required this.scaler,
  });
  final List<double> percents;
  final Color line;
  final Color surface;
  final Color grid;
  final TextStyle label;
  final TextStyle value;
  final TextScaler scaler;

  @override
  void paint(Canvas canvas, Size size) {
    TextPainter text(String s, TextStyle style) => TextPainter(
      text: TextSpan(text: s, style: style),
      textDirection: TextDirection.ltr,
      textScaler: scaler,
    )..layout();

    final widest = text('100%', label);
    final area = Rect.fromLTRB(
      widest.width + 8,
      widest.height + 8,
      size.width - 4,
      size.height - widest.height - 8,
    );
    double y(double percent) => area.bottom - area.height * percent.clamp(0, 100) / 100;
    for (final percent in const [0, 50, 100]) {
      final at = y(percent.toDouble());
      canvas.drawLine(Offset(area.left, at), Offset(area.right, at), Paint()..color = grid);
      final tick = text('$percent%', label);
      tick.paint(canvas, Offset(widest.width - tick.width, at - tick.height / 2));
    }

    final last = percents.length - 1;
    const inset = 18.0;
    final points = [
      for (final (i, p) in percents.indexed)
        Offset(area.left + inset + (area.width - 2 * inset) * i / last, y(p)),
    ];
    canvas.drawPath(
      Path()..addPolygon(points, false),
      Paint()
        ..color = line
        ..style = PaintingStyle.stroke
        ..strokeWidth = 2
        ..strokeJoin = StrokeJoin.round,
    );
    for (final (i, point) in points.indexed) {
      canvas
        ..drawCircle(point, 7, Paint()..color = surface)
        ..drawCircle(point, 5, Paint()..color = line);
      // With many results only the last one is written out.
      if (percents.length <= 6 || i == last) {
        final v = text('${showNumber(percents[i])}%', value);
        v.paint(canvas, point - Offset(v.width / 2, v.height + 8));
      }
      if (percents.length <= 12 || i == 0 || i == last) {
        final n = text('${i + 1}', label);
        n.paint(canvas, Offset(point.dx - n.width / 2, area.bottom + 6));
      }
    }
  }

  @override
  bool shouldRepaint(_ChartPainter old) =>
      !listEquals(old.percents, percents) || old.line != line || old.scaler != scaler || old.label != label;
}

class _Areas extends StatelessWidget {
  const _Areas(this.areas, {required this.course});
  final List<ProgressArea> areas;
  final int course;

  @override
  Widget build(BuildContext context) => Card(
    child: Column(
      children: [
        for (final (i, area) in areas.indexed) ...[
          if (i > 0) const Divider(height: 1),
          _Area(area, course: course),
        ],
      ],
    ),
  );
}

class _Area extends StatelessWidget {
  const _Area(this.area, {required this.course});
  final ProgressArea area;
  final int course;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final level = switch (area.level) {
      'weak' => 'progress.weak',
      'fair' => 'progress.fair',
      'strong' => 'progress.strong',
      _ => null,
    };
    return Padding(
      padding: const EdgeInsets.all(16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 8,
        children: [
          Wrap(
            alignment: WrapAlignment.spaceBetween,
            crossAxisAlignment: WrapCrossAlignment.center,
            spacing: 12,
            runSpacing: 6,
            children: [
              Text(area.name, style: theme.textTheme.titleSmall),
              StatusPill(context.tr(level ?? 'progress.tooFew')),
            ],
          ),
          if (level != null)
            ExcludeSemantics(
              child: LinearProgressIndicator(
                value: (area.percent! / 100).clamp(0, 1).toDouble(),
                minHeight: 6,
                borderRadius: BorderRadius.circular(3),
              ),
            ),
          Text(
            joinParts(context, [
              context.tr('myMarks.marks', {'marks': showMarks(area.marks), 'out_of': showMarks(area.outOf)}),
              if (level != null) '${showNumber(area.percent!)}%',
            ]),
            style: mutedText(context),
          ),
          if (area.practice > 0)
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: OutlinedButton(
                onPressed: () => context.go(
                  Uri(
                    path: '/student/practice',
                    queryParameters: {
                      'course': '$course',
                      'topic': ?area.topic,
                      if (area.outcome != null) 'co': '${area.outcome}',
                    },
                  ).toString(),
                ),
                child: Text(
                  context.tr('progress.practiseThis'),
                  semanticsLabel: '${context.tr('progress.practiseThis')}: ${area.name}',
                ),
              ),
            ),
        ],
      ),
    );
  }
}
