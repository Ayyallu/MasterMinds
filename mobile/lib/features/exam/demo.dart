import 'dart:async';

import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../student/study_notes.dart';
import 'attempt.dart';
import 'exam_clock.dart';
import 'exam_controller.dart';

/// Stands for the demo (US-127) where a real attempt has its number.
const demoAttemptId = -1;

/// The exam screen's controller without a server and without saving: nothing
/// is sent, kept on the phone or recorded.
class DemoController extends ExamController {
  DemoController(super.key);
  static const _seconds = 5 * 60;

  late Duration _startedAt;
  late Timer _ticker;

  @override
  ExamState build() {
    _startedAt = ref.read(examClockProvider).running;
    secondsLeft.value = _seconds;
    _ticker = Timer.periodic(const Duration(seconds: 1), (_) => _tick());
    // "Try again" builds this once more, so the seconds are not disposed.
    ref.onDispose(() => _ticker.cancel());
    return ExamState(attempt: _attempt('in_progress'));
  }

  @override
  Future<void> load() async {}

  @override
  void answer(int questionId, Answer answer) {
    if (!state.canEdit) return;
    state = state.copy(answers: {...state.answers, questionId: answer}, message: () => null);
  }

  @override
  void flag(int questionId) {
    final flags = {...state.flags};
    if (!flags.remove(questionId)) flags.add(questionId);
    state = state.copy(flags: flags);
  }

  void _tick() {
    final passed = ref.read(examClockProvider).running - _startedAt;
    final left = secondsLeft.value = (_seconds - passed.inSeconds).clamp(0, _seconds);
    if (left == 0) {
      unawaited(submit(automatic: true));
    } else if ((left <= 60 && left > 50) != (state.warning != null)) {
      state = state.copy(warning: () => left > 50 ? 1 : null);
    }
  }

  @override
  Future<void> submit({bool automatic = false}) async {
    if (!state.attempt!.isOpen || !automatic && mustCorrect()) return;
    _ticker.cancel();
    state = ExamState(attempt: _attempt('submitted'), timeUp: automatic);
    await ref.read(studyNotesProvider(key.student.userId).notifier).demoFinished();
  }

  static Attempt _attempt(String status) {
    var id = 0;
    Question question(String type, String text, [List<String> options = const []]) => Question(
      id: ++id,
      type: type,
      text: tr(text),
      marks: 1,
      options: [for (final (i, option) in options.indexed) (id: i + 1, text: option, image: null)],
    );
    return Attempt(
      id: demoAttemptId,
      examId: demoAttemptId,
      number: 1,
      status: status,
      deadline: null,
      secondsLeft: _seconds,
      questions: [
        question('single_mcq', 'demo.q1', [tr('demo.q1a'), tr('demo.q1b'), tr('demo.q1c')]),
        question('multi_mcq', 'demo.q2', ['2', '5', '8', '11']),
        question('true_false', 'demo.q3', [tr('demo.true'), tr('demo.false')]),
        question('numerical', 'demo.q4'),
        question('short_answer', 'demo.q5'),
      ],
    );
  }
}

/// After the demo: that it worked, and what happens after a real exam.
class DemoEnded extends StatelessWidget {
  const DemoEnded({super.key, required this.timeUp, required this.onAgain});
  final VoidCallback onAgain;
  final bool timeUp;

  @override
  Widget build(BuildContext context) => Scaffold(
    body: PageColumn(
      children: [
        Icon(Icons.check_circle, size: 48, color: Theme.of(context).colorScheme.primary),
        const SizedBox(height: 12),
        Semantics(
          header: true,
          child: Text(
            context.tr('demo.done'),
            textAlign: TextAlign.center,
            style: Theme.of(context).textTheme.headlineSmall,
          ),
        ),
        const SizedBox(height: 8),
        Text(context.tr(timeUp ? 'demo.doneTime' : 'demo.doneBody'), textAlign: TextAlign.center),
        const SizedBox(height: 16),
        InfoCard(
          title: context.tr('demo.after'),
          lines: [
            IconLine(Icons.lock_outline, context.tr('demo.after1')),
            IconLine(Icons.assignment_turned_in_outlined, context.tr('demo.after2')),
            IconLine(Icons.info_outline, context.tr('demo.after3')),
          ],
        ),
        const SizedBox(height: 16),
        FilledButton(
          onPressed: () => context.go('/student'),
          child: Text(context.tr('common.backToDashboard')),
        ),
        const SizedBox(height: 8),
        OutlinedButton(onPressed: onAgain, child: Text(context.tr('demo.again'))),
      ],
    ),
  );
}
