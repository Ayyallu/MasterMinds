import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/theme.dart';
import '../../core/widgets.dart';
import '../messages/messages.dart';
import '../student/exam.dart' show showMarks;
import 'attempt.dart';
import 'demo.dart';
import 'exam_controller.dart';
import 'math_text.dart';
import 'question_image.dart';

String showTimeLeft(int seconds) {
  String two(int n) => '$n'.padLeft(2, '0');
  final rest = '${two(seconds % 3600 ~/ 60)}:${two(seconds % 60)}';
  return seconds >= 3600 ? '${seconds ~/ 3600}:$rest' : rest;
}

/// Taking an exam (US-74 to US-76), laid out like the website on phones.
class ExamScreen extends ConsumerStatefulWidget {
  const ExamScreen({super.key, required this.examKey});
  final ExamKey examKey;

  @override
  ConsumerState<ExamScreen> createState() => _ExamScreenState();
}

class _ExamScreenState extends ConsumerState<ExamScreen> {
  int _index = 0;
  final _scroll = ScrollController();

  bool get _isDemo => widget.examKey.attemptId == demoAttemptId;
  ExamController get _exam => ref.read(examProvider(widget.examKey).notifier);

  // Messages from the server wait until the exam is closed (US-104).
  late final _messages = ref.read(messagesProvider.notifier);

  @override
  void initState() {
    super.initState();
    _messages.quiet(true);
  }

  @override
  void dispose() {
    _messages.quiet(false);
    _scroll.dispose();
    super.dispose();
  }

  void _goTo(int index) {
    FocusScope.of(context).unfocus();
    setState(() => _index = index);
    if (_scroll.hasClients) _scroll.jumpTo(0);
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(examProvider(widget.examKey));
    final attempt = state.attempt;
    if (attempt == null) return _Loading(error: state.loadError, onRetry: () => _exam.load());
    if (!attempt.isOpen && _isDemo) {
      return DemoEnded(
        timeUp: state.timeUp,
        onAgain: () {
          _index = 0;
          ref.invalidate(examProvider(widget.examKey));
        },
      );
    }
    if (!attempt.isOpen) {
      return _Ended(late: state.late, practiceResult: attempt.practice ? attempt.id : null);
    }
    if (attempt.questions.isEmpty) {
      return _Message(
        title: context.tr('exam.noQuestions'),
        body: [Text(context.tr('exam.noQuestionsBody'))],
      );
    }
    final question = attempt.questions[_index];
    return PopScope(
      canPop: false,
      onPopInvokedWithResult: (popped, _) {
        if (!popped) unawaited(_leave());
      },
      child: Scaffold(
        appBar: AppBar(
          // The time keeps its full width; only the note beside it can shrink.
          title: Row(
            spacing: 12,
            children: [
              _TimeLeft(_exam.secondsLeft),
              Expanded(child: _isDemo ? const _DemoNote() : _SaveNote(state)),
            ],
          ),
        ),
        body: Column(
          children: [
            // How far the student is; the bar below says it in words.
            ExcludeSemantics(
              child: LinearProgressIndicator(value: state.answered / attempt.questions.length, minHeight: 3),
            ),
            if (state.warning case final minutes?)
              _Banner(Notice(context.tr(minutes == 1 ? 'app.oneMinuteLeft' : 'app.fiveMinutesLeft'))),
            if (state.timeUp) _Banner(Notice(context.tr('app.timeUp'), isError: false)),
            if (state.message case final message?) _Banner(Notice(message)),
            Expanded(
              child: SingleChildScrollView(
                controller: _scroll,
                padding: const EdgeInsets.all(16),
                keyboardDismissBehavior: ScrollViewKeyboardDismissBehavior.onDrag,
                child: Center(
                  child: ConstrainedBox(
                    constraints: const BoxConstraints(maxWidth: 640),
                    child: _QuestionView(
                      key: ValueKey(question.id),
                      question: question,
                      number: _index + 1,
                      state: state,
                      onAnswer: (a) => _exam.answer(question.id, a),
                      onFlag: () => _exam.flag(question.id),
                    ),
                  ),
                ),
              ),
            ),
          ],
        ),
        bottomNavigationBar: _BottomBar(
          state: state,
          index: _index,
          onGo: _goTo,
          onList: () => unawaited(_showList()),
          onSubmit: () => unawaited(_confirmSubmit()),
        ),
      ),
    );
  }

