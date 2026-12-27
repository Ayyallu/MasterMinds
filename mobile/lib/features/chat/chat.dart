import 'dart:async';
import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../student/exam.dart';

/// The student chatbot (US-80), with the rules of the website's page
/// (`frontend/app/student/chat/page.tsx`). Nothing of a chat is stored on the
/// phone: an exam closes old chats, and a stored one could be read offline.

/// What a chat is about: a course's id, or this for the college itself.
const aboutCollege = 0;

typedef ChatTopic = ({int about, String name, bool locked, DateTime? lockedUntil});
typedef Contact = ({String name, String? phone, String? email});

class ChatInfo {
  const ChatInfo({
    required this.enabled,
    required this.topics,
    this.left = 0,
    this.resetsAt,
    this.provider,
    this.contact,
  });

  final bool enabled;
  final List<ChatTopic> topics;
  final int left;
  final DateTime? resetsAt;

  /// The AI company that receives the questions.
  final String? provider;
  final Contact? contact;

  static ChatInfo parse(Object? json) => _read(json, (Map<String, Object?> j) {
    ChatTopic topic(int about, String name, Map<String, Object?> t) =>
        (about: about, name: name, locked: t['locked']! as bool, lockedUntil: _time(t['locked_until']));
    final contact = j['contact'] as Map<String, Object?>?;
    return ChatInfo(
      enabled: j['enabled']! as bool,
      topics: [
        for (final c in (j['courses']! as List<Object?>).cast<Map<String, Object?>>())
          topic(c['id']! as int, '${c['code']} ${c['name']}', c),
        if (j['college'] case final Map<String, Object?> college) topic(aboutCollege, '', college),
      ],
      left: j['questions_left'] as int? ?? 0,
      resetsAt: _time(j['resets_at']),
      provider: j['provider'] as String?,
      contact: contact == null
          ? null
          : (
              name: contact['name']! as String,
              phone: contact['phone'] as String?,
              email: contact['email'] as String?,
            ),
    );
  });
}

typedef ChatThread = ({int id, String? course, String title, DateTime lastUsed, bool corrected});

enum TurnStatus { pending, answered, notFound, distress, declined, personal, failed }

typedef ChatSource = ({String title, String label, DateTime? published});

class ChatTurn {
  const ChatTurn({
    required this.clientId,
    required this.question,
    required this.status,
    this.id,
    this.threadId,
    this.answer = '',
    this.sources = const [],
    this.error,
    this.reported = false,
    this.correction,
  });

  /// The server's id; none before it answered.
  final int? id;

  /// Sending the same id again gives the same answer and counts once.
  final String clientId;
  final int? threadId;
  final String question;
  final TurnStatus status;
  final String answer;
  final List<ChatSource> sources;
  final String? error;
  final bool reported;

  /// What the faculty or the college wrote after a report.
  final String? correction;

