import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../exam/exam_screen.dart' show ExamNumberField, OptionTile;
import '../exam/math_text.dart';
import '../exam/question_image.dart';
import '../exam/report_question.dart';
import '../exam/result_screen.dart';
import 'exam.dart';
import 'practice.dart';

typedef _Question = ({
  int itemId,
  int number,
  String type,
  String text,
  QuestionImageRef? image,
  List<({int id, String text, QuestionImageRef? image})> options,
});

typedef _Checked = ({int number, ResultQuestion question});
typedef _State = ({int total, int right, bool finished, _Question? question});
typedef _Head = ({int courseId, String course, bool mistakes, String? topic, String? outcome});

_Checked _checked(Map<String, Object?> j) => (number: j['number']! as int, question: readAnswered(j));

_State _state(Map<String, Object?> j) => (
  total: j['total']! as int,
  right: j['right']! as int,
  finished: j['finished']! as bool,
  question: switch (j['question']) {
    final Map<String, Object?> q => (
      itemId: q['item_id']! as int,
      number: q['number']! as int,
      type: q['type']! as String,
      text: q['text']! as String,
      image: QuestionImageRef.fromJson(q['image']),
      options: [
        for (final o in (q['options']! as List<Object?>).cast<Map<String, Object?>>())
          (id: o['id']! as int, text: o['text']! as String, image: QuestionImageRef.fromJson(o['image'])),
      ],
    ),
    _ => null,
  },
);

/// One question at a time (US-124). The server gives the answer only after the
/// student's own answer is final, and closes the page while they have an exam.
class PracticeSession extends ConsumerStatefulWidget {
  const PracticeSession({super.key, required this.student, required this.id});
  final Student student;
  final int id;

  @override
  ConsumerState<PracticeSession> createState() => _PracticeSessionState();
}

class _PracticeSessionState extends ConsumerState<PracticeSession> {
  _Head? _head;
  _State? _now;
  List<_Checked> _all = const [];
  _Checked? _last;
  Set<int> _chosen = {};
  String _number = '';
  bool _busy = false;
  String? _error;
  ({DateTime? until})? _lock;
  final _scroll = ScrollController();
  late final Timer _timer;
  late final AppLifecycleListener _lifecycle;

  SessionApi get _api => ref.read(sessionApiProvider);
  ReportSource get _source => (field: 'practice_id', id: widget.id);
  String get _path => '/student/practice/sessions/${widget.id}';

  @override
  void initState() {
    super.initState();
    // An exam can start while this page is open.
    _timer = Timer.periodic(const Duration(minutes: 1), (_) => _look());
    _lifecycle = AppLifecycleListener(onResume: _look);
    unawaited(_load());
  }

  @override
  void dispose() {
    _timer.cancel();
    _lifecycle.dispose();
    _scroll.dispose();
    super.dispose();
  }

  void _failed(ApiException e) {
    if (!mounted || e is SessionEnded) return;
    setState(() {
      _lock = e.examLock;
      _error = e.examLock == null ? e.message : null;
      // An exam takes the question and its answer off the screen.
      if (e.examLock != null) {
        _now = null;
        _last = null;
        _all = const [];
      }
    });
  }

  void _show(Object? json) {
    final (head, now, all) = readJson(
      json,
      (j) => (
        (
          courseId: j['course_id']! as int,
          course: '${j['course_code']} ${j['course_name']}',
          mistakes: j['mistakes']! as bool,
          topic: j['topic'] as String?,
          outcome: j['co_code'] as String?,
        ),
        _state(j),
        [...(j['questions']! as List<Object?>).cast<Map<String, Object?>>().map(_checked)],
      ),
    );
    if (!mounted) return;
    setState(() {
      _head = head;
      _now = now;
      _all = all;
      _last = null;
      _lock = null;
      _error = null;
    });
  }

  Future<void> _load() async {
    try {
      _show(await _api.get(_path));
    } on ApiException catch (e) {
      _failed(e);
    }
  }

  Future<void> _look() async {
    try {
      final json = await _api.get(_path);
      if (mounted && _lock != null) _show(json);
    } on ApiException catch (e) {
      // Anything else is asked again soon.
      if (e.examLock != null) _failed(e);
    }
  }

