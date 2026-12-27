import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/storage.dart';
import '../../core/strings.dart';
import 'auth_repository.dart';
import 'models.dart';
import 'session_api.dart';

final configProvider = Provider<AppConfig>((ref) => throw UnimplementedError('set in main'));
final settingsProvider = Provider<LocalSettings>((ref) => throw UnimplementedError('set in main'));
final tokenStoreProvider = Provider<TokenStore>((ref) => const SecureTokenStore());
final httpClientProvider = Provider<http.Client>((ref) {
  final client = http.Client();
  ref.onDispose(client.close);
  return client;
});
final _apiProvider = Provider<ApiClient>(
  (ref) => ApiClient(ref.watch(configProvider), ref.watch(httpClientProvider)),
);
final authRepositoryProvider = Provider<AuthRepository>((ref) => AuthRepository(ref.watch(_apiProvider)));

/// Every screen of a signed-in user sends its requests through this.
final sessionApiProvider = Provider<SessionApi>(
  (ref) => SessionApi(ref.watch(_apiProvider), ref.watch(tokenStoreProvider)),
);

/// What the signed-in user has on this phone besides the tokens. It is kept
/// when the session ends by itself and deleted when the user signs out.
abstract interface class UserData {
  /// Answers that the server does not have yet.
  Future<int> unsavedAnswers();
  Future<void> delete();
}

class _NoUserData implements UserData {
  const _NoUserData();
  @override
  Future<int> unsavedAnswers() async => 0;
  @override
  Future<void> delete() async {}
}

/// Exam answers are added here by US-75.
final userDataProvider = Provider<UserData>((ref) => const _NoUserData());

sealed class Session {
  const Session();
}

/// The app is finding out whether someone is signed in.
class SessionStarting extends Session {
  const SessionStarting();
}

/// Someone is signed in, but the server could not be reached.
class SessionUnreachable extends Session {
  const SessionUnreachable(this.message);
  final String message;
}

class SignedOut extends Session {
  const SignedOut({this.notice});
  final String? notice;
}

/// The account is fine, but this version has no screens for staff yet.
class UseWebsite extends Session {
  const UseWebsite();
}

/// An administrator reset the password: nothing else works until a new one
/// is chosen.
class NewPasswordNeeded extends Session {
  const NewPasswordNeeded(this.college);
  final ({int id, String code, String name}) college;
}

class SignedInStudent extends Session {
  const SignedInStudent({required this.me, required this.college, this.resumed = false});

  /// The same person whose session had expired: go back to their page.
  final bool resumed;
  final Me me;
  final ({int id, String code, String name}) college;
}

final sessionProvider = NotifierProvider<SessionController, Session>(SessionController.new);

class SessionController extends Notifier<Session> {
  AuthRepository get _auth => ref.read(authRepositoryProvider);
  SessionApi get _api => ref.read(sessionApiProvider);
  LocalSettings get _settings => ref.read(settingsProvider);

  /// Who goes back to their page after signing in or choosing a password.
  int? _returningUserId;

  @override
  Session build() {
    _api.onEnded = _expired;
    _api.onForbidden = () => unawaited(_checkPassword());
    unawaited(Future.microtask(restore));
    return const SessionStarting();
  }

  /// Opens the app where the user left off.
  Future<void> restore() async {
    state = const SessionStarting();
    final store = ref.read(tokenStoreProvider);
    if (await _settings.takeFirstRun()) await store.clear();
    final tokens = await store.read();
    if (tokens == null) {
      state = const SignedOut();
      return;
    }
    _api.open(tokens);
    try {
      await _enter(preferCode: _settings.lastCollege?.code);
    } on SessionEnded {
      /* _expired has opened the sign-in screen */
    } on ApiException catch (e) {
      if (e.isTemporary) {
        state = SessionUnreachable(e.message);
      } else {
        await _api.close();
        state = SignedOut(notice: e.message);
      }
    }
  }

  /// The user is back in the app: try again if the server was out of reach.
  Future<void> appResumed() async {
    if (state is SessionUnreachable) await restore();
  }

  /// Throws an [ApiException] with the message to show.
  Future<void> signIn({required String identifier, required String password, College? college}) async {
    final byEmail = AuthRepository.isEmail(identifier);
    final Tokens tokens;
    try {
      tokens = await _auth.login(identifier: identifier, password: password, college: college);
    } on ApiException catch (e) {
      // The password was right and the account has a second factor: only
      // staff have one, and signing them in comes with US-97.
      if (e.status == 401 && e.message == 'MFA code required') {
        state = const UseWebsite();
        return;
      }
      rethrow;
    }
    if (!byEmail && college != null) await _settings.setLastCollege(college);
    // Kept on the phone only after `_enter` accepted the account.
    _api.open(tokens);
    try {
      await _enter(preferCode: byEmail ? null : college?.code);
    } on ApiException {
      await _api.close(); // do not leave a session nobody can see
      rethrow;
    }
  }

  Future<void> _enter({String? preferCode}) async {
    final me = Me.parse(await _api.get('/auth/me'));
    final college = me.studentCollege(preferCode: preferCode);
    if (college == null) {
      await _api.close();
      state = const UseWebsite();
      return;
    }
    await _api.keep();
    if (me.mustChangePassword) {
      state = NewPasswordNeeded(college);
      return;
    }
    state = SignedInStudent(me: me, college: college, resumed: me.id == _returningUserId);
    _returningUserId = null;
  }

  /// The server ended the session. Answers on this phone are kept: they are
  /// sent when the same student signs in again.
  void _expired() {
    if (state case SignedInStudent(:final me)) _returningUserId = me.id;
    state = SignedOut(notice: tr('login.sessionExpired'));
  }

  Future<void> signOut() async {
    await ref.read(userDataProvider).delete();
    await _api.close();
    _returningUserId = null;
    state = const SignedOut();
  }

  bool _checking = false;

  Future<void> _checkPassword() async {
    final before = state;
    if (_checking || before is! SignedInStudent) return;
    _checking = true;
    try {
      final me = Me.parse(await _api.get('/auth/me'));
      if (me.mustChangePassword && identical(state, before)) {
        _returningUserId = me.id;
        state = NewPasswordNeeded(before.college);
      }
    } on ApiException {
      /* the refused request has shown its own message */
    } finally {
      _checking = false;
    }
  }

  /// Signs out every other device; this phone stays signed in.
  Future<void> changePassword({required String current, required String next}) async {
    await _api.send(
      'POST',
      '/auth/password/change',
      body: {'current_password': current, 'new_password': next},
      keepSession: true,
    );
    if (state case NewPasswordNeeded(:final college)) {
      try {
        await _enter(preferCode: college.code);
      } on SessionEnded {
        /* _expired has opened the sign-in screen */
      } on ApiException catch (e) {
        state = SessionUnreachable(e.message); // changed; opening can be tried again
      }
    }
  }

  void backToSignIn() => state = const SignedOut();
}
