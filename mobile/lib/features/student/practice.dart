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
import 'exam.dart';
import 'progress.dart' show topicName;

typedef PracticeCourse = ({
  int id,
  String name,
  int available,
  List<({String name, int count})> topics,
  List<({int id, String name, int count})> outcomes,
  int mistakes,
  bool locked,
  DateTime? lockedUntil,
});

typedef PracticeHead = ({
  int id,
  int courseId,
  String course,
  bool mistakes,
  String? topic,
  String? outcome,
  DateTime created,
  bool finished,
  int total,
  int answered,
  int right,
});

typedef PracticeOverview = ({List<PracticeCourse> courses, List<PracticeHead> sessions, int leftToday});
typedef Mistake = ({String text, bool rightOnce});

Iterable<Map<String, Object?>> _maps(Object? list) => (list! as List<Object?>).cast();

/// Nothing of it is kept on the phone: an exam closes practice (US-124).
final practiceProvider = FutureProvider.autoDispose.family<PracticeOverview, Student>(
  (ref, student) async => readJson(
    await ref
        .watch(sessionApiProvider)
        .get('/student/practice', query: {'institution_id': '${student.collegeId}'}),
    (j) => (
      leftToday: j['left_today']! as int,
      courses: [
        for (final c in _maps(j['courses']))
          (
            id: c['id']! as int,
            name: '${c['code']} ${c['name']}',
            available: c['available']! as int,
            topics: [
              for (final t in _maps(c['topics'])) (name: t['name']! as String, count: t['count']! as int),
            ],
            outcomes: [
              for (final o in _maps(c['outcomes']))
                (id: o['id']! as int, name: '${o['code']} ${o['description']}', count: o['count']! as int),
            ],
            mistakes: c['mistakes']! as int,
            locked: c['locked']! as bool,
            lockedUntil: DateTime.tryParse('${c['locked_until'] ?? ''}'),
          ),
      ],
      sessions: [
        for (final s in _maps(j['sessions']))
          (
            id: s['id']! as int,
            courseId: s['course_id']! as int,
            course: s['course_code']! as String,
            mistakes: s['mistakes']! as bool,
            topic: s['topic'] as String?,
            outcome: s['co_code'] as String?,
            created: DateTime.parse(s['created_at']! as String),
            finished: s['finished']! as bool,
            total: s['total']! as int,
            answered: s['answered']! as int,
            right: s['right']! as int,
          ),
      ],
    ),
  ),
);

final mistakesProvider = FutureProvider.autoDispose.family<List<Mistake>, ({Student student, int course})>(
  (ref, key) async => readJson(
    await ref
        .watch(sessionApiProvider)
        .get(
          '/student/practice/mistakes',
          query: {'institution_id': '${key.student.collegeId}', 'course_id': '${key.course}'},
        ),
    (j) => [
      for (final q in _maps(j['questions']))
        (text: q['text']! as String, rightOnce: q['right_once']! as bool),
    ],
  ),
);

String practiceAbout(BuildContext context, {required bool mistakes, String? topic, String? outcome}) =>
    mistakes
    ? context.tr('practice.mistakes')
    : topic != null
    ? topicName(topic)
    : outcome ?? context.tr('practice.allTopics');

String practiceLocked(BuildContext context, DateTime? until) => until == null
    ? context.tr('practice.locked')
    : context.tr('practice.lockedUntil', {'when': showTime(context, until)});

/// Practise by yourself, and try mistakes again (US-124, US-125).
class PracticeScreen extends ConsumerWidget {
  const PracticeScreen({super.key, required this.student, this.course, this.topic, this.outcome});
  final Student student;

  /// Asked for by "Practise this" in My progress.
  final int? course;
  final String? topic;
  final int? outcome;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = practiceProvider(student);
    final state = ref.watch(provider);
    Future<void> again() async {
      try {
        final _ = await ref.refresh(provider.future);
      } on ApiException {
        /* shown below */
      }
    }

