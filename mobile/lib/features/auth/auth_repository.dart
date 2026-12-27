import '../../core/api_client.dart';
import '../../core/strings.dart';
import 'models.dart';

/// A code of the authenticator app, or one of the saved recovery codes.
typedef SecondFactor = ({String code, bool isRecovery});

/// The sign-in endpoints of the API.
class AuthRepository {
  const AuthRepository(this._api);
  final ApiClient _api;

  static bool isEmail(String identifier) => identifier.contains('@');

  /// The refresh token comes in the body because the app does not send
  /// `X-Refresh-Cookie` (that is for browsers).
  Future<Tokens> login({
    required String identifier,
    required String password,
    College? college,
    SecondFactor? second,
  }) async {
    final id = identifier.trim();
    final json = await _api.post(
      '/auth/login',
      body: {
        if (isEmail(id)) 'email': id else ...{'institution_code': college!.code, 'register_number': id},
        'password': password,
        if (second != null) second.isRecovery ? 'recovery_code' : 'totp_code': second.code,
      },
    );
    return Tokens.fromJson(json);
  }

  /// The answer is the same whether or not the email has an account.
  Future<void> requestReset(String email) =>
      _api.post('/auth/password/reset-request', body: {'email': email.trim()});

  Future<void> confirmReset({required String code, required String password}) =>
      _api.post('/auth/password/reset-confirm', body: {'token': code, 'new_password': password});

  /// A student who registers waits for the college's approval (US-70).
  Future<void> register({
    required College college,
    required String rollNumber,
    required String name,
    required String password,
    String? email,
  }) => _api.post(
    '/students/self-register',
    body: {
      'institution_code': college.code,
      'register_number': rollNumber,
      'full_name': name,
      'password': password,
      'email': ?email,
    },
  );

  Future<void> acceptInvitation({required String code, required String name, required String password}) =>
      _api.post('/invitations/accept', body: {'token': code, 'full_name': name, 'password': password});

  Future<List<College>> searchColleges(String term) async => _read(
    await _api.get('/public/colleges', query: {'q': term}),
    (List<Object?> rows) => [for (final r in rows) College.fromJson(r! as Map<String, Object?>)],
  );

  /// Which versions of this app may be used (US-103).
  Future<Object?> supportedApp() => _api.get('/public/app');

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
