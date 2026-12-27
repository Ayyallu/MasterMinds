import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../student/user_store.dart';

final leaveLogProvider = Provider<LeaveLog>(LeaveLog.new);

/// Records that a student left the app during an exam for 3 seconds or more
/// (US-77). It is for the college to look at and changes no marks. The API's
/// only kind is `left_tab`. Entries wait on the phone until the server has
/// them; their random id makes sending twice harmless.
class LeaveLog {
  LeaveLog(this._ref);
  final Ref _ref;
  final Set<int> _sending = {};

  static const _shortest = 3, _longest = 86400, _group = 50, _most = 500;

  UserStore get _store => _ref.read(userStoreProvider);

  /// [start] is in the server's time.
  void add(int userId, int attemptId, DateTime start, Duration length) {
    final seconds = (length.inMilliseconds / 1000).round();
    final events = _store.events(userId, attemptId);
    if (seconds < _shortest || events.length >= _most) return;
    final random = Random.secure();
    _store.saveEvents(userId, attemptId, [
      ...events,
      {
        'client_event_id': [for (var i = 0; i < 32; i++) random.nextInt(16).toRadixString(16)].join(),
        'kind': 'left_tab',
        'started_at': start.toUtc().toIso8601String(),
        'duration_seconds': min(seconds, _longest),
      },
    ]);
  }

  Future<void> sendAll(int userId) async {
    for (final id in _store.attemptsWithEvents(userId)) {
      await send(userId, id);
    }
  }

  /// Keeps what could not be sent; the exam and the home screen ask again.
  Future<void> send(int userId, int attemptId) async {
    if (!_sending.add(attemptId)) return;
    try {
      for (
        List<Map<String, Object?>> group;
        (group = _store.events(userId, attemptId).take(_group).toList()).isNotEmpty;
      ) {
        try {
          await _ref
              .read(sessionApiProvider)
              .post('/attempts/$attemptId/integrity-events', body: {'events': group});
        } on SessionEnded {
          return;
        } on ApiException catch (e) {
          if (!const {404, 409, 422}.contains(e.status)) return;
          // The attempt is over, or the server will never take them.
        }
        final sent = {for (final event in group) event['client_event_id']};
        _store.saveEvents(userId, attemptId, [
          for (final event in _store.events(userId, attemptId))
            if (!sent.contains(event['client_event_id'])) event,
        ]);
      }
    } finally {
      _sending.remove(attemptId);
    }
  }
}
