// US-67: staying signed in, and the end of a session.
import 'dart:async';
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/api_client.dart';
import 'package:masterminds_app/core/config.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/auth/session.dart';
import 'package:masterminds_app/features/auth/session_api.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

/// Follows the server's rules: a refresh token works once, and using it
/// again ends the session, unless the reply was lost.
class RotatingServer {
  int generation = 1;
  int refreshes = 0;
  bool ended = false;
  int loseReplies = 0;
  bool _lost = false;
  int refreshStatus = 200;
  Completer<void>? hold;
  final List<String> log = [];

  Future<http.Response> call(http.Request request) async {
    final path = request.url.path.replaceFirst('/api', '');
    log.add('${request.method} $path');
    if (path == '/auth/refresh') {
      refreshes++;
      final sent = (jsonDecode(request.body) as Map)['refresh_token'];
      await hold?.future;
      if (refreshStatus != 200) return http.Response('{"detail":"x"}', refreshStatus);
      final repeat = _lost && sent == 'r${generation - 1}'; // B5
      if (ended || (sent != 'r$generation' && !repeat)) {
        ended = true;
        return http.Response('{"detail":"Refresh token reuse detected; session revoked"}', 401);
      }
      if (!repeat) generation++;
      _lost = loseReplies-- > 0;
      if (_lost) throw http.ClientException('connection lost');
      return http.Response('{"access_token":"a$generation","refresh_token":"r$generation"}', 200);
    }
    if (path == '/auth/logout') {
      log.add('ended ${(jsonDecode(request.body) as Map)['refresh_token']}');
      return http.Response('', 204);
    }
    final ok = !ended && request.headers['Authorization'] == 'Bearer a$generation';
    return ok ? http.Response('"$path"', 200) : http.Response('{"detail":"Token expired"}', 401);
  }
}