  Future<void> _check(_Question q) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final json = await _api.post(
        '$_path/answers',
        body: {
          'item_id': q.itemId,
          if (q.type == 'numerical')
            'numerical_value': _number.trim()
          else
            'selected_option_ids': [..._chosen],
        },
      );
      final (now, checked) = readJson(
        json,
        (j) => (_state(j), _checked(j['checked']! as Map<String, Object?>)),
      );
      if (!mounted) return;
      setState(() {
        _now = now;
        _last = checked;
        _chosen = {};
        _number = '';
      });
      _toTop();
      // The page below shows how far this practice is.
      ref.invalidate(practiceProvider(widget.student));
    } on ApiException catch (e) {
      _failed(e);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _next() {
    if (_now!.finished) {
      unawaited(_load());
    } else {
      setState(() => _last = null);
    }
    _toTop();
  }

  void _toTop() {
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('practice.title'))),
    body: SafeArea(
      child: SingleChildScrollView(
        controller: _scroll,
        padding: const EdgeInsets.all(16),
        child: Center(
          child: ConstrainedBox(
            constraints: const BoxConstraints(maxWidth: 640),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 12,
              children: _content(context),
            ),
          ),
        ),
      ),
    ),
  );

  List<Widget> _content(BuildContext context) {
    if (_lock case final lock?) return [Notice(practiceLocked(context, lock.until), isError: false)];
    final now = _now;
    if (now == null) {
      return _error == null
          ? const [PageLoading()]
          : [Notice(_error!), OutlinedButton(onPressed: _load, child: Text(context.tr('app.retry')))];
    }
    final head = _head!;
    final about = Text(
      '${head.course} · '
      '${practiceAbout(context, mistakes: head.mistakes, topic: head.topic, outcome: head.outcome)}',
      style: mutedText(context),
    );
    final last = _last;
    if (last == null && now.finished) return _summary(context, now, about);
    final q = now.question;
    return [
      about,
      Semantics(
        header: true,
        child: Text(
          context.tr('practice.question', {
            'n': '${last?.number ?? q?.number ?? now.total}',
            'total': '${now.total}',
          }),
          style: Theme.of(context).textTheme.titleSmall,
        ),
      ),
      if (_error case final error?) Notice(error),
      if (last != null) ...[
        Notice(
          context.tr(last.question.correct ?? false ? 'practice.isRight' : 'practice.isWrong'),
          isError: !(last.question.correct ?? false),
        ),
        AnsweredQuestionCard(
          last.number,
          last.question,
          key: ValueKey(last.number),
          source: _source,
          withMarks: false,
        ),
        FilledButton(
          onPressed: _next,
          child: Text(context.tr(now.finished ? 'practice.finish' : 'practice.next')),
        ),
      ] else if (q != null)
        ..._ask(context, q),
    ];
  }

  List<Widget> _ask(BuildContext context, _Question q) {
    final several = q.type == 'multi_mcq';
    final ready = q.type == 'numerical' ? _number.trim().isNotEmpty : _chosen.isNotEmpty;
    return [
      MathText(
        q.text,
        style: Theme.of(context).textTheme.bodyLarge
            ?.copyWith(fontSize: 17, height: 1.5, fontWeight: FontWeight.w500),
      ),
      if (q.image case final image?) QuestionImageView(image),
      if (q.type == 'numerical')
        ExamNumberField(
          key: ValueKey(q.itemId),
          value: _number,
          enabled: !_busy,
          onChanged: (text) => setState(() => _number = text),
        )
      else
        for (final o in q.options)
          OptionTile(
            text: o.text,
            image: o.image,
            chosen: _chosen.contains(o.id),
            several: several,
            onTap: _busy
                ? null
                : () => setState(
                    () => _chosen = several
                        ? (_chosen.contains(o.id) ? ({..._chosen}..remove(o.id)) : {..._chosen, o.id})
                        : {o.id},
                  ),
          ),
      FilledButton(
        onPressed: ready && !_busy ? () => _check(q) : null,
        child: Text(context.tr('practice.check')),
      ),
      Text(context.tr('practice.final'), style: mutedText(context)),
    ];
  }

  List<Widget> _summary(BuildContext context, _State now, Widget about) {
    if (now.total == 0) return [Notice(context.tr('practice.gone'), isError: false)];
    final wrong = [..._all.where((c) => c.question.correct != true)];
    final right = [..._all.where((c) => c.question.correct == true)];
    return [
      InfoCard(
        title: context.tr('practice.done'),
        lines: [about, if (wrong.isEmpty) Text(context.tr('practice.allRight'))],
        strong: context.tr('practice.rightOf', {'right': '${now.right}', 'total': '${now.total}'}),
        action: ButtonRow([
          FilledButton(
            onPressed: () => context.go('/student/practice?course=${_head!.courseId}'),
            child: Text(context.tr('practice.new')),
          ),
          OutlinedButton(
            onPressed: () => context.go('/student/progress'),
            child: Text(context.tr('study.progress')),
          ),
        ]),
      ),
      for (final (title, list) in [('practice.wrongOnes', wrong), ('practice.rightOnes', right)])
        if (list.isNotEmpty) ...[
          PageHeading(context.tr(title)),
          for (final c in list) AnsweredQuestionCard(c.number, c.question, source: _source, withMarks: false),
        ],
    ];
  }
}
