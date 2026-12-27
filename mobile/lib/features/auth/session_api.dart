import 'dart:async';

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
  SessionApi(this._api, this._store);

  final ApiClient _api;
  final TokenStore _store;

  /// Called when the server has ended the session.
  void Function()? onEnded;

  Tokens? _tokens;
  Future<void>? _refreshing;

  bool get isOpen => _tokens != null;

  /// Starts to use [tokens]; [keep] stores them on the phone.
  void open(Tokens tokens) => _tokens = tokens;

  Future<void> keep() async {
    if (_tokens case final tokens?) await _save(tokens);
  }

  /// Forgets the session on this phone, then tells the server.
  Future<void> close() async {
    final tokens = _tokens ?? await _store.read();
    _tokens = null;
    await _store.clear();
    if (tokens != null) unawaited(_logout(tokens));
  }

  Future<Object?> get(String path, {Map<String, String>? query}) => send('GET', path, query: query);

  Future<Object?> post(String path, {Object? body}) => send('POST', path, body: body);

  Future<Object?> send(String method, String path, {Map<String, String>? query, Object? body}) async {
    final used = _tokens;
    if (used == null) throw SessionEnded();
    try {
      return await _api.send(method, path, query: query, body: body, token: used.access);
    } on ApiException catch (e) {
      if (e.status != 401) rethrow;
    }
    // 401 means that the server did nothing, so any request may be repeated.
    // Another request may have brought new tokens in the meantime.
    if (identical(used, _tokens)) {
      await (_refreshing ??= _refresh(used).whenComplete(() => _refreshing = null));
    }
    final fresh = _tokens;
    if (fresh == null || identical(used, fresh)) throw SessionEnded();
    return _api.send(method, path, query: query, body: body, token: fresh.access);
  }

  Future<void> _refresh(Tokens old) async {
    final Tokens fresh;
    try {
      fresh = Tokens.fromJson(
        await _api.send(
          'POST',
          '/auth/refresh',
          body: {'refresh_token': old.refresh},
          // An answer that is given up on can cost the session: wait longer.
          timeout: const Duration(seconds: 60),
        ),
      );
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

  Future<void> _save(Tokens tokens) async {
    try {
      await _store.write(tokens);
      if (!identical(tokens, _tokens)) await _store.clear(); // signed out while storing
    } on Exception {
      // Go on with the tokens in memory, but never keep a used one.
      await _store.clear();
    }
  }

  Future<void> _logout(Tokens tokens) async {
    try {
      await _api.send('POST', '/auth/logout', body: {'refresh_token': tokens.refresh});
    } on ApiException {
      /* offline: the refresh token expires by itself */
    }
  }
}

/// The user is not signed in any more; the sign-in screen is already open.
class SessionEnded extends ApiException {
  SessionEnded() : super(401, tr('login.sessionExpired'));
}
