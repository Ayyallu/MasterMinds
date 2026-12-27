import '../../core/api_client.dart';
import '../../core/strings.dart';
import 'models.dart';

/// The sign-in endpoints of the API.
class AuthRepository {
  const AuthRepository(this._api);
  final ApiClient _api;

  static bool isEmail(String identifier) => identifier.contains('@');

  /// The refresh token comes in the body because the app does not send
  /// `X-Refresh-Cookie` (that is for browsers).
  Future<Tokens> login({required String identifier, required String password, College? college}) async {
    final id = identifier.trim();
    final json = await _api.post(
      '/auth/login',
      body: {
        if (isEmail(id)) 'email': id else ...{'institution_code': college!.code, 'register_number': id},
        'password': password,
      },
    );
    return _read(json, (Map<String, Object?> j) {
      return Tokens(access: j['access_token']! as String, refresh: j['refresh_token'] as String?);
    });
  }

  Future<Me> me(String accessToken) async =>
      _read(await _api.get('/auth/me', token: accessToken), Me.fromJson);

  Future<void> logout(Tokens tokens) async {
    if (tokens.refresh case final refresh?) {
      await _api.post('/auth/logout', body: {'refresh_token': refresh});
    }
  }

  Future<List<College>> searchColleges(String term) async => _read(
    await _api.get('/public/colleges', query: {'q': term}),
    (List<Object?> rows) => [for (final r in rows) College.fromJson(r! as Map<String, Object?>)],
  );

  Future<College> college(String code) async =>
      _read(await _api.get('/public/colleges/${Uri.encodeComponent(code)}'), College.fromJson);

  /// An answer of an unexpected shape is a server problem, not a crash.
  static T _read<J, T>(Object? json, T Function(J) parse) {
    try {
      return parse(json as J);
    } on TypeError {
      throw ApiException(0, tr('app.serverError'));
    }
  }

  Uri logo(String code) => _api.config.api('/public/colleges/${Uri.encodeComponent(code)}/logo');
}
