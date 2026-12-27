import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/config.dart';
import 'package:masterminds_app/core/storage.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/auth/session.dart';

class MemoryTokens implements TokenStore {
  Tokens? value;
  @override
  Future<Tokens?> read() async => value;
  @override
  Future<void> write(Tokens tokens) async => value = tokens;
  @override
  Future<void> clear() async => value = null;
}

class MemorySettings implements LocalSettings {
  MemorySettings({this.lastCollege, this.firstRun = false});
  @override
  College? lastCollege;
  bool firstRun;
  @override
  Future<void> setLastCollege(College? college) async => lastCollege = college;
  @override
  Future<bool> takeFirstRun() async {
    final first = firstRun;
    firstRun = false;
    return first;
  }
}

class MemoryUserData implements UserData {
  int unsaved = 0;
  bool deleted = false;
  @override
  Future<int> unsavedAnswers() async => unsaved;
  @override
  Future<void> delete() async => deleted = true;
}

typedef Reply = (int status, Object? body);

/// A stand-in for the API with synthetic data. Replies follow the real
/// server's shapes and messages.
class FakeApi {
  final List<http.Request> requests = [];
  final Map<String, Reply Function(http.Request)> on = {};
  bool offline = false;

  static const abc = {'code': 'ABC', 'name': 'ABC College', 'city': 'Pune', 'has_logo': false};

  Future<http.Response> call(http.Request request) async {
    requests.add(request);
    if (offline) throw http.ClientException('no route');
    final key = '${request.method} ${request.url.path.replaceFirst('/api', '')}';
    final (status, body) = on[key]?.call(request) ?? (404, {'detail': 'Not Found: $key'});
    return http.Response(
      body == null ? '' : jsonEncode(body),
      status,
      headers: {'content-type': 'application/json; charset=utf-8'},
    );
  }

  Iterable<http.Request> to(String key) =>
      requests.where((r) => '${r.method} ${r.url.path.replaceFirst('/api', '')}' == key);

  Map<String, Object?> bodyOf(String key) => jsonDecode(to(key).last.body) as Map<String, Object?>;

  /// Answers for a student of college ABC (id 1).
  void student({Map<String, Object?> me = const {}}) {
    on['GET /public/colleges'] = (_) => (200, [abc]);
    on['GET /public/colleges/ABC'] = (_) => (200, abc);
    on['POST /auth/login'] = (_) => (
      200,
      {
        'access_token': 'access-1',
        'refresh_token': 'refresh-1',
        'token_type': 'bearer',
        'mfa_required': false,
      },
    );
    on['POST /auth/logout'] = (_) => (204, null);
    on['GET /auth/me'] = (_) => (
      200,
      {
        'id': 7,
        'full_name': 'Test Student',
        'roles': ['student'],
        'institution_ids': [1],
        'roles_by_institution': {
          '1': ['student'],
        },
        'last_institution_id': null,
        'must_change_password': false,
        'colleges': [
          {'id': 1, 'code': 'ABC', 'name': 'ABC College'},
        ],
        ...me,
      },
    );
  }
}

class TestApp {
  TestApp({FakeApi? api, MemorySettings? settings, MemoryTokens? tokens})
    : api = api ?? (FakeApi()..student()),
      settings = settings ?? MemorySettings(),
      tokens = tokens ?? MemoryTokens();

  final FakeApi api;
  final MemorySettings settings;
  final MemoryTokens tokens;
  final List<Uri> opened = [];
  bool canOpen = true;
  final MemoryUserData data = MemoryUserData();

  Future<void> start(WidgetTester tester) async {
    await tester.pumpWidget(
      ProviderScope(
        retry: (_, _) => null,
        overrides: [
          configProvider.overrideWithValue(AppConfig(Uri.parse('https://mm.example/api'))),
          settingsProvider.overrideWithValue(settings),
          tokenStoreProvider.overrideWithValue(tokens),
          httpClientProvider.overrideWithValue(MockClient(api.call)),
          userDataProvider.overrideWithValue(data),
          openUrlProvider.overrideWithValue((url) async {
            opened.add(url);
            return canOpen;
          }),
        ],
        child: const MasterMindsApp(),
      ),
    );
    await tester.pumpAndSettle();
  }
}

const abcCollege = College(code: 'ABC', name: 'ABC College', city: 'Pune');
