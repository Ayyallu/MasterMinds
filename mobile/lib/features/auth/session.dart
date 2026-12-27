import 'dart:async';

import 'package:flutter/foundation.dart' show setEquals;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:http/http.dart' as http;

import '../../core/api_client.dart';
import '../../core/config.dart';
import '../../core/files.dart';
import '../../core/preferences.dart';
import '../../core/storage.dart';
import '../../core/strings.dart';
import '../messages/messages.dart';
import '../student/reminders.dart';
import '../student/user_store.dart';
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

/// What the signed-in person has on this phone besides the tokens.
final userStoreProvider = Provider<UserStore>((ref) => SecureUserStore());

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

/// The account is fine, but there is no college or role to open for it.
class UseWebsite extends Session {
  const UseWebsite();
}

/// An administrator reset the password: nothing else works until a new one
/// is chosen.
class NewPasswordNeeded extends Session {
  const NewPasswordNeeded(this.collegeCode);

  /// Null for a platform account.
  final String? collegeCode;
}

/// A Super Admin has to set up the second factor first (US-97).
class MfaNeeded extends Session {
  const MfaNeeded();
}

sealed class SignedIn extends Session {
  const SignedIn({required this.me, this.resumed = false});
  final Me me;

  /// The same person whose session had expired: go back to their page.
  final bool resumed;

  /// The first page of their role.
  String get home;
}

/// Someone works in one of their colleges.
sealed class SignedInCollege extends SignedIn {
  const SignedInCollege({required super.me, required this.college, super.resumed});
  final ({int id, String code, String name}) college;
}

/// A Super Admin, or a Central Academic Reviewer without a college.
class SignedInPlatform extends SignedIn {
  const SignedInPlatform({required super.me, super.resumed});
  @override
  String get home => '/platform';
}

class SignedInStudent extends SignedInCollege {
  const SignedInStudent({required super.me, required super.college, super.resumed});
  @override
  String get home => '/student';
}

/// Faculty, Head of Department or College Admin in this college (US-82).
class SignedInStaff extends SignedInCollege {
  const SignedInStaff({required super.me, required super.college, super.resumed});
  @override
  String get home => '/staff';
  bool get isAdmin => me.isAdminIn(college.id);

  /// College Admins decide everything, a Head of Department what belongs to
  /// their department. The server checks it again.
  bool decidesFor(int? departmentId) =>
      isAdmin || (me.hodByCollege[college.id]?.contains(departmentId) ?? false);
}

SignedInCollege _signedIn(Me me, ({int id, String code, String name}) college, {bool resumed = false}) =>
    me.isStaffIn(college.id)
    ? SignedInStaff(me: me, college: college, resumed: resumed)
    : SignedInStudent(me: me, college: college, resumed: resumed);

final sessionProvider = NotifierProvider<SessionController, Session>(SessionController.new);