  Future<void> _leave() async {
    if (_isDemo) return context.go('/student');
    final leave = await _ask(
      title: context.tr('app.leaveExamTitle'),
      body: [context.tr('app.leaveExamBody')],
      yes: context.tr('app.leaveExam'),
    );
    if (leave && mounted) context.go('/student');
  }

  Future<void> _confirmSubmit() async {
    final state = ref.read(examProvider(widget.examKey));
    if (!state.canEdit) return;
    final total = state.attempt!.questions.length;
    final blank = total - state.answered;
    final submit = await _ask(
      title: context.tr('exam.confirmTitle'),
      body: [
        blank == 0
            ? context.tr('exam.confirmAll', {'total': '$total'})
            : context.tr('exam.confirmSome', {
                'answered': '${state.answered}',
                'total': '$total',
                'blank': '$blank',
              }),
        if (state.flags.isNotEmpty) context.tr('exam.legendFlagged', {'n': '${state.flags.length}'}),
      ],
      yes: context.tr('exam.submitExam'),
    );
    if (submit) await _exam.submit();
  }

  Future<bool> _ask({required String title, required List<String> body, required String yes}) async =>
      await showDialog<bool>(
        context: context,
        builder: (context) => AlertDialog(
          title: Text(title),
          scrollable: true,
          content: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            mainAxisSize: MainAxisSize.min,
            spacing: 12,
            children: [for (final line in body) Text(line)],
          ),
          actions: [
            TextButton(onPressed: () => Navigator.pop(context, false), child: Text(context.tr('app.cancel'))),
            FilledButton(onPressed: () => Navigator.pop(context, true), child: Text(yes)),
          ],
        ),
      ) ??
      false;

  /// Every question as answered, not answered or flagged.
  Future<void> _showList() async {
    final chosen = await showModalBottomSheet<int>(
      context: context,
      isScrollControlled: true,
      useSafeArea: true,
      showDragHandle: true,
      builder: (context) => _QuestionList(examKey: widget.examKey, current: _index),
    );
    if (!mounted || chosen == null) return;
    chosen < 0 ? await _confirmSubmit() : _goTo(chosen);
  }
}

class _Banner extends StatelessWidget {
  const _Banner(this.child);
  final Widget child;

  @override
  Widget build(BuildContext context) =>
      Padding(padding: const EdgeInsets.fromLTRB(16, 8, 16, 0), child: child);
}

class _TimeLeft extends StatelessWidget {
  const _TimeLeft(this.seconds);
  final ValueNotifier<int> seconds;

  @override
  Widget build(BuildContext context) => ValueListenableBuilder(
    valueListenable: seconds,
    builder: (context, value, _) {
      final time = showTimeLeft(value);
      return Text(
        time,
        key: const Key('time-left'),
        semanticsLabel: context.tr('app.timeLeft', {'time': time}),
        textDirection: TextDirection.ltr,
        softWrap: false,
        style: TextStyle(
          color: value <= 300 ? Theme.of(context).colorScheme.error : null,
          fontFeatures: const [FontFeature.tabularFigures()],
          fontWeight: FontWeight.w600,
        ),
      );
    },
  );
}

/// Always in view, so that nobody takes the demo for an exam (US-127).
class _DemoNote extends StatelessWidget {
  const _DemoNote();

  @override
  Widget build(BuildContext context) => Text(
    context.tr('demo.status'),
    textAlign: TextAlign.end,
    maxLines: 2,
    style: Theme.of(context).textTheme.titleSmall?.copyWith(color: Theme.of(context).colorScheme.tertiary),
  );
}

class _SaveNote extends StatelessWidget {
  const _SaveNote(this.state);
  final ExamState state;

