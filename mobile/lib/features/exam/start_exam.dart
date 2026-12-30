import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../student/exam.dart';
import '../student/exams.dart';
import 'attempt.dart';
import 'exam_clock.dart';
import 'exam_controller.dart';

/// Asks, starts the attempt on the server and opens it (US-74). The server
/// returns the same attempt when it is asked twice.
class StartButton extends ConsumerStatefulWidget {
  const StartButton({super.key, required this.exam, required this.student, required this.enabled});
  final StudentExam exam;
  final Student student;
  final bool enabled;

  @override
  ConsumerState<StartButton> createState() => _StartButtonState();
}

class _StartButtonState extends ConsumerState<StartButton> {
  bool _busy = false;

  Future<void> _start() async {
    if (_busy) return;
    final exam = widget.exam;
    final messenger = ScaffoldMessenger.of(context);
    final confirmed = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(context.tr('student.startExam', {'title': exam.title})),
        scrollable: true,
        content: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          spacing: 12,
          children: [
            Text(context.tr('app.startTime', {'n': '${exam.durationMinutes}'})),
            // US-106: a practice test has no attempt limit.
            if (!exam.practice)
              Text(
                context.tr('app.startAttempt', {
                  'n': '${exam.attempts.length + 1}',
                  'total': '${exam.attemptLimit}',
                }),
              ),
            Text(context.tr('app.recorded')),
            if (exam.aiMarking) Text(context.tr('student.aiMarkingNotice')),
          ],
        ),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(context.tr('app.cancel'))),
          FilledButton(
            onPressed: () => Navigator.pop(context, true),
            child: Text(context.tr('student.start')),
          ),
        ],
      ),
    );
    if (!(confirmed ?? false) || !mounted || _busy) return;
    setState(() => _busy = true);
    try {
      final attempt = Attempt.parse(
        await ref.read(sessionApiProvider).post('/exams/${exam.id}/attempts/start'),
      );
      if (!mounted) return;
      ref.read(startedAttemptProvider)[attempt.id] = (
        attempt: attempt,
        at: ref.read(examClockProvider).running,
      );
      context.go('/student/attempts/${attempt.id}');
    } on SessionEnded {
      /* the sign-in screen is open */
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
      if (mounted && !e.isTemporary) ref.invalidate(examsProvider(widget.student));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) => FilledButton(
    onPressed: widget.enabled && !_busy ? _start : null,
    child: Text(
      context.tr(
        !widget.exam.practice
            ? 'student.start'
            : widget.exam.finished.isEmpty
            ? 'student.startPractice'
            : 'student.practiceAgain',
      ),
      semanticsLabel: context.tr('student.startExam', {'title': widget.exam.title}),
    ),
  );
}
