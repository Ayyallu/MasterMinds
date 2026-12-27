import 'dart:io';

import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:masterminds_app/core/api_client.dart';
import 'package:masterminds_app/core/app_messages.dart';
import 'package:masterminds_app/core/config.dart';
import 'package:masterminds_app/core/messages.g.dart';
import 'package:masterminds_app/core/storage.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';

import '../tool/messages.dart' as tool;

ApiClient _api(MockClientHandler handler, {Duration timeout = const Duration(seconds: 1)}) =>
    ApiClient(AppConfig(Uri.parse('https://mm.example/api')), MockClient(handler), timeout: timeout);

Matcher _fails(int status, [String? message]) => throwsA(
  isA<ApiException>()
      .having((e) => e.status, 'status', status)
      .having((e) => e.message, 'message', message ?? anything),
);

void main() {
  test('the device name for exam attempts carries the app\'s version', () async {
    expect(File('pubspec.yaml').readAsStringSync(), contains('version: $appVersion+'));
    late http.Request sent;
    await _api((request) async {
      sent = request;
      return http.Response('{}', 200);
    }).get('/health');
    expect(sent.headers['User-Agent'], 'MasterMinds app/$appVersion (android)');
  });

  group('server address', () {
    AppConfig read(String value, {bool development = false}) =>
        AppConfig.fromEnvironment(value: value, development: development);

    test('https is accepted and a final slash is dropped', () {
      final config = read('https://mm.example/api/');
      expect(
        '${config.api('/public/colleges', {'q': 'a b'})}',
        'https://mm.example/api/public/colleges?q=a+b',
      );
      expect('${config.website('/login')}', 'https://mm.example/login');
    });

    test('http is refused in a release, and in development except on this machine', () {
      expect(() => read('http://mm.example/api', development: true), throwsA(isA<ConfigError>()));
      expect(() => read('http://10.0.2.2:3000/api'), throwsA(isA<ConfigError>()));
      expect(read('http://10.0.2.2:3000/api', development: true).apiBase.port, 3000);
    });

    test('a missing or broken address is refused', () {
      for (final value in ['', 'mm.example', 'https://', 'https://mm.example/api?x=1']) {
        expect(() => read(value), throwsA(isA<ConfigError>()), reason: value);
      }
    });
  });

  group('API client', () {
    test('field errors become a readable message', () {
      final api = _api(
        (_) async => http.Response('{"detail":[{"msg":"Bad email","loc":["body","email"]}]}', 422),
      );
      expect(api.post('/auth/login', body: {}), _fails(422, 'Bad email'));
    });

    test('a page that is not our API is not shown to the user', () {
      final api = _api((_) async => http.Response('<html>Wi-Fi login</html>', 200));
      expect(api.get('/auth/me'), _fails(0, tr('app.serverError')));
    });

    test('a slow server is a network problem', () {
      final api = _api(
        (_) => Future.delayed(const Duration(seconds: 1), () => http.Response('{}', 200)),
        timeout: const Duration(milliseconds: 20),
      );
      expect(api.get('/auth/me'), _fails(0, tr('app.network')));
    });

    test('a redirect is not followed, so a token cannot leave our address', () {
      final api = _api((request) async {
        expect(request.followRedirects, isFalse);
        return http.Response('', 302, headers: {'location': 'https://other.example'});
      });
      expect(api.get('/auth/me', token: 't'), _fails(302));
    });

    test('an error never carries what was sent', () async {
      final api = _api((_) async => http.Response('{"detail":"no"}', 401));
      try {
        await api.post('/auth/login', body: {'password': 'secret-pw'}, token: 'secret-token');
        fail('expected an error');
      } on ApiException catch (e) {
        expect('$e', isNot(contains('secret')));
      }
    });
  });

  group('token store', () {
    setUp(() => FlutterSecureStorage.setMockInitialValues({}));

    test('keeps, returns and deletes the tokens', () async {
      const store = SecureTokenStore();
      expect(await store.read(), isNull);
      await store.write(const Tokens(access: 'a', refresh: 'r'));
      expect((await store.read())?.refresh, 'r');
      await store.clear();
      expect(await store.read(), isNull);
    });

    test('unreadable content means signed out', () async {
      FlutterSecureStorage.setMockInitialValues({'mm_tokens': 'broken'});
      expect(await const SecureTokenStore().read(), isNull);
    });
  });

  group('texts', () {
    test('plural forms', () {
      String jobs(String language, int n) =>
          translate(language, 'examForm.blueprintQuestion', {'totalQuestions': '$n'});
      expect(jobs('en', 1), 'Blueprint: 1 question');
      expect(jobs('en', 15), 'Blueprint: 15 questions');
      for (final language in languageNames.keys) {
        expect(jobs(language, 2), allOf(contains('2'), isNot(contains('{')), isNot(contains('#'))));
      }
    });

    test('are the website\'s of today (else run: dart run tool/messages.dart)', () {
      expect(websiteMessages, tool.websiteMessages());
    });

    test('of the app exist in every language with the same placeholders', () {
      Set<String?> holes(String text) => {for (final m in RegExp(r'\{\w+\}').allMatches(text)) m[0]};
      for (final MapEntry(key: language, value: texts) in appMessages.entries) {
        expect(texts.keys.toSet(), appMessages['en']!.keys.toSet(), reason: language);
        texts.forEach(
          (key, text) => expect(holes(text), holes(appMessages['en']![key]!), reason: '$language $key'),
        );
      }
    });

    test('fall back to English and never show a key', () {
      expect(translate('xx', 'login.title'), 'Sign in');
      expect(translate('hi', 'login.title'), isNot('Sign in'));
      expect(translate('en', 'student.welcome', {'name': '{n}'}), 'Welcome, {n}');
    });
  });
}