  @override
  Widget build(BuildContext context) => Text(
    switch (state.save) {
      SaveStatus.saved => context.tr('exam.saved'),
      SaveStatus.saving => context.tr('exam.saving'),
      SaveStatus.waiting =>
        context.tr('exam.savedLocally') + context.tr('exam.waitingN', {'n': '${state.waiting}'}),
      SaveStatus.failed => context.tr('exam.saveFailed'),
    },
    key: const Key('save-note'),
    textAlign: TextAlign.end,
    maxLines: 2,
    overflow: TextOverflow.ellipsis,
    style: Theme.of(context).textTheme.bodySmall?.copyWith(
      color: state.save == SaveStatus.failed
          ? Theme.of(context).colorScheme.error
          : Theme.of(context).colorScheme.onSurfaceVariant,
    ),
  );
}

class _QuestionView extends StatelessWidget {
  const _QuestionView({
    super.key,
    required this.question,
    required this.number,
    required this.state,
    required this.onAnswer,
    required this.onFlag,
  });
  final Question question;
  final int number;
  final ExamState state;
  final ValueChanged<Answer> onAnswer;
  final VoidCallback onFlag;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final muted = TextStyle(color: theme.colorScheme.onSurfaceVariant);
    final answer = state.answers[question.id];
    final chosen = answer?.options ?? const <int>[];
    final flagged = state.flags.contains(question.id);
    final total = state.attempt!.questions.length;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Wrap(
          alignment: WrapAlignment.spaceBetween,
          crossAxisAlignment: WrapCrossAlignment.center,
          children: [
            Semantics(
              header: true,
              child: Text(
                '${context.tr('exam.questionOf', {'n': '$number', 'total': '$total'})} · '
                '${context.tr(question.marks == 1 ? 'exam.mark' : 'exam.marks', {'n': showMarks(question.marks)})}',
                style: muted,
              ),
            ),
            TextButton.icon(
              onPressed: onFlag,
              icon: Icon(flagged ? Icons.flag : Icons.outlined_flag),
              label: Text(context.tr(flagged ? 'exam.flagged' : 'exam.flag')),
            ),
          ],
        ),
        MathText(
          question.text,
          style: theme.textTheme.bodyLarge?.copyWith(fontSize: 17, height: 1.5, fontWeight: FontWeight.w500),
        ),
        if (question.image case final image?) QuestionImageView(image),
        if (question.textLimit case final limit?)
          _WrittenField(
            value: answer?.text ?? '',
            limit: limit,
            lines: question.type == 'essay' ? 12 : 4,
            enabled: state.canEdit,
            onChanged: (text) => onAnswer(Answer.text(text)),
          )
        else if (question.isNumber)
          ExamNumberField(
            value: answer?.number ?? '',
            enabled: state.canEdit,
            onChanged: (text) => onAnswer(Answer.number(text)),
          )
        else
          for (final option in question.options)
            OptionTile(
              text: option.text,
              image: option.image,
              chosen: chosen.contains(option.id),
              several: question.allowsSeveral,
              onTap: !state.canEdit
                  ? null
                  : () => onAnswer(
                      Answer.options(
                        question.allowsSeveral
                            ? [
                                for (final o in question.options)
                                  if (chosen.contains(o.id) != (o.id == option.id)) o.id,
                              ]
                            : [option.id],
                      ),
                    ),
            ),
        if (answer != null && !answer.isComplete) Notice(context.tr('app.notNumber')),
        if (state.refused[question.id] case final reason?) Notice(reason),
        if (!question.isNumber && chosen.isNotEmpty)
          Align(
            alignment: AlignmentDirectional.centerStart,
            child: TextButton(
              onPressed: state.canEdit ? () => onAnswer(const Answer.options([])) : null,
              child: Text(context.tr('app.clearAnswer')),
            ),
          ),
      ],
    );
  }
}