class SessionController extends Notifier<Session> {
  AuthRepository get _auth => ref.read(authRepositoryProvider);
  SessionApi get _api => ref.read(sessionApiProvider);
  UserStore get _user => ref.read(userStoreProvider);
  LocalSettings get _settings => ref.read(settingsProvider);
  Reminders get _reminders => ref.read(remindersProvider.notifier);
  Messages get _messages => ref.read(messagesProvider.notifier);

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
    unawaited(ref.read(phoneFilesProvider).clean());
    final store = ref.read(tokenStoreProvider);
    if (await _settings.takeFirstRun()) {
      await store.clear();
      await _user.delete();
    }
    final tokens = await store.read();
    if (tokens == null) {
      state = const SignedOut();
      return;
    }
    _api.open(tokens);
    try {
      // The college that was open on this phone, else the account's last one.
      await _enter(preferCode: (await _user.lastUser())?.college);
    } on SessionEnded {
      /* _expired has opened the sign-in screen */
    } on ApiException catch (e) {
      if (e.isTemporary) {
        await _openOffline(e.message);
      } else {
        await _api.close();
        state = SignedOut(notice: e.message);
      }
    }
  }

  /// Without a connection: the last exam list of whoever is signed in.
  Future<void> _openOffline(String message) async {
    final last = await _user.lastUser();
    final college = last?.me.collegeToOpen(preferCode: last.college);
    if (last == null || college == null || last.me.mustChangePassword) {
      state = SessionUnreachable(message);
      return;
    }
    await _user.openFor(last.me, college.code);
    unawaited(_reminders.signedIn(last.me.id));
    state = _signedIn(last.me, college);
  }

  /// The user is back in the app: try again if the server was out of reach.
  Future<void> appResumed() async {
    if (state is SessionUnreachable) await restore();
  }

  /// What the server answers when the password was right and the account has
  /// a second factor.
  static bool needsCode(ApiException e) => e.status == 401 && e.message == 'MFA code required';

  /// Throws an [ApiException] with the message to show.
  Future<void> signIn({
    required String identifier,
    required String password,
    College? college,
    SecondFactor? second,
  }) async {
    final byEmail = AuthRepository.isEmail(identifier);
    final tokens = await _auth.login(
      identifier: identifier,
      password: password,
      college: college,
      second: second,
    );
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

  Future<void> _enter({String? preferCode}) async =>
      _open(Me.parse(await _api.get('/auth/me')), preferCode: preferCode);

  Future<void> _open(Me me, {String? preferCode}) async {
    final college = me.collegeToOpen(preferCode: preferCode);
    if (college == null && !me.isSuperAdmin && !me.isReviewer) {
      await _api.close();
      state = const UseWebsite();
      return;
    }
    // In this order: were the app killed in between, one person's tokens must
    // never be next to another's saved list.
    await _user.openFor(me, college?.code);
    unawaited(_reminders.signedIn(me.id));
    await _api.keep();
    unawaited(ref.read(languageProvider.notifier).signedIn(me, college?.code));
    if (me.mustChangePassword) {
      state = NewPasswordNeeded(college?.code);
      return;
    }
    if (me.mfaSetupRequired) {
      state = const MfaNeeded();
      return;
    }
    final resumed = me.id == _returningUserId;
    if (college == null) {
      state = SignedInPlatform(me: me, resumed: resumed);
    } else {
      unawaited(_messages.signedIn(me.id));
      state = _signedIn(me, college, resumed: resumed);
    }
    _returningUserId = null;
  }

  /// Opens another of the person's colleges (US-71). The choice is saved on
  /// the account. Throws an [ApiException] with the message to show.
  Future<void> switchCollege(({int id, String code, String name}) college) async {
    final before = state;
    if (before is! SignedInCollege || college.id == before.college.id) return;
    try {
      final me = Me.parse(await _api.send('PUT', '/auth/me/college', body: {'institution_id': college.id}));
      if (identical(state, before)) await _open(me, preferCode: college.code);
    } on ApiException catch (e) {
      if (e.status == 403 && identical(state, before)) await _reload(before);
      rethrow;
    }
  }

  /// The person's colleges or roles changed on the server.
  Future<void> _reload(SignedInCollege before) async {
    try {
      final me = Me.parse(await _api.get('/auth/me'));
      if (identical(state, before)) await _open(me, preferCode: before.college.code);
    } on ApiException {
      /* the refused request shows its own message */
    }
  }

  /// The server ended the session. Answers on this phone are kept: they are
  /// sent when the same student signs in again.
  void _expired() {
    if (state case SignedIn(:final me)) _returningUserId = me.id;
    state = SignedOut(notice: tr('login.sessionExpired'));
  }

  Future<void> signOut() async {
    unawaited(_reminders.signedOut());
    unawaited(ref.read(phoneFilesProvider).clean());
    final pushDevice = _messages.signedOut();
    await _user.delete();
    await _api.close(pushDevice: pushDevice);
    _returningUserId = null;
    state = const SignedOut();
  }

  bool _checking = false;

  Future<void> _checkPassword() async {
    final before = state;
    if (_checking || before is! SignedIn) return;
    _checking = true;
    try {
      final me = Me.parse(await _api.get('/auth/me'));
      if (me.mustChangePassword && identical(state, before)) {
        _returningUserId = me.id;
        state = NewPasswordNeeded(before is SignedInCollege ? before.college.code : null);
      } else if (!identical(state, before)) {
        return;
      } else if (before is! SignedInCollege) {
        final was = before.me;
        // Their role changed, or another Super Admin reset their second factor.
        if (me.mfaSetupRequired || me.isSuperAdmin != was.isSuperAdmin || me.isReviewer != was.isReviewer) {
          await _open(me);
        }
      } else if (!setEquals(
        {...?me.rolesByCollege[before.college.id], ...?me.hodByCollege[before.college.id]},
        {...?before.me.rolesByCollege[before.college.id], ...?before.me.hodByCollege[before.college.id]},
      )) {
        await _open(me, preferCode: before.college.code); // their role changed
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
    if (state case NewPasswordNeeded(:final collegeCode)) {
      try {
        await _enter(preferCode: collegeCode);
      } on SessionEnded {
        /* _expired has opened the sign-in screen */
      } on ApiException catch (e) {
        state = SessionUnreachable(e.message); // changed; opening can be tried again
      }
    } else if (state case SignedInCollege(:final me)) {
      unawaited(_messages.signedIn(me.id)); // the server has forgotten all phones
    }
  }

  /// The second factor works now.
  Future<void> mfaDone() async {
    try {
      await _enter();
    } on SessionEnded {
      /* _expired has opened the sign-in screen */
    } on ApiException catch (e) {
      state = SessionUnreachable(e.message);
    }
  }

  void backToSignIn() => state = const SignedOut();
}
