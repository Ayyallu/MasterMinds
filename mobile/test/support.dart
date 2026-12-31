import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_riverpod/misc.dart' show Override;
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/config.dart';
import 'package:masterminds_app/core/files.dart';
import 'package:masterminds_app/core/storage.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/auth/session.dart';
import 'package:masterminds_app/features/student/phone_reminders.dart';
import 'package:masterminds_app/features/student/reminders.dart';
import 'package:masterminds_app/features/student/user_store.dart';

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
  String? chatConsent;
  @override
  Future<void> setChatConsent(String consent) async => chatConsent = consent;
  @override
  String? studyNotes;
  @override
  Future<void> setStudyNotes(String json) async => studyNotes = json;
  @override
  int? remindersFor;
  @override
  Future<void> setRemindersFor(int? userId) async => remindersFor = userId;
  @override
  String? messages;
  @override
  Future<void> setMessages(String json) async => messages = json;
  @override
  String? language;
  @override
  Future<void> setLanguage(String code) async => language = code;
  @override
  String? theme;
  @override
  Future<void> setTheme(String? value) async => theme = value;
  @override
  Future<void> setLastCollege(College? college) async => lastCollege = college;
  @override
  Future<bool> takeFirstRun() async {
    final first = firstRun;
    firstRun = false;
    return first;
  }
}

class MemoryUser extends UserStore {
  final Map<String, String> saved = {};
  int? unsaved;
  bool full = false;
  bool deleted = false;

  String? get text => saved[UserStore.userPart];
  set text(String? value) =>
      value == null ? saved.remove(UserStore.userPart) : saved[UserStore.userPart] = value;

  @override
  Future<int> unsavedAnswers() async => unsaved ?? await super.unsavedAnswers();
  @override
  Future<String?> readText(String part) async => saved[part];
  @override
  Future<void> writeText(String part, String value) async =>
      full ? throw Exception('full') : saved[part] = value;
  @override
  Future<void> deleteText(String part) async {
    if (saved.remove(part) != null) deleted = true;
  }
}

typedef Planned = ({DateTime at, String title, String body, String payload, bool onTime});

class FakePhone implements PhoneReminders {
  final Map<int, Planned> plans = {};
  bool isAllowed = false;
  bool answer = true;
  bool isOnTime = true;
  int asked = 0;
  int settingsOpened = 0;
  String? launchedBy;
  late void Function(String) tap;

  @override
  Future<void> start(void Function(String) onOpened) async {
    tap = onOpened;
    if (launchedBy case final payload?) onOpened(payload);
  }

  @override
  Future<bool> allowed() async => isAllowed;
  @override
  Future<bool> askPermission() async {
    asked++;
    return isAllowed = answer;
  }

  @override
  Future<void> openSettings() async => settingsOpened++;
  @override
  Future<bool> onTime() async => isOnTime;
  @override
  Future<void> askOnTime() async => isOnTime = true;
  @override
  Future<List<int>> planned() async => plans.keys.toList();
  @override
  Future<void> plan({
    required int id,
    required DateTime at,
    required String title,
    required String body,
    required String payload,
    required bool onTime,
  }) async => plans[id] = (at: at, title: title, body: body, payload: payload, onTime: onTime);
  @override
  Future<void> cancel(int id) async => plans.remove(id);
  final List<({String title, String body, String payload})> shown = [];
  @override
  Future<void> show({required String title, required String body, required String payload}) async =>
      shown.add((title: title, body: body, payload: payload));
  @override
  Future<void> cancelAll() async => plans.clear();
}

typedef Reply = (int status, Object? body);

/// A 1x1 PNG, for question images (US-12).
final onePixelPng = base64Decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==',
);

/// A stand-in for the API with synthetic data. Replies follow the real
/// server's shapes and messages.
class FakeFiles implements PhoneFiles {
  final List<({String name, String type, Uint8List bytes})> shared = [];
  final List<({String name, Uint8List pdf})> printed = [];
  PickedFile? chosen;
  int cleaned = 0;

  @override
  Future<void> share(String name, String mimeType, Uint8List bytes, {Object? from}) async =>
      shared.add((name: name, type: mimeType, bytes: bytes));
  @override
  Future<void> printPdf(String name, Uint8List pdf) async => printed.add((name: name, pdf: pdf));
  @override
  Future<PickedFile?> pick(FileKind kind, {required int maxBytes}) async => chosen;
  @override
  Future<void> clean() async => cleaned++;
}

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
    if (body is Uint8List) return http.Response.bytes(body, status);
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
    on['GET /student/exams'] = (_) => (200, <Object>[]);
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
  final MemoryUser data = MemoryUser();
  final FakePhone phone = FakePhone();
  final FakeFiles files = FakeFiles();
  final List<Override> overrides = [];

  ProviderContainer container(WidgetTester tester) =>
      ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)));

  /// Opens a page, like a link would.
  Future<void> go(WidgetTester tester, String path) async {
    container(tester).read(routerProvider).go(path);
    await tester.pumpAndSettle();
  }

  Future<void> start(WidgetTester tester) async {
    await tester.pumpWidget(
      ProviderScope(
        retry: (_, _) => null,
        overrides: [
          configProvider.overrideWithValue(AppConfig(Uri.parse('https://mm.example/api'))),
          settingsProvider.overrideWithValue(settings),
          tokenStoreProvider.overrideWithValue(tokens),
          httpClientProvider.overrideWithValue(MockClient(api.call)),
          userStoreProvider.overrideWithValue(data),
          phoneRemindersProvider.overrideWithValue(phone),
          phoneFilesProvider.overrideWithValue(files),
          ...overrides,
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
