import 'dart:async';
import 'dart:math';

import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show KeepAliveLink;

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../student/exam.dart';
import '../student/exams.dart';
import '../student/user_store.dart';
import 'attempt.dart';
import 'demo.dart';
import 'exam_clock.dart';
import 'leave_log.dart';

enum SaveStatus { saved, saving, waiting, failed }

typedef ExamKey = ({Student student, int attemptId});

/// The attempt that the server has just started, with the moment it arrived,
/// so that opening it needs no second request.
final startedAttemptProvider = Provider<Map<int, ({Attempt attempt, Duration at})>>((ref) => {});

class ExamState {
  const ExamState({
    this.attempt,
    this.loadError,
    this.answers = const {},
    this.flags = const {},
    this.refused = const {},
    this.save = SaveStatus.saved,
    this.waiting = 0,
    this.message,
    this.submitting = false,
    this.timeUp = false,
    this.warning,
    this.late = 0,
  });

  /// Null while loading, or with [loadError] when it could not be loaded.
  final Attempt? attempt;
  final String? loadError;
  final Map<int, Answer> answers;

  /// A personal reminder, on this phone only.
  final Set<int> flags;

  /// Answers the server refused, with its reason.
  final Map<int, String> refused;
  final SaveStatus save;

  /// Answers that the server does not have yet.
  final int waiting;
  final String? message;
  final bool submitting;

  /// The deadline has passed: nothing can be changed any more.
  final bool timeUp;

  /// Minutes left, shown for a moment at 5 and at 1.
  final int? warning;

  /// After the end: answers that did not reach the server in time.
  final int late;

  bool get canEdit => (attempt?.isOpen ?? false) && !submitting && !timeUp;
  int get answered => attempt!.questions.where((q) => !(answers[q.id]?.isEmpty ?? true)).length;

  ExamState copy({
    Map<int, Answer>? answers,
    Set<int>? flags,
    Map<int, String>? refused,
    SaveStatus? save,
    int? waiting,
    String? Function()? message,
    bool? submitting,
    bool? timeUp,
    int? Function()? warning,
  }) => ExamState(
    attempt: attempt,
    loadError: loadError,
    answers: answers ?? this.answers,
    flags: flags ?? this.flags,
    refused: refused ?? this.refused,
    save: save ?? this.save,
    waiting: waiting ?? this.waiting,
    message: message == null ? this.message : message(),
    submitting: submitting ?? this.submitting,
    timeUp: timeUp ?? this.timeUp,
    warning: warning == null ? this.warning : warning(),
    late: late,
  );
}

final examProvider = NotifierProvider.autoDispose.family<ExamController, ExamState, ExamKey>(
  (key) => key.attemptId == demoAttemptId ? DemoController(key) : ExamController(key),
);

/// One attempt (US-74 to US-76): keeps every answer on the phone at once,
/// sends it, repeats what failed, and follows the server's clock. The rules
/// are those of the website (`frontend/lib/answerQueue.ts`).
class ExamController extends Notifier<ExamState> {
  ExamController(this.key);
  final ExamKey key;

  static const _typingPause = Duration(milliseconds: 450);
  static const _syncRetry = Duration(seconds: 5);
  static const _signalEvery = Duration(seconds: 30);

  /// Changes every second; only the timer listens to it.
  final secondsLeft = ValueNotifier<int>(0);

  /// The server's copy of each answer, as far as this phone knows.
  final Map<int, Answer> _sent = {};
  Future<bool>? _sending;
  Timer? _sendTimer, _syncTimer, _ticker, _warningTimer, _signalTimer;
  int _failures = 0, _submitFailures = 0, _syncId = 0;

  Duration _left = Duration.zero, _leftAt = Duration.zero, _submitNotBefore = Duration.zero;

  /// False when the time left comes from this phone and may be wrong.
  bool _clockSure = false;

  /// Opened without the server: its answers are not known.
  bool _fromCopy = false;
  bool _ended = false;
  ({Duration running, DateTime now, DateTime? serverTime})? _hidden;
  late KeepAliveLink _alive;

  int get _userId => key.student.userId;
  int get _id => key.attemptId;
  SessionApi get _api => ref.read(sessionApiProvider);
  UserStore get _store => ref.read(userStoreProvider);
  ExamClock get _clock => ref.read(examClockProvider);
  LeaveLog get _leaves => ref.read(leaveLogProvider);