class OptionTile extends StatelessWidget {
  const OptionTile({
    super.key,
    required this.text,
    required this.image,
    required this.chosen,
    required this.several,
    required this.onTap,
  });
  final String text;
  final QuestionImageRef? image;
  final bool chosen;
  final bool several;
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    final tile = MergeSemantics(
      child: Semantics(
        checked: chosen,
        inMutuallyExclusiveGroup: !several,
        button: true,
        child: Material(
          color: chosen ? scheme.primary.withValues(alpha: 0.10) : scheme.surface,
          shape: RoundedRectangleBorder(
            borderRadius: BorderRadius.circular(12),
            side: BorderSide(color: chosen ? scheme.primary : scheme.outline, width: chosen ? 2 : 1),
          ),
          clipBehavior: Clip.antiAlias,
          child: InkWell(
            onTap: onTap,
            child: ConstrainedBox(
              constraints: const BoxConstraints(minHeight: 52),
              child: Padding(
                padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
                child: Row(
                  spacing: 12,
                  children: [
                    Icon(
                      several
                          ? (chosen ? Icons.check_box : Icons.check_box_outline_blank)
                          : (chosen ? Icons.radio_button_checked : Icons.radio_button_unchecked),
                      color: chosen ? scheme.primary : scheme.onSurfaceVariant,
                    ),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        spacing: 8,
                        children: [
                          MathText(text, style: Theme.of(context).textTheme.bodyLarge),
                          if (image case final image?) QuestionImageView(image, maxHeight: 200, zoom: false),
                        ],
                      ),
                    ),
                  ],
                ),
              ),
            ),
          ),
        ),
      ),
    );
    // The tile is one button; its image is zoomed with a button beside it.
    return withZoomButton(image, tile);
  }
}

class ExamNumberField extends StatefulWidget {
  const ExamNumberField({super.key, required this.value, required this.enabled, required this.onChanged});
  final String value;
  final bool enabled;
  final ValueChanged<String> onChanged;

  @override
  State<ExamNumberField> createState() => _ExamNumberFieldState();
}

class _ExamNumberFieldState extends State<ExamNumberField> {
  late final _text = TextEditingController(text: widget.value);

  @override
  void didUpdateWidget(ExamNumberField old) {
    super.didUpdateWidget(old);
    // Loaded again from the server.
    if (widget.value != old.value && widget.value != _text.text) _text.text = widget.value;
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextField(
    key: const Key('number'),
    controller: _text,
    enabled: widget.enabled,
    decoration: InputDecoration(
      labelText: context.tr('exam.numericalLabel'),
      helperText: context.tr('exam.numberHint'),
      helperMaxLines: 3,
    ),
    textDirection: TextDirection.ltr,
    autocorrect: false,
    enableSuggestions: false,
    keyboardType: const TextInputType.numberWithOptions(signed: true, decimal: true),
    inputFormatters: [_PlainDigits(), LengthLimitingTextInputFormatter(40)],
    onChanged: widget.onChanged,
  );
}

/// US-11: a short answer or an essay, with the characters used and allowed.
class _WrittenField extends StatefulWidget {
  const _WrittenField({
    required this.value,
    required this.limit,
    required this.lines,
    required this.enabled,
    required this.onChanged,
  });
  final String value;
  final int limit;
  final int lines;
  final bool enabled;
  final ValueChanged<String> onChanged;

  @override
  State<_WrittenField> createState() => _WrittenFieldState();
}

class _WrittenFieldState extends State<_WrittenField> {
  late final _text = TextEditingController(text: widget.value);

  @override
  void didUpdateWidget(_WrittenField old) {
    super.didUpdateWidget(old);
    // Loaded again from the server.
    if (widget.value != old.value && widget.value != _text.text) _text.text = widget.value;
  }

  @override
  void dispose() {
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => TextField(
    key: const Key('written'),
    controller: _text,
    enabled: widget.enabled,
    minLines: widget.lines,
    maxLines: null,
    keyboardType: TextInputType.multiline,
    textCapitalization: TextCapitalization.sentences,
    decoration: InputDecoration(labelText: context.tr('exam.writtenLabel'), alignLabelWithHint: true),
    inputFormatters: [_CodePointLimit(widget.limit)],
    buildCounter: (context, {required currentLength, required isFocused, required maxLength}) => Text(
      context.tr('exam.charCount', {'n': '${_text.text.runes.length}', 'max': '${widget.limit}'}),
      style: Theme.of(context).textTheme.bodySmall,
    ),
    onChanged: widget.onChanged,
  );
}

/// The server counts code points, which Hindi and Urdu letters with marks
/// have more of than visible letters, so the limit counts them too.
class _CodePointLimit extends TextInputFormatter {
  _CodePointLimit(this.limit);
  final int limit;