    final data = state.value;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('practice.title'))),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: [
            if (state case AsyncError(:final error, isLoading: false)) ...[
              Notice(error is ApiException ? error.message : context.tr('practice.loadFailed')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ] else if (data == null)
              const PageLoading()
            else if (data.courses.every((c) => c.available == 0) && data.sessions.isEmpty)
              InfoCard(
                title: context.tr('practice.none'),
                icon: Icons.edit_outlined,
                lines: [Text(context.tr('practice.noneBody'), style: mutedText(context))],
              )
            else
              _Choices(
                // Another "Practise this" starts with its own choice.
                key: ValueKey((course, topic, outcome)),
                student: student,
                data: data,
                course: course,
                topic: topic,
                outcome: outcome,
              ),
          ],
        ),
      ),
    );
  }
}

class _Choices extends ConsumerStatefulWidget {
  const _Choices({
    super.key,
    required this.student,
    required this.data,
    required this.course,
    required this.topic,
    required this.outcome,
  });
  final Student student;
  final PracticeOverview data;
  final int? course;
  final String? topic;
  final int? outcome;

  @override
  ConsumerState<_Choices> createState() => _ChoicesState();
}

class _ChoicesState extends ConsumerState<_Choices> {
  static const _counts = [5, 10, 15, 20];

  late int? _course =
      (_courses.where((c) => c.id == widget.course).firstOrNull ??
              _courses.where((c) => c.available > 0 && !c.locked).firstOrNull ??
              _courses.firstOrNull)
          ?.id;

  /// A topic's name or an outcome's id.
  late Object? _area = widget.topic ?? widget.outcome;
  int _count = 10;
  bool _busy = false;
  String? _error;

  /// Kept until the server has answered, so that Start after a lost connection
  /// never makes a second practice.
  ({Object choice, String id})? _request;

  List<PracticeCourse> get _courses => widget.data.courses;