  @override
  ExamState build() {
    // Goes on sending while the student looks at another page.
    _alive = ref.keepAlive();
    ref.listen(sessionProvider, (_, session) {
      if (session is! SignedInStudent || session.me.id != _userId) _alive.close();
    });
    final lifecycle = AppLifecycleListener(onHide: _onHide, onShow: _onShow);
    ref.onDispose(() {
      lifecycle.dispose();
      for (final timer in [_sendTimer, _syncTimer, _ticker, _warningTimer, _signalTimer]) {
        timer?.cancel();
      }
      secondsLeft.dispose();
    });
    unawaited(Future.microtask(load));
    return const ExamState();
  }

  Future<void> load() async {
    final started = ref.read(startedAttemptProvider).remove(_id);
    if (started != null) return _open(started.attempt, at: started.at);
    state = const ExamState();
    try {
      final attempt = Attempt.parse(await _api.get('/attempts/$_id'));
      if (!ref.mounted) return;
      attempt.isOpen ? _open(attempt) : _end(attempt);
    } on SessionEnded {
      /* the sign-in screen is open */
    } on ApiException catch (e) {
      if (!ref.mounted) return;
      final copy = e.isTemporary ? _store.attempt(_userId, _id) : null;
      if (copy == null) {
        state = ExamState(loadError: e.message);
        return;
      }
      _open(copy, fromCopy: true);
    }
  }

  void _open(Attempt attempt, {Duration? at, bool fromCopy = false}) {
    final saved = _store.answers(_userId, _id);
    final ids = {for (final q in attempt.questions) q.id};
    _fromCopy = fromCopy;
    _sent
      ..clear()
      ..addAll({for (final q in attempt.questions) q.id: ?q.answer});
    if (fromCopy && saved != null) {
      _sent.addAll({
        for (final MapEntry(:key, :value) in saved.answers.entries)
          if (!saved.unsent.contains(key)) key: value,
      });
    }
    state = ExamState(
      attempt: attempt,
      answers: {
        ..._sent,
        // Answers that never reached the server win over its copy.
        if (saved != null)
          for (final id in saved.unsent)
            if (ids.contains(id) && saved.answers[id] != null) id: saved.answers[id]!,
      },
      flags: {...?saved?.flags}.intersection(ids),
    );
    if (fromCopy) {
      final passed = _clock.now.difference(_store.attemptSavedAt(_userId, _id) ?? _clock.now);
      _setTime(
        Duration(seconds: attempt.secondsLeft) - (passed.isNegative ? Duration.zero : passed),
        sure: false,
      );
      _scheduleSync();
    } else {
      _setTime(Duration(seconds: attempt.secondsLeft), sure: true, at: at);
      _store.saveAttempt(_userId, attempt, _clock.now);
      unawaited(_leaves.send(_userId, _id));
    }
    _remember();
    _ticker ??= Timer.periodic(const Duration(seconds: 1), (_) => _tick());
    // A whole class starts in the same minute, so the first signals are spread.
    _signalTimer ??= Timer(Duration(milliseconds: Random().nextInt(5000)), _signal);
    unawaited(_send());
  }

  // ---------------------------------------------------------------- answers

  void answer(int questionId, Answer answer) {
    if (!state.canEdit) return;
    state = state.copy(
      answers: {...state.answers, questionId: answer},
      refused: {...state.refused}..remove(questionId),
      message: () => null,
    );
    _remember();
    if (_ready().isEmpty) return;
    if (state.save != SaveStatus.waiting) state = state.copy(save: SaveStatus.saving);
    _sendTimer?.cancel();
    _sendTimer = Timer(_typingPause, _send);
  }

  void flag(int questionId) {
    final flags = {...state.flags};
    if (!flags.remove(questionId)) flags.add(questionId);
    state = state.copy(flags: flags);
    _remember();
  }

  /// Answers that differ from the server's copy.
  Iterable<int> get _unsent => state.answers.entries.where((e) => _sent[e.key] != e.value).map((e) => e.key);

  /// Those that can be sent: complete and not refused before.
  List<int> _ready() => [
    for (final id in _unsent)
      if (state.answers[id]!.isComplete && !state.refused.containsKey(id)) id,
  ];

