import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/storage.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../auth/session.dart' show settingsProvider;
import 'exam.dart';
import 'phone_reminders.dart';

final phoneRemindersProvider = Provider<PhoneReminders>((_) => LocalPhoneReminders());

enum RemindersState {
  off,

  /// Chosen, but the phone does not let the app show notifications.
  blocked,

  /// On, but the phone may show them late.
  late,
  on;

  bool get isChosen => this != off;
}

/// Where a tapped notification leads, and for whom.
typedef Opened = ({int userId, int collegeId, String page});

final clockProvider = Provider<DateTime Function()>((_) => DateTime.now);

final remindersProvider = NotifierProvider<Reminders, RemindersState>(Reminders.new);

/// Reminders before an exam (US-79). The phone plans them from the exam list,
/// so a change is known only after the list was loaded again.
class Reminders extends Notifier<RemindersState> {
  static const before = [Duration(hours: 24), Duration(minutes: 15)];

  /// iOS keeps 64 at most.
  static const _most = 60;

  PhoneReminders get _phone => ref.read(phoneRemindersProvider);
  LocalSettings get _settings => ref.read(settingsProvider);

  int? _userId;
  List<StudentExam> _exams = const [];
  Future<void> _last = Future.value();

  /// The reminder or message that was tapped, until the app has opened its
  /// page.
  Opened? opened;

  /// Set by the app: called when there is something in [opened].
  void Function()? onOpened;

  /// Set by the messages (US-104): they are shown like reminders.
  void Function(String payload)? onMessage;

  @override
  RemindersState build() {
    unawaited(_do(() => _phone.start(_tapped)));
    return RemindersState.off;
  }

  /// One step after the other: a list that arrives while signing out must not
  /// plan anything after the reminders were removed.
  Future<void> _do(Future<void> Function() step) {
    final done = _last.then((_) async {
      try {
        await step();
      } on Object catch (e) {
        if (!isPhoneError(e)) rethrow;
      }
    });
    _last = done.catchError((_) {}); // the next step still runs
    return done;
  }

  void _tapped(String payload) {
    final ids = payload.split(':').map(int.tryParse).nonNulls.toList();
    if (ids.length != 2 || payload.startsWith('{')) {
      onMessage?.call(payload);
      return;
    }
    open((userId: ids[0], collegeId: ids[1], page: '/student'));
  }

  void open(Opened tapped) {
    opened = tapped;
    onOpened?.call();
  }

  bool get _chosen => _userId != null && _settings.remindersFor == _userId;

  /// Reminders belong to one person: somebody else's are removed.
  Future<void> signedIn(int userId) {
    if (_userId != userId) _exams = const [];
    _userId = userId;
    return _do(() async {
      if (_chosen) return _check();
      state = RemindersState.off;
      await _phone.cancelAll();
    });
  }

  /// The choice stays for when the same person signs in again.
  Future<void> signedOut() {
    _userId = null;
    _exams = const [];
    return _do(() async {
      state = RemindersState.off;
      await _phone.cancelAll();
    });
  }

  /// The user is back in the app, maybe from the phone's settings.
  Future<void> check() => _do(() async {
    final userId = _userId;
    if (userId == null || !_chosen) return;
    final before = state;
    await _check();
    if (state != before) await _plan(userId);
  });

  Future<void> _check() async {
    state = !await _phone.allowed()
        ? RemindersState.blocked
        : await _phone.onTime()
        ? RemindersState.on
        : RemindersState.late;
  }

  /// The only place that asks for permission.
  Future<void> turnOn() => _do(() async {
    final userId = _userId;
    if (userId == null) return;
    await _settings.setRemindersFor(userId);
    await _phone.askPermission();
    if (_userId != userId) return;
    await _check();
    await _plan(userId);
  });

  Future<void> turnOff() => _do(() async {
    await _settings.setRemindersFor(null);
    state = RemindersState.off;
    await _phone.cancelAll();
  });

  Future<void> openSettings() => _do(_phone.openSettings);
  Future<void> askOnTime() => _do(_phone.askOnTime);

  /// Makes the phone's reminders fit [exams], the student's exams in all
  /// colleges.
  Future<void> plan(int userId, List<StudentExam> exams) => _do(() async {
    if (_userId != userId) return;
    _exams = exams;
    if (!_chosen) return;
    await _check();
    await _plan(userId);
  });

  Future<void> _plan(int userId) async {
    if (state == RemindersState.blocked) return;
    final now = ref.read(clockProvider)();
    final wanted = [
      for (final exam in _exams)
        if (exam.startAt case final start? when exam.status == 'scheduled')
          for (final (i, early) in before.indexed)
            if (start.subtract(early) case final at when at.isAfter(now))
              (id: exam.id * before.length + i, at: at, start: start, exam: exam),
    ]..sort((a, b) => a.at.compareTo(b.at));
    final next = wanted.take(_most).toList();
    final ids = {for (final reminder in next) reminder.id};
    for (final id in await _phone.planned()) {
      if (!ids.contains(id)) await _phone.cancel(id);
    }
    for (final (:id, :at, :start, :exam) in next) {
      if (_userId != userId) return; // signed out meanwhile
      await _phone.plan(
        id: id,
        at: at,
        title: exam.title,
        body: tr('app.reminderBody', {'when': showTimeIn(currentLanguage, start)}),
        payload: '$userId:${exam.collegeId}',
        onTime: state == RemindersState.on,
      );
    }
  }
}