  Future<void> _start(PracticeCourse course, {required bool mistakes, String? topic, int? outcome}) async {
    final choice = (course.id, mistakes, _count, topic, outcome);
    if (_request?.choice != choice) _request = (choice: choice, id: newRequestKey());
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final json = await ref
          .read(sessionApiProvider)
          .post(
            '/student/practice/sessions',
            body: {
              'institution_id': widget.student.collegeId,
              'client_id': _request!.id,
              'course_id': course.id,
              'count': mistakes ? 20 : _count,
              'mistakes': mistakes,
              'topic': topic,
              'co_id': outcome,
            },
          );
      final id = readJson(json, (j) => j['id']! as int);
      if (mounted) context.go('/student/practice/$id');
      _request = null;
    } on ApiException catch (e) {
      if (!mounted) return;
      if (e.examLock != null) {
        ref.invalidate(practiceProvider(widget.student));
      } else {
        setState(() => _error = e.message);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final course = _courses.where((c) => c.id == _course).firstOrNull;
    final left = widget.data.leftToday;
    final topic = course?.topics.where((t) => t.name == _area).firstOrNull;
    final outcome = course?.outcomes.where((o) => o.id == _area).firstOrNull;
    final fits = topic?.count ?? outcome?.count ?? course?.available ?? 0;
    final unfinished = widget.data.sessions.any((s) => s.courseId == _course && !s.finished);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Text(context.tr('practice.subtitle'), style: mutedText(context)),
        if (course != null)
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                spacing: 14,
                children: [
                  Semantics(
                    header: true,
                    child: Text(context.tr('practice.new'), style: Theme.of(context).textTheme.titleMedium),
                  ),
                  if (_error case final error?) Notice(error),
                  ChoiceField<int>(
                    label: context.tr('progress.course'),
                    value: course.id,
                    options: [for (final c in _courses) (c.id, c.name)],
                    onChanged: (id) => setState(() {
                      _course = id;
                      _area = null;
                    }),
                  ),
                  if (course.locked)
                    Notice(practiceLocked(context, course.lockedUntil), isError: false)
                  else if (course.available == 0)
                    Notice(context.tr('practice.noneHere'), isError: false)
                  else ...[
                    if (course.topics.isNotEmpty || course.outcomes.isNotEmpty)
                      ChoiceField<Object>(
                        label: context.tr('practice.about'),
                        value: topic?.name ?? outcome?.id,
                        none: '${context.tr('practice.allTopics')} (${course.available})',
                        options: [
                          for (final t in course.topics) (t.name, '${topicName(t.name)} (${t.count})'),
                          for (final o in course.outcomes) (o.id, '${o.name} (${o.count})'),
                        ],
                        onChanged: (area) => setState(() => _area = area),
                      ),
                    Text(context.tr('practice.count')),
                    Wrap(
                      spacing: 8,
                      children: [
                        for (final n in _counts)
                          ChoiceChip(
                            label: Text('$n'),
                            selected: _count == n,
                            onSelected: (_) => setState(() => _count = n),
                          ),
                      ],
                    ),
                    if (fits < _count)
                      Text(context.tr('practice.fewer', {'n': '$fits'}), style: mutedText(context)),
                    if (unfinished) Text(context.tr('practice.endsOld'), style: mutedText(context)),
                    FilledButton(
                      onPressed: _busy || left == 0
                          ? null
                          : () => _start(course, mistakes: false, topic: topic?.name, outcome: outcome?.id),
                      child: Text(context.tr('practice.start')),
                    ),
                    Text(context.tr('practice.leftToday', {'n': '$left'}), style: mutedText(context)),
                  ],
                ],
              ),
            ),
          ),
        if (course != null && !course.locked)
          InfoCard(
            title: context.tr('practice.mistakes'),
            lines: [
              Text(
                course.mistakes == 0
                    ? context.tr('practice.mistakesNone')
                    : context.tr('practice.mistakesCount', {'n': '${course.mistakes}'}),
                style: mutedText(context),
              ),
            ],
            action: course.mistakes == 0
                ? null
                : ButtonRow([
                    FilledButton(
                      onPressed: _busy || left == 0 ? null : () => _start(course, mistakes: true),
                      child: Text(context.tr('practice.mistakesStart')),
                    ),
                    OutlinedButton(
                      onPressed: () => showDialog<void>(
                        context: context,
                        builder: (_) => _MistakeList((student: widget.student, course: course.id)),
                      ),
                      child: Text(context.tr('practice.mistakesShow')),
                    ),
                  ]),
          ),
        if (widget.data.sessions.isNotEmpty) PageHeading(context.tr('practice.latest')),
        for (final s in widget.data.sessions)
          InfoCard(
            title:
                '${s.course} · ${practiceAbout(context, mistakes: s.mistakes, topic: s.topic, outcome: s.outcome)}',
            lines: [
              Text(
                joinParts(context, [
                  showTime(context, s.created),
                  s.finished
                      ? context.tr('practice.rightOf', {'right': '${s.right}', 'total': '${s.total}'})
                      : context.tr('practice.sofar', {'answered': '${s.answered}', 'total': '${s.total}'}),
                ]),
                style: mutedText(context),
              ),
            ],
            pill: _courses.any((c) => c.id == s.courseId && c.locked)
                ? StatusPill(context.tr('chat.lockedShort'))
                : null,
            action: _courses.any((c) => c.id == s.courseId && c.locked)
                ? null
                : OutlinedButton(
                    onPressed: () => context.go('/student/practice/${s.id}'),
                    child: Text(context.tr(s.finished ? 'practice.look' : 'practice.goOn')),
                  ),
          ),
      ],
    );
  }
}

class _MistakeList extends ConsumerWidget {
  const _MistakeList(this.course);
  final ({Student student, int course}) course;

  @override
  Widget build(BuildContext context, WidgetRef ref) => LoadedDialog(
    title: context.tr('practice.mistakes'),
    state: ref.watch(mistakesProvider(course)),
    onRetry: () => ref.invalidate(mistakesProvider(course)),
    content: (questions) => [
      for (final q in questions) ...[
        MathText(q.text),
        if (q.rightOnce)
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: StatusPill(context.tr('practice.rightOnce')),
          ),
        const Divider(),
      ],
    ],
  );
}