  /// Writes to the phone at once, before anything is sent.
  void _remember() {
    final unsent = _unsent.toSet();
    _store.saveAnswers(_userId, _id, (answers: state.answers, unsent: unsent, flags: state.flags));
    state = state.copy(waiting: unsent.length);
  }

  /// Sends everything that waits; true when nothing is left to send. There is
  /// never more than one at a time.
  Future<bool> _send() => _sending ??= _sendAll().whenComplete(() => _sending = null);

  Future<bool> _sendAll() async {
    _sendTimer?.cancel();
    try {
      for (List<int> ids; (ids = _ready()).isNotEmpty;) {
        for (final id in ids) {
          state = state.copy(save: SaveStatus.saving);
          final answer = state.answers[id]!;
          try {
            await _api.send('PUT', '/attempts/$_id/answers/$id', body: answer.toJson());
            if (!ref.mounted || _ended) return false;
            _sent[id] = answer;
          } on ApiException catch (e) {
            // One refused answer must not hold up the others.
            if (e.status != 400 && e.status != 422 || !ref.mounted) rethrow;
            if (state.answers[id] == answer) {
              state = state.copy(refused: {...state.refused, id: e.message});
            }
          }
          _remember();
        }
      }
      _failures = 0;
      state = state.copy(save: state.refused.isEmpty ? SaveStatus.saved : SaveStatus.failed);
      return true;
    } on SessionEnded {
      return false; // kept for the next sign-in
    } on ApiException catch (e) {
      if (!ref.mounted || _ended) return false;
      if (e.isTemporary) {
        state = state.copy(save: SaveStatus.waiting);
        _sendTimer = Timer(_backoff(++_failures), _send);
      } else if (e.status == 409) {
        await load(); // the server has closed the attempt
      } else {
        state = state.copy(save: SaveStatus.failed, message: () => e.message);
      }
      return false;
    }
  }

  /// 1, 2, 4, 8 and then 15 seconds.
  static Duration _backoff(int failures) => Duration(seconds: min(15, 1 << min(failures - 1, 4)));

  // ------------------------------------------------------------------- time

  Duration get _timeLeft => _left - (_clock.running - _leftAt);

  void _setTime(Duration left, {required bool sure, Duration? at}) {
    _left = left;
    _leftAt = at ?? _clock.running;
    _clockSure = sure;
    if (state.timeUp && _timeLeft > Duration.zero) state = state.copy(timeUp: false);
    secondsLeft.value = _seconds;
  }

  int get _seconds => max(0, (_timeLeft.inMilliseconds / 1000).ceil());

  void _tick() {
    if (_ended) return;
    final before = secondsLeft.value;
    final seconds = secondsLeft.value = _seconds;
    for (final minutes in const [1, 5]) {
      if (before > minutes * 60 && seconds <= minutes * 60 && seconds > 0) {
        state = state.copy(warning: () => minutes);
        _warningTimer?.cancel();
        _warningTimer = Timer(const Duration(seconds: 10), () => state = state.copy(warning: () => null));
        break;
      }
    }
    if (seconds > 0) return;
    // A phone clock that may be wrong must not end the exam.
    if (_clockSure && !state.timeUp) state = state.copy(timeUp: true);
    if (_clock.running >= _submitNotBefore) unawaited(submit(automatic: true));
  }

  /// Asks the server for the time left; false when it did not answer.
  Future<bool> _sync() async {
    _syncTimer?.cancel();
    final id = ++_syncId; // only the newest request counts
    try {
      final attempt = Attempt.parse(await _api.get('/attempts/$_id'));
      if (!ref.mounted || _ended || id != _syncId) return false;
      if (!attempt.isOpen) {
        _end(attempt);
      } else if (_fromCopy) {
        _open(attempt);
      } else {
        // Its answers can be older than those sent in the meantime.
        _setTime(Duration(seconds: attempt.secondsLeft), sure: true);
        unawaited(_leaves.send(_userId, _id));
      }
      return true;
    } on SessionEnded {
      return false;
    } on ApiException catch (e) {
      if (ref.mounted && !_ended && id == _syncId && e.isTemporary) _scheduleSync();
      return false;
    }
  }

