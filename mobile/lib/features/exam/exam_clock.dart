import 'package:flutter_riverpod/flutter_riverpod.dart';

/// Two clocks. [running] does not change when the phone's time is changed,
/// but can stand still while the phone sleeps; [now] is the other way round.
class ExamClock {
  const ExamClock();
  static final _watch = Stopwatch()..start();
  Duration get running => _watch.elapsed;
  DateTime get now => DateTime.now();
}

final examClockProvider = Provider<ExamClock>((ref) => const ExamClock());