  @override
  TextEditingValue formatEditUpdate(TextEditingValue oldValue, TextEditingValue newValue) {
    final runes = newValue.text.runes;
    if (runes.length <= limit) return newValue;
    final text = String.fromCharCodes(runes.take(limit));
    return TextEditingValue(
      text: text,
      selection: TextSelection.collapsed(offset: text.length),
    );
  }
}

/// Keypads type a comma, or Arabic, Urdu or Hindi digits, in some languages.
class _PlainDigits extends TextInputFormatter {
  static const _zeros = [0x0660, 0x06F0, 0x0966];

  @override
  TextEditingValue formatEditUpdate(TextEditingValue before, TextEditingValue after) => after.copyWith(
    text: String.fromCharCodes(
      after.text.codeUnits.map((c) {
        if (c == 0x2C || c == 0x066B) return 0x2E;
        if (c == 0x2212) return 0x2D;
        for (final zero in _zeros) {
          if (c >= zero && c < zero + 10) return c - zero + 0x30;
        }
        return c;
      }),
    ),
  );
}

class _BottomBar extends StatelessWidget {
  const _BottomBar({
    required this.state,
    required this.index,
    required this.onGo,
    required this.onList,
    required this.onSubmit,
  });
  final ExamState state;
  final int index;
  final ValueChanged<int> onGo;
  final VoidCallback onList;
  final VoidCallback onSubmit;

  @override
  Widget build(BuildContext context) {
    final total = state.attempt!.questions.length;
    final last = index == total - 1;
    final flagged = state.flags.isEmpty ? '' : context.tr('exam.flaggedN', {'n': '${state.flags.length}'});
    return Material(
      color: Theme.of(context).colorScheme.surface,
      shape: Border(top: BorderSide(color: Theme.of(context).colorScheme.outlineVariant)),
      child: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(8),
          child: Row(
            children: [
              IconButton(
                tooltip: context.tr('exam.prevAria'),
                icon: const Icon(Icons.arrow_back),
                onPressed: index == 0 ? null : () => onGo(index - 1),
              ),
              Expanded(
                child: TextButton(
                  onPressed: onList,
                  child: Text(
                    '${context.tr('exam.questions')} ${state.answered}/$total$flagged',
                    textAlign: TextAlign.center,
                  ),
                ),
              ),
              if (last)
                Flexible(
                  child: FilledButton(
                    key: const Key('submit'),
                    style: inkButton(context),
                    onPressed: state.canEdit ? onSubmit : null,
                    child: state.submitting
                        ? SizedBox.square(
                            dimension: 22,
                            child: CircularProgressIndicator(
                              strokeWidth: 2.5,
                              semanticsLabel: context.tr('common.loading'),
                            ),
                          )
                        : Text(context.tr('exam.submit')),
                  ),
                )
              else
                IconButton.filled(
                  tooltip: context.tr('exam.nextAria'),
                  style: IconButton.styleFrom(backgroundColor: brandFill, foregroundColor: Colors.white),
                  icon: const Icon(Icons.arrow_forward),
                  onPressed: () => onGo(index + 1),
                ),
            ],
          ),
        ),
      ),
    );
  }
}