void main() {
  group('requests', () {
    late RotatingServer server;
    late MemoryTokens store;
    late SessionApi api;
    late int ends;

    setUp(() {
      server = RotatingServer()..generation = 2; // a1 has expired
      store = MemoryTokens();
      ends = 0;
      api =
          SessionApi(
              ApiClient(AppConfig(Uri.parse('https://mm.example/api')), MockClient(server.call)),
              store,
              retryPause: Duration.zero,
            )
            ..onEnded = (() => ends++)
            ..open(const Tokens(access: 'a1', refresh: 'r2'));
    });

    test('several 401 together cause one refresh, then all are repeated', () async {
      final answers = await Future.wait([for (var i = 0; i < 5; i++) api.get('/item/$i')]);
      expect(answers, ['/item/0', '/item/1', '/item/2', '/item/3', '/item/4']);
      expect(server.refreshes, 1);
      expect(store.value?.refresh, 'r3');
      expect(ends, 0);
    });

    test('a 401 that arrives after the refresh uses the new tokens', () async {
      await api.get('/first');
      server.generation = 4; // the access token expired again
      api.open(const Tokens(access: 'a3', refresh: 'r4'));
      await Future.wait([api.get('/second'), api.get('/third')]);
      expect(server.refreshes, 2);
      expect(server.ended, isFalse);
    });

    for (final status in [500, 503, 429]) {
      test('a refresh answered with $status keeps the session, the next request tries again', () async {
        server.refreshStatus = status;
        await expectLater(
          api.get('/item'),
          throwsA(isA<ApiException>().having((e) => e.status, 's', status)),
        );
        expect(ends, 0);
        expect(api.isOpen, isTrue);
        server.refreshStatus = 200;
        expect(await api.get('/item'), '/item');
      });
    }

    for (final status in [401, 403]) {
      test('a refresh refused with $status ends the session once', () async {
        server.refreshStatus = status;
        store.value = const Tokens(access: 'a1', refresh: 'r2');
        final results = await Future.wait([
          for (var i = 0; i < 3; i++) api.get('/item').then<Object?>((v) => v, onError: (Object e) => e),
        ]);
        expect(results, everyElement(isA<SessionEnded>()));
        expect(ends, 1);
        expect(store.value, isNull);
        expect(server.refreshes, 1);
      });
    }

    test('a lost reply is asked for again and brings the same tokens', () async {
      server.loseReplies = 1;
      expect(await api.get('/item'), '/item');
      expect(server.refreshes, 2);
      expect(store.value?.refresh, 'r3');
      expect(ends, 0);
    });

    test('without a connection it asks twice, not for ever, and stays signed in', () async {
      server.loseReplies = 9;
      await expectLater(
        api.get('/item'),
        throwsA(isA<ApiException>().having((e) => e.isNetwork, 'n', isTrue)),
      );
      expect(server.refreshes, 2);
      expect(api.isOpen, isTrue);
      expect(ends, 0);
    });

    test('signing out during a refresh also ends the new tokens', () async {
      server.hold = Completer();
      final request = expectLater(api.get('/item'), throwsA(isA<SessionEnded>()));
      await pumpEventQueue();
      await api.close();
      server.hold!.complete();
      await request;
      await pumpEventQueue();
      expect(server.log, containsAll(['ended r2', 'ended r3']));
      expect(store.value, isNull);
      expect(ends, 0);
    });

    test('other errors are not repeated', () async {
      var calls = 0;
      final failing = SessionApi(
        ApiClient(
          AppConfig(Uri.parse('https://mm.example/api')),
          MockClient((_) async {
            calls++;
            return http.Response('{"detail":"no"}', 409);
          }),
        ),
        store,
      )..open(const Tokens(access: 'a', refresh: 'r'));
      await expectLater(failing.post('/x'), throwsA(isA<ApiException>()));
      expect(calls, 1);
    });
  });

  group('screens', () {
    TestApp signedIn() =>
        TestApp(settings: MemorySettings(lastCollege: abcCollege))
          ..tokens.value = const Tokens(access: 'a', refresh: 'r');

    ProviderContainer container(WidgetTester tester) =>
        ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)));

    testWidgets('the next day the app refreshes and opens the home screen', (tester) async {
      final app = signedIn();
      final me = app.api.on['GET /auth/me']!;
      app.api.on['GET /auth/me'] = (r) =>
          r.headers['Authorization'] == 'Bearer new' ? me(r) : (401, {'detail': 'Token expired'});
      app.api.on['POST /auth/refresh'] = (_) => (200, {'access_token': 'new', 'refresh_token': 'r2'});
      await app.start(tester);
      expect(find.text('Hello, Test Student'), findsOneWidget);
      expect(app.tokens.value?.refresh, 'r2');
    });

    Future<TestApp> expire(WidgetTester tester) async {
      final app = signedIn();
      await app.start(tester);
      container(tester).read(routerProvider).go('/student?tab=results');
      await tester.pumpAndSettle();
      app.data.unsaved = 2;
      app.api.on['GET /x'] = (_) => (401, {'detail': 'Token expired'});
      app.api.on['POST /auth/refresh'] = (_) => (401, {'detail': 'Refresh token expired'});
      await container(tester).read(sessionApiProvider).get('/x').then((_) {}, onError: (_) {});
      await tester.pumpAndSettle();
      return app;
    }

    Future<void> signInAgain(WidgetTester tester) async {
      await tester.enterText(find.byKey(const Key('identifier')), '23CS001');
      await tester.enterText(find.byKey(const Key('password')), 'pw');
      await tester.ensureVisible(find.byKey(const Key('sign-in')));
      await tester.tap(find.byKey(const Key('sign-in')));
      await tester.pumpAndSettle();
    }

    String location(WidgetTester tester) => '${container(tester).read(routerProvider).state.uri}';

    testWidgets('an ended session says so, keeps answers and returns to the page', (tester) async {
      final app = await expire(tester);
      expect(find.text(tr('login.sessionExpired')), findsOneWidget);
      expect(app.tokens.value, isNull);
      expect(app.data.deleted, isFalse);
      await signInAgain(tester);
      expect(location(tester), '/student?tab=results');
      expect(app.data.deleted, isFalse);
    });

    testWidgets('another student does not land on that page', (tester) async {
      final app = await expire(tester);
      app.api.student(me: {'id': 8, 'full_name': 'Other Student'});
      await signInAgain(tester);
      expect(find.text('Hello, Other Student'), findsOneWidget);
      expect(location(tester), '/student');
    });

    testWidgets('sign out deletes what is on the phone', (tester) async {
      final app = signedIn();
      await app.start(tester);
      await tester.tap(find.byTooltip(tr('app.signOut')));
      await tester.pumpAndSettle();
      expect(app.data.deleted, isTrue);
      expect(app.tokens.value, isNull);
      expect(app.api.bodyOf('POST /auth/logout'), {'refresh_token': 'r'});
      expect(find.text(tr('login.sessionExpired')), findsNothing);
    });

    testWidgets('sign out with unsaved answers needs a yes', (tester) async {
      final app = signedIn()..data.unsaved = 3;
      await app.start(tester);
      await tester.tap(find.byTooltip(tr('app.signOut')));
      await tester.pumpAndSettle();
      expect(find.text(tr('app.unsavedMany', {'n': '3'})), findsOneWidget);
      await tester.tap(find.text(tr('app.stay')));
      await tester.pumpAndSettle();
      expect(app.data.deleted, isFalse);
      expect(app.tokens.value, isNotNull);

      await tester.tap(find.byTooltip(tr('app.signOut')));
      await tester.pumpAndSettle();
      await tester.tap(find.widgetWithText(TextButton, tr('app.signOut')));
      await tester.pumpAndSettle();
      expect(app.data.deleted, isTrue);
      expect(app.tokens.value, isNull);
    });

    testWidgets('an offline start is tried again when the app comes back', (tester) async {
      final app = signedIn();
      app.api.offline = true;
      await app.start(tester);
      expect(find.text(tr('app.network')), findsOneWidget);
      app.api.offline = false;
      for (final s in [
        AppLifecycleState.inactive,
        AppLifecycleState.hidden,
        AppLifecycleState.paused,
        AppLifecycleState.hidden,
        AppLifecycleState.inactive,
        AppLifecycleState.resumed,
      ]) {
        tester.binding.handleAppLifecycleStateChanged(s);
      }
      await tester.pumpAndSettle();
      expect(find.text('Hello, Test Student'), findsOneWidget);
    });
  });
}