  /// US-112: tells the staff's live view that this phone is connected. A
  /// failed one is not repeated; the next follows soon.
  Future<void> _signal() async {
    try {
      await _api.post('/attempts/$_id/signal');
    } on SessionEnded {
      return;
    } on ApiException {
      // Offline, or the attempt has ended.
    }
    if (ref.mounted && !_ended) _signalTimer = Timer(_signalEvery, _signal);
  }

  void _scheduleSync() {
    _syncTimer?.cancel();
    _syncTimer = Timer(_syncRetry, _sync);
  }

  void _onHide() {
    if (!(state.attempt?.isOpen ?? false)) return;
    _hidden = (
      running: _clock.running,
      now: _clock.now,
      serverTime: state.attempt!.deadline?.subtract(_timeLeft),
    );
    unawaited(_send()); // the system may close the app
  }

  void _onShow() {
    final hidden = _hidden;
    _hidden = null;
    if (hidden == null || _ended) return;
    // Add the time that the running clock missed while the phone slept, so
    // the timer is right at once; then ask the server.
    final ran = _clock.running - hidden.running;
    final slept = _clock.now.difference(hidden.now) - ran;
    if (slept > Duration.zero) _setTime(_timeLeft - slept, sure: _clockSure && slept.inSeconds < 3);
    if (hidden.serverTime case final start?) {
      _leaves.add(_userId, _id, start, slept > Duration.zero ? ran + slept : ran);
    }
    _failures = _submitFailures = 0;
    _submitNotBefore = Duration.zero;
    unawaited(_send());
    unawaited(_sync());
  }

  // ----------------------------------------------------------------- submit

  /// At the deadline ([automatic]) the server keeps what it already has.
  /// Submitting twice is harmless.
  Future<void> submit({bool automatic = false}) async {
    if (state.submitting || _ended || state.attempt == null) return;
    if (!automatic && mustCorrect()) return;
    state = state.copy(submitting: true, message: () => null);
    try {
      if (automatic && !_clockSure) {
        final asked = await _sync();
        if (!ref.mounted || _ended) return;
        if (!asked) return _submitLater();
        if (_timeLeft > Duration.zero) return;
      }
      final allSent = await _send();
      if (!ref.mounted || _ended) return;
      if (!automatic) {
        if (mustCorrect()) return;
        if (!allSent || state.waiting > 0) {
          final n = state.waiting;
          state = state.copy(
            message: () => tr(n == 1 ? 'exam.notYetSavedOne' : 'exam.notYetSaved', {'n': '$n'}),
          );
          return;
        }
      }
      final attempt = Attempt.parse(await _api.post('/attempts/$_id/submit'));
      if (ref.mounted) _end(attempt);
    } on SessionEnded {
      /* the sign-in screen is open; answers are kept */
    } on ApiException catch (e) {
      if (!ref.mounted || _ended) return;
      if (automatic) return _submitLater();
      state = state.copy(message: () => e.message);
    } finally {
      if (ref.mounted && !_ended) state = state.copy(submitting: false);
    }
  }

  /// Half-typed numbers and refused answers would be lost without a word.
  bool mustCorrect() {
    final numbers = [
      for (final (i, q) in state.attempt!.questions.indexed)
        if (!(state.answers[q.id]?.isComplete ?? true) || state.refused.containsKey(q.id)) '${i + 1}',
    ];
    if (numbers.isEmpty) return false;
    state = state.copy(message: () => tr('exam.correctFirst', {'questions': numbers.join(', ')}));
    return true;
  }

  /// Half to one and a half times the pause: a whole class reaches the
  /// deadline in the same second.
  void _submitLater() =>
      _submitNotBefore = _clock.running + _backoff(++_submitFailures) * (0.5 + Random().nextDouble());

  void _end(Attempt attempt) {
    if (_ended) return;
    final saved = _store.answers(_userId, _id);
    final late = state.attempt != null ? _ready().length : saved?.unsent.length ?? 0;
    _ended = true;
    for (final timer in [_sendTimer, _syncTimer, _ticker, _warningTimer, _signalTimer]) {
      timer?.cancel();
    }
    _store.removeAttempt(_userId, _id);
    unawaited(_leaves.send(_userId, _id));
    state = ExamState(attempt: attempt, late: late);
    ref.invalidate(examsProvider(key.student));
    _alive.close();
  }
}