  static ChatTurn parse(Object? json) => _read(
    json,
    (Map<String, Object?> j) => ChatTurn(
      clientId: j['client_id']! as String,
      id: j['id'] as int?,
      threadId: j['thread_id'] as int?,
      question: j['question']! as String,
      status: switch (j['status']) {
        'pending' => TurnStatus.pending,
        'answered' => TurnStatus.answered,
        'not_found' => TurnStatus.notFound,
        'distress' => TurnStatus.distress,
        'personal' => TurnStatus.personal,
        'failed' => TurnStatus.failed,
        _ => TurnStatus.declined,
      },
      answer: j['answer'] as String? ?? '',
      sources: [
        for (final s in (j['sources'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
          (title: s['title']! as String, label: s['label']! as String, published: _time(s['published'])),
      ],
      reported: j['report'] != null,
      correction: (j['report'] as Map<String, Object?>?)?['correction'] as String?,
    ),
  );
}

T _read<T>(Object? json, T Function(Map<String, Object?>) parse) {
  try {
    return parse(json! as Map<String, Object?>);
  } on Object {
    throw ApiException(0, tr('app.serverError'));
  }
}

DateTime? _time(Object? value) => value is String ? DateTime.tryParse(value) : null;

/// Whether the college uses the chatbot; the home screen shows nothing
/// without a clear yes.
final chatInfoProvider = FutureProvider.autoDispose.family<ChatInfo, Student>(
  (ref, student) async => ChatInfo.parse(
    await ref
        .read(sessionApiProvider)
        .get('/student/chat', query: {'institution_id': '${student.collegeId}'}),
  ),
);

class ChatState {
  const ChatState({
    this.info,
    this.threads = const [],
    this.about,
    this.threadId,
    this.turns = const [],
    this.busy = false,
    this.error,
  });

  final ChatInfo? info;
  final List<ChatThread> threads;
  final int? about;
  final int? threadId;
  final List<ChatTurn> turns;
  final bool busy;
  final String? error;

  ChatTopic? get topic => info?.topics.where((t) => t.about == about).firstOrNull;
  bool get locked => topic?.locked ?? false;

  ChatState copy({
    ChatInfo? info,
    List<ChatThread>? threads,
    int? about,
    int? Function()? threadId,
    List<ChatTurn>? turns,
    bool? busy,
    String? Function()? error,
  }) => ChatState(
    info: info ?? this.info,
    threads: threads ?? this.threads,
    about: about ?? this.about,
    threadId: threadId == null ? this.threadId : threadId(),
    turns: turns ?? this.turns,
    busy: busy ?? this.busy,
    error: error == null ? this.error : error(),
  );
}

final chatProvider = NotifierProvider.autoDispose.family<ChatController, ChatState, Student>(
  ChatController.new,
);

class ChatController extends Notifier<ChatState> {
  ChatController(this.student);
  final Student student;

  static const longestQuestion = 1000;

  /// The server answers or gives up within 45 seconds.
  static const _patience = Duration(seconds: 60);

  SessionApi get _api => ref.read(sessionApiProvider);

  @override
  ChatState build() {
    // An exam may start while the page is open.
    final timer = Timer.periodic(const Duration(minutes: 1), (_) => check());
    ref.onDispose(timer.cancel);
    unawaited(Future.microtask(load));
    return const ChatState();
  }

  void _set(ChatState next) {
    if (ref.mounted) state = next;
  }

  Future<void> load() async {
    _set(state.copy(error: () => null));
    try {
      await _refresh();
    } on SessionEnded {
      /* the sign-in screen is open */
    } on ApiException catch (e) {
      _set(state.copy(error: () => e.message));
    }
  }

  /// Back in the app, or a minute later: is it still open, and is there an
  /// answer to what was asked before?
  Future<void> check() async {
    try {
      await _refresh();
      final waiting = !state.busy && state.turns.any((t) => t.status == TurnStatus.pending);
      if (state.threadId case final id? when waiting) await _open(id);
    } on ApiException {
      /* asked again soon */
    }
  }

  Future<void> _refresh() async {
    final query = {'institution_id': '${student.collegeId}'};
    final info = ChatInfo.parse(await _api.get('/student/chat', query: query));
    final threads = info.enabled ? await _api.get('/student/chat/threads', query: query) : const <Object?>[];
    if (!ref.mounted) return;
    final topics = info.topics;
    final kept = topics.any((t) => t.about == state.about) ? state.about : null;
    state = state.copy(
      info: info,
      threads: _read({
        'threads': threads,
      }, (j) => [for (final t in (j['threads']! as List<Object?>).cast<Map<String, Object?>>()) _thread(t)]),
      about: kept ?? (topics.where((t) => !t.locked).firstOrNull ?? topics.firstOrNull)?.about,
    );
    // Locked or turned off: old answers go from the screen too.
    if (state.locked || topics.isEmpty || (kept == null && state.turns.isNotEmpty)) {
      state = state.copy(threadId: () => null, turns: const []);
    }
  }

  static ChatThread _thread(Map<String, Object?> t) => (
    id: t['id']! as int,
    course: t['course_code'] as String?,
    title: t['title']! as String,
    lastUsed: _time(t['last_activity_at'])!,
    corrected: t['corrected'] == true,
  );

  void startNew(int about) {
    if (state.busy) return;
    state = state.copy(about: about, threadId: () => null, turns: const [], error: () => null);
  }

  Future<void> open(ChatThread thread) async {
    if (state.busy) return;
    state = state.copy(busy: true, error: () => null);
    try {
      await _open(thread.id);
    } on SessionEnded {
      return;
    } on ApiException catch (e) {
      _set(state.copy(error: () => e.message));
      unawaited(check());
    } finally {
      if (ref.mounted) state = state.copy(busy: false);
    }
  }

  Future<void> _open(int id) async {
    final json = await _api.get('/student/chat/threads/$id');
    final (about, turns) = _read(
      json,
      (j) => (
        j['course_id'] as int? ?? aboutCollege,
        [for (final t in j['turns']! as List<Object?>) ChatTurn.parse(t)],
      ),
    );
    _set(state.copy(about: about, threadId: () => id, turns: turns));
  }

  /// Null when it was sent, else why not.
  Future<String?> report(ChatTurn turn, String reason) async {
    try {
      final saved = ChatTurn.parse(
        await _api.post('/student/chat/turns/${turn.id}/report', body: {'reason': reason}),
      );
      _set(state.copy(turns: [for (final t in state.turns) t.id == saved.id ? saved : t]));
      return null;
    } on SessionEnded {
      return null;
    } on ApiException catch (e) {
      // An exam has started, or an earlier try did arrive.
      if (e.status == 409) unawaited(_reload());
      return e.message;
    }
  }

  Future<void> _reload() async {
    await check();
    try {
      if (state.threadId case final id? when ref.mounted) await _open(id);
    } on ApiException {
      /* asked again soon */
    }
  }

  /// Works during an exam too. Today's count stays as it is.
  Future<void> delete(ChatThread thread) async {
    if (state.busy) return;
    state = state.copy(busy: true, error: () => null);
    try {
      await _api.send('DELETE', '/student/chat/threads/${thread.id}');
      _gone(thread.id);
    } on SessionEnded {
      return;
    } on ApiException catch (e) {
      // 404: an earlier try did arrive.
      e.status == 404 ? _gone(thread.id) : _set(state.copy(error: () => e.message));
    } finally {
      if (ref.mounted) {
        state = state.copy(busy: false);
        unawaited(check());
      }
    }
  }

  void _gone(int id) {
    if (!ref.mounted) return;
    state = state.copy(threads: [...state.threads.where((t) => t.id != id)]);
    if (state.threadId == id) state = state.copy(threadId: () => null, turns: const []);
  }

  /// Returns the text when the question was refused, to put it back in the
  /// box.
  Future<String?> ask(String question) {
    final random = Random.secure();
    return _send(question, [for (var i = 0; i < 32; i++) random.nextInt(16).toRadixString(16)].join());
  }

  /// With the same id, so that there is one answer and one count.
  Future<void> retry(ChatTurn turn) => _send(turn.question, turn.clientId);

  Future<String?> _send(String question, String clientId) async {
    if (state.busy || state.locked || state.about == null) return question;
    void put(ChatTurn? turn) =>
        _set(state.copy(turns: [...state.turns.where((t) => t.clientId != clientId), ?turn]));
    ChatTurn mine(TurnStatus status, [String? error]) =>
        ChatTurn(clientId: clientId, question: question, status: status, error: error);

    state = state.copy(busy: true, error: () => null);
    put(mine(TurnStatus.pending));
    try {
      final turn = ChatTurn.parse(
        await _api.send(
          'POST',
          '/student/chat/ask',
          body: {
            'institution_id': student.collegeId,
            'course_id': state.about == aboutCollege ? null : state.about,
            'thread_id': state.threadId,
            'client_id': clientId,
            'question': question,
          },
          timeout: _patience,
        ),
      );
      _set(state.copy(threadId: () => turn.threadId));
      put(turn);
      return null;
    } on SessionEnded {
      return question;
    } on ApiException catch (e) {
      // It may have reached the server, or may work the next time.
      if (e.isNetwork || e.status >= 500 || e.status == 409) {
        put(mine(TurnStatus.failed, e.message));
        return null;
      }
      put(null);
      _set(state.copy(error: () => e.message));
      return question;
    } finally {
      if (ref.mounted) {
        state = state.copy(busy: false);
        unawaited(check());
      }
    }
  }
}