class _QuestionList extends ConsumerWidget {
  const _QuestionList({required this.examKey, required this.current});
  final ExamKey examKey;
  final int current;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final state = ref.watch(examProvider(examKey));
    final questions = state.attempt?.questions ?? const <Question>[];
    final scheme = Theme.of(context).colorScheme;
    return SingleChildScrollView(
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 16,
        children: [
          Semantics(
            header: true,
            child: Text(context.tr('exam.questions'), style: Theme.of(context).textTheme.titleLarge),
          ),
          Wrap(
            spacing: 8,
            runSpacing: 8,
            children: [
              for (final (i, q) in questions.indexed)
                () {
                  final answered = !(state.answers[q.id]?.isEmpty ?? true);
                  final flagged = state.flags.contains(q.id);
                  return Semantics(
                    label:
                        context.tr('exam.questionAria', {'n': '${i + 1}'}) +
                        context.tr(answered ? 'exam.answeredAria' : 'exam.notAnsweredAria') +
                        (flagged ? context.tr('exam.flaggedAria') : ''),
                    button: true,
                    selected: i == current,
                    excludeSemantics: true,
                    onTap: () => Navigator.pop(context, i),
                    child: OutlinedButton(
                      key: Key('question-${i + 1}'),
                      style: OutlinedButton.styleFrom(
                        // The bubbles of an answer sheet; wider with a flag or large text.
                        shape: const StadiumBorder(),
                        minimumSize: const Size(48, 48),
                        padding: const EdgeInsets.symmetric(horizontal: 8),
                        backgroundColor: answered ? brandFill : null,
                        foregroundColor: answered ? Colors.white : scheme.onSurface,
                        side: BorderSide(
                          color: i == current ? scheme.onSurface : scheme.outline,
                          width: i == current ? 2.5 : 1,
                        ),
                      ),
                      onPressed: () => Navigator.pop(context, i),
                      child: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [Text('${i + 1}'), if (flagged) const Icon(Icons.flag, size: 16)],
                      ),
                    ),
                  );
                }(),
            ],
          ),
          Text(
            [
              context.tr('exam.legendAnswered', {'n': '${state.answered}'}),
              context.tr('exam.legendNotAnswered', {'n': '${questions.length - state.answered}'}),
              context.tr('exam.legendFlagged', {'n': '${state.flags.length}'}),
            ].join(' · '),
            style: TextStyle(color: scheme.onSurfaceVariant),
          ),
          FilledButton(
            style: inkButton(context),
            onPressed: state.canEdit ? () => Navigator.pop(context, -1) : null,
            child: Text(context.tr('exam.submitExam')),
          ),
        ],
      ),
    );
  }
}

class _Loading extends StatelessWidget {
  const _Loading({required this.error, required this.onRetry});
  final String? error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => error == null
      ? Scaffold(
          body: Center(child: CircularProgressIndicator(semanticsLabel: context.tr('exam.loading'))),
        )
      : _Message(
          title: context.tr('exam.unable'),
          body: [
            Notice(error!),
            OutlinedButton(onPressed: onRetry, child: Text(context.tr('app.retry'))),
          ],
        );
}

class _Ended extends StatelessWidget {
  const _Ended({required this.late, this.practiceResult});
  final int late;

  /// US-106: the attempt id of a practice test, whose result is ready now.
  final int? practiceResult;

  @override
  Widget build(BuildContext context) => _Message(
    title: context.tr('exam.submittedTitle'),
    body: [
      Text(context.tr(practiceResult == null ? 'app.submittedBody' : 'exam.practiceSubmittedBody')),
      if (late > 0) Notice(lateNote(late)),
      if (practiceResult case final id?)
        OutlinedButton(
          onPressed: () => context.go('/student/results/$id'),
          child: Text(context.tr('exam.seeAnswers')),
        ),
    ],
  );
}

String lateNote(int n) => tr(n == 1 ? 'app.lateOne' : 'app.lateMany', {'n': '$n'});

class _Message extends StatelessWidget {
  const _Message({required this.title, required this.body});
  final String title;
  final List<Widget> body;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: PageColumn(
      children: [
        Semantics(header: true, child: Text(title, style: Theme.of(context).textTheme.headlineSmall)),
        const SizedBox(height: 16),
        for (final child in body) Padding(padding: const EdgeInsets.only(bottom: 16), child: child),
        FilledButton(
          onPressed: () => context.go('/student'),
          child: Text(context.tr('common.backToDashboard')),
        ),
      ],
    ),
  );
}
