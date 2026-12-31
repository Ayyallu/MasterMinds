import 'dart:async';
import 'dart:typed_data';

import '../../core/api_client.dart';
import '../../core/storage.dart';
import '../../core/strings.dart';
import 'models.dart';

/// Requests of the signed-in user (US-67).
///
/// The access token lasts 15 minutes. When the server answers 401, the
/// refresh token gets a new pair and the request is sent once more. A refresh
/// token works only once, and using it twice ends the session on every
/// device, so there is never more than one refresh at a time.
class SessionApi {
  SessionApi(this._api, this._store, {this.retryPause = const Duration(seconds: 2)});

  final Duration retryPause;

  final ApiClient _api;
  final TokenStore _store;

  /// Called when the server has ended the session.
  void Function()? onEnded;

  /// Called when a request is refused with 403: the password may have been
  /// reset by an administrator in the meantime.
  void Function()? onForbidden;

  Tokens? _tokens;
  Future<void>? _refreshing;

  bool get isOpen => _tokens != null;

  /// Starts to use [tokens]; [keep] stores them on the phone.
  void open(Tokens tokens) => _tokens = tokens;

  Future<void> keep() async {
    if (_tokens case final tokens?) await _save(tokens);
  }

  /// Forgets the session on this phone, then tells the server, which also
  /// stops the messages to [pushDevice].
  Future<void> close({String? pushDevice}) async {
    final tokens = _tokens ?? await _store.read();
    _tokens = null;
    await _store.clear();
    if (tokens != null) unawaited(_logout(tokens, pushDevice: pushDevice));
  }

  Future<Object?> get(String path, {Map<String, String>? query}) => send('GET', path, query: query);

  Future<Object?> post(String path, {Object? body}) => send('POST', path, body: body);

  Future<Object?> put(String path, {Object? body}) => send('PUT', path, body: body);

  Future<Object?> delete(String path) => send('DELETE', path);

  /// The bytes of a file.
  Future<Uint8List> download(String path, {Map<String, String>? query}) async =>
      (await send('GET', path, query: query, raw: true, timeout: _forFiles))! as Uint8List;

  Future<Object?> upload(String path, Upload file, {String method = 'POST'}) =>
      send(method, path, file: file, timeout: _forFiles);

  static const _forFiles = Duration(minutes: 3);

  /// [keepSession] tells the server which session is this phone's, for a
  /// password change: it ends all the others.
  Future<Object?> send(
    String method,
    String path, {
    Map<String, String>? query,
    Object? body,
    bool keepSession = false,
    Duration? timeout,
    Upload? file,
    bool raw = false,
  }) async {
    Future<Object?> request(Tokens tokens) => _api.send(
      method,
      path,
      query: query,
      body: body,
      token: tokens.access,
      refreshCookie: keepSession ? tokens.refresh : null,
      timeout: timeout,
      file: file,
      raw: raw,
    );

    final used = _tokens;
    if (used == null) throw SessionEnded();
    try {
      return await request(used);
    } on ApiException catch (e) {
      if (e.status == 403 && path != '/auth/me') onForbidden?.call();
      if (e.status != 401) rethrow;
    }
    // 401 means that the server did nothing, so any request may be repeated.
    // Another request may have brought new tokens in the meantime.
    if (identical(used, _tokens)) {
      await (_refreshing ??= _refresh(used).whenComplete(() => _refreshing = null));
    }
    final fresh = _tokens;
    if (fresh == null || identical(used, fresh)) throw SessionEnded();
    return request(fresh);
  }

  Future<void> _refresh(Tokens old) async {
    final Tokens fresh;
    try {
      fresh = Tokens.fromJson(await _askForTokens(old));
    } on ApiException catch (e) {
      // Offline or a server problem: still signed in, try again later.
      if (e.status != 401 && e.status != 403) rethrow;
      if (!identical(old, _tokens)) return; // signed out meanwhile
      _tokens = null;
      await _store.clear();
      onEnded?.call();
      throw SessionEnded();
    }
    if (!identical(old, _tokens)) {
      // Signed out while waiting: the new pair must not stay alive.
      await _logout(fresh);
      return;
    }
    _tokens = fresh;
    await _save(fresh); // before anything else uses them
  }

  /// The reply can get lost after the server has replaced the token. Asked
  /// again within 30 seconds, it sends the same new token (B5); later the old
  /// one ends the session. So ask again at once, and only once.
  Future<Object?> _askForTokens(Tokens old) async {
    Future<Object?> ask() => _api.send(
      'POST',
      '/auth/refresh',
      body: {'refresh_token': old.refresh},
      timeout: const Duration(seconds: 20),
    );
    try {
      return await ask();
    } on ApiException catch (e) {
      if (!e.isNetwork) rethrow;
    }
    await Future<void>.delayed(retryPause);
    if (!identical(old, _tokens)) throw SessionEnded(); // signed out meanwhile
    return ask();
  }

  Future<void> _save(Tokens tokens) async {
    try {
      await _store.write(tokens);
      if (!identical(tokens, _tokens)) await _store.clear(); // signed out while storing
    } on Exception {
      // Go on with the tokens in memory, but never keep a used one.
      await _store.clear();
    }
  }

  Future<void> _logout(Tokens tokens, {String? pushDevice}) async {
    try {
      await _api.send(
        'POST',
        '/auth/logout',
        body: {'refresh_token': tokens.refresh, 'push_device': ?pushDevice},
      );
    } on ApiException {
      /* offline: the refresh token expires by itself */
    }
  }
}

/// The user is not signed in any more; the sign-in screen is already open.
class SessionEnded extends ApiException {
  SessionEnded() : super(401, tr('login.sessionExpired'));
}
