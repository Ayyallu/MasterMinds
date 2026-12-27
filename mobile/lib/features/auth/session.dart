import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/storage.dart';
import '../../core/strings.dart';
import 'auth_repository.dart';
import 'models.dart';

final configProvider = Provider<AppConfig>((ref) => throw UnimplementedError('set in main'));
final settingsProvider = Provider<LocalSettings>((ref) => throw UnimplementedError('set in main'));
final tokenStoreProvider = Provider<TokenStore>((ref) => const SecureTokenStore());
final httpClientProvider = Provider<http.Client>((ref) {
  final client = http.Client();
  ref.onDispose(client.close);
  return client;
});
final authRepositoryProvider = Provider<AuthRepository>(
  (ref) => AuthRepository(ApiClient(ref.watch(configProvider), ref.watch(httpClientProvider))),
);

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

enum WebsiteReason { staff, newPassword }

/// The account is fine, but this version has no screens for it yet.
class UseWebsite extends Session {
  const UseWebsite(this.reason);
  final WebsiteReason reason;
}

class SignedInStudent extends Session {
  const SignedInStudent({required this.me, required this.college});
  final Me me;
  final ({int id, String code, String name}) college;
}

final sessionProvider = NotifierProvider<SessionController, Session>(SessionController.new);

class SessionController extends Notifier<Session> {
  AuthRepository get _auth => ref.read(authRepositoryProvider);
  TokenStore get _tokens => ref.read(tokenStoreProvider);
  LocalSettings get _settings => ref.read(settingsProvider);

  @override
  Session build() {
    unawaited(Future.microtask(restore));
    return const SessionStarting();
  }

  /// Opens the app where the user left off.
  Future<void> restore() async {
    state = const SessionStarting();
    if (await _settings.takeFirstRun()) await _tokens.clear();
    final tokens = await _tokens.read();
    if (tokens == null) {
      state = const SignedOut();
      return;
    }
    try {
      await _enter(tokens, preferCode: _settings.lastCollege?.code);
    } on ApiException catch (e) {
      if (e.isTemporary) {
        state = SessionUnreachable(e.message);
      } else {
        await _end(tokens);
        state = SignedOut(notice: e.status == 401 ? tr('app.sessionEnded') : e.message);
      }
    }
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
        state = const UseWebsite(WebsiteReason.staff);
        return;
      }
      rethrow;
    }
    if (!byEmail && college != null) await _settings.setLastCollege(college);
    try {
      await _enter(tokens, preferCode: byEmail ? null : college?.code);
    } on ApiException {
      await _end(tokens); // do not leave a session nobody can see
      rethrow;
    }
  }

  Future<void> _enter(Tokens tokens, {String? preferCode}) async {
    final me = await _auth.me(tokens.access);
    final college = me.studentCollege(preferCode: preferCode);
    if (college == null || me.mustChangePassword) {
      await _end(tokens);
      state = UseWebsite(college == null ? WebsiteReason.staff : WebsiteReason.newPassword);
      return;
    }
    await _tokens.write(tokens);
    state = SignedInStudent(me: me, college: college);
  }

  Future<void> signOut() async {
    final tokens = await _tokens.read();
    await _tokens.clear();
    state = const SignedOut();
    if (tokens != null) await _logout(tokens);
  }

  void backToSignIn() => state = const SignedOut();

  Future<void> _end(Tokens tokens) async {
    await _tokens.clear();
    unawaited(_logout(tokens));
  }

  /// The phone has already forgotten the session; telling the server can fail.
  Future<void> _logout(Tokens tokens) async {
    try {
      await _auth.logout(tokens);
    } on ApiException {
      /* offline: the refresh token expires by itself */
    }
  }
}
