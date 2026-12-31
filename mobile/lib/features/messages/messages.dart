import 'dart:async';
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/preferences.dart';
import '../../core/storage.dart';
import '../../core/strings.dart';
import '../auth/session.dart' show sessionApiProvider, settingsProvider;
import '../student/phone_reminders.dart' show isPhoneError;
import '../student/reminders.dart';
import 'phone_messages.dart';

final phoneMessagesProvider = Provider<PhoneMessages>((_) => FirebasePhoneMessages());

/// What the server can tell about; its names for them.
enum MessageKind { exams, results, approvals }

typedef MessagesState = ({Set<MessageKind> kinds, bool blocked, bool busy});

final messagesProvider = NotifierProvider<Messages, MessagesState>(Messages.new);

/// Messages on this phone (US-104). Off until chosen, and one person's: the
/// choice is kept when they sign out, the messages stop.
class Messages extends Notifier<MessagesState> {
  static const _none = (kinds: <MessageKind>{}, blocked: false, busy: false);

  PhoneMessages get _phone => ref.read(phoneMessagesProvider);
  LocalSettings get _settings => ref.read(settingsProvider);
  Reminders get _reminders => ref.read(remindersProvider.notifier);

  int? _userId;
  Future<void> _last = Future.value();

  /// Set while an exam is open: messages wait until it is closed.
  bool _quiet = false;
  final List<ShownMessage> _waiting = [];

  bool get available => _phone.available;

  @override
  MessagesState build() {
    if (_phone.available) {
      _reminders.onMessage = tapped;
      unawaited(_do(() => _phone.start(onOpened: _opened, onArrived: _arrived)));
      // The server writes them in the language of the app.
      ref.listen(languageProvider.select((language) => language.code), (_, _) {
        if (_userId case final userId? when state.kinds.isNotEmpty) unawaited(signedIn(userId));
      });
    }
    return _none;
  }

  /// One step after the other, like the reminders.
  Future<void> _do(Future<void> Function() step) {
    final done = _last.then((_) => step());
    _last = done.catchError((_) {});
    return _last;
  }

  // What is kept on the phone: who chose what, and under which id the server
  // may still know this phone.
  ({int? user, Set<MessageKind> kinds, String? device}) get _saved {
    try {
      final json = jsonDecode(_settings.messages ?? '{}') as Map<String, Object?>;
      final names = (json['kinds'] as List?) ?? const [];
      return (
        user: json['user'] as int?,
        kinds: {
          for (final kind in MessageKind.values)
            if (names.contains(kind.name)) kind,
        },
        device: json['device'] as String?,
      );
    } on Object {
      return (user: null, kinds: const {}, device: null); // written by another version
    }
  }

  Future<void> _save(int? user, Set<MessageKind> kinds, String? device) => _settings.setMessages(
    jsonEncode({
      'user': user,
      'kinds': [for (final kind in kinds) kind.name],
      'device': device,
    }),
  );

  Future<void> _tell(String device, Set<MessageKind> kinds) => ref
      .read(sessionApiProvider)
      .put(
        '/auth/me/push-device',
        body: {
          'device_id': device,
          'kinds': [for (final kind in kinds) kind.name],
          'language': currentLanguage,
        },
      );

  /// Also after a new password, which ends the messages on the server.
  Future<void> signedIn(int userId) {
    _userId = userId;
    if (!available) return Future.value();
    return _do(() async {
      if (_userId != userId) return;
      final saved = _saved;
      if (saved.user == userId && saved.kinds.isNotEmpty) {
        final blocked = !await ref.read(phoneRemindersProvider).allowed();
        state = (kinds: saved.kinds, blocked: blocked, busy: false);
        final device = await _phone.register();
        await _tell(device, saved.kinds);
        if (_userId == userId) await _save(userId, saved.kinds, device);
        return;
      }
      state = _none;
      // The session of whoever had this phone before may have ended by itself.
      if (saved.device case final device?) {
        await _tell(device, const {});
        await _phone.unregister();
        await _save(saved.user, saved.kinds, null);
      }
    });
  }

  /// The id to name when signing out, so that the server forgets the phone.
  String? signedOut() {
    _userId = null;
    _waiting.clear();
    if (!available) return null;
    final device = _saved.device;
    unawaited(
      _do(() async {
        state = _none;
        final saved = _saved;
        if (saved.device == null) return;
        await _phone.unregister();
        await _save(saved.user, saved.kinds, null);
      }),
    );
    return device;
  }

  /// The user is back in the app, maybe from the phone's settings.
  Future<void> check() => _do(() async {
    if (state.kinds.isEmpty) return;
    final blocked = !await ref.read(phoneRemindersProvider).allowed();
    state = (kinds: state.kinds, blocked: blocked, busy: state.busy);
  });

  /// Returns what went wrong, or null. The first choice asks for permission.
  Future<String?> choose(MessageKind kind, {required bool on}) async {
    final userId = _userId;
    if (userId == null || state.busy) return null;
    final before = state;
    final kinds = {...before.kinds.where((k) => k != kind), if (on) kind};
    String? problem;
    state = (kinds: kinds, blocked: before.blocked, busy: true);
    await _do(() async {
      if (_userId != userId) return;
      try {
        final phone = ref.read(phoneRemindersProvider);
        final blocked = kinds.isNotEmpty && !(on ? await phone.askPermission() : await phone.allowed());
        final device = kinds.isEmpty ? _saved.device : await _phone.register();
        if (device != null) await _tell(device, kinds);
        if (kinds.isEmpty) await _phone.unregister();
        if (_userId != userId) return;
        await _save(userId, kinds, kinds.isEmpty ? null : device);
        state = (kinds: kinds, blocked: blocked, busy: false);
      } on ApiException catch (e) {
        problem = e.message;
      } on Exception {
        problem = tr('app.messagesFailed'); // Firebase or the phone
      }
      if (problem != null && _userId == userId) state = before;
    });
    return problem;
  }

  void _opened(MessageData data) {
    int? id(String key) => int.tryParse('${data[key]}');
    if ((id('user'), id('college')) case (final user?, final college?)) {
      _reminders.open((
        userId: user,
        collegeId: college,
        page: switch (data['kind']) {
          'results_published' when id('attempt') != null => '/student/results/${id('attempt')}',
          'certificate_withdrawn' => '/student/certificates',
          'exam_waiting' || 'exam_decision' when id('exam') != null => '/staff/exams/${id('exam')}',
          _ => '/student',
        },
      ));
    }
  }

  void _arrived(ShownMessage message) {
    if (_userId == null || '${message.data['user']}' != '$_userId') return;
    if (_quiet) {
      _waiting.add(message);
    } else {
      unawaited(_show(message));
    }
  }

  Future<void> _show(ShownMessage message) async {
    try {
      await ref
          .read(phoneRemindersProvider)
          .show(title: message.title, body: message.body, payload: jsonEncode(message.data));
    } on Object catch (e) {
      if (!isPhoneError(e)) rethrow;
    }
  }

  /// The server sends nothing during an exam, but a message may already be on
  /// its way when it starts.
  void quiet(bool on) {
    if (on == _quiet) return;
    _quiet = on;
    if (on) return;
    _waiting
      ..forEach((message) => unawaited(_show(message)))
      ..clear();
  }

  /// A message that [_show] put on the screen was tapped.
  void tapped(String payload) {
    try {
      _opened(jsonDecode(payload) as MessageData);
    } on Object {
      /* written by another version */
    }
  }
}
