// US-68: change, replace or recover a password.
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:go_router/go_router.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/auth/password_screens.dart';
import 'package:masterminds_app/features/auth/session.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

Future<void> _fill(WidgetTester tester, Map<String, String> fields, String button) async {
  for (final MapEntry(:key, :value) in fields.entries) {
    await tester.enterText(find.byKey(Key(key)), value);
  }
  await _tap(tester, find.byKey(Key(button)));
}

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

TestApp _signedIn() => TestApp(settings: MemorySettings(lastCollege: abcCollege))
  ..tokens.value = const Tokens(access: 'a', refresh: 'r')
  ..api.on['POST /auth/password/change'] = (_) => (204, null);

ProviderContainer _container(WidgetTester tester) =>
    ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)));

const _change = {
  'current-password': 'old-password',
  'new-password': 'new-password-1',
  'repeat-password': 'new-password-1',
};

void main() {
  group('change my password', () {
    Future<TestApp> open(WidgetTester tester) async {
      final app = _signedIn();
      await app.start(tester);
      _container(tester).read(routerProvider).go('/student/password');
      await tester.pumpAndSettle();
      return app;
    }

    testWidgets('keeps this phone signed in', (tester) async {
      final app = await open(tester);
      await _fill(tester, _change, 'save-password');
      expect(app.api.bodyOf('POST /auth/password/change'), {
        'current_password': 'old-password',
        'new_password': 'new-password-1',
      });
      // This is how the server knows which session to keep.
      expect(app.api.to('POST /auth/password/change').single.headers['Cookie'], 'mm_refresh=r');
      expect(find.text(tr('password.updated')), findsOneWidget);
      expect(find.text('Welcome, Test'), findsOneWidget);
      expect(app.tokens.value?.refresh, 'r');
    });

    testWidgets('no other request carries the refresh token', (tester) async {
      final app = await open(tester);
      expect(app.api.requests.where((r) => r.headers.containsKey('Cookie')), isEmpty);
    });

    testWidgets('after a refresh the new session is the one to keep', (tester) async {
      final app = await open(tester);
      app.api.on['POST /auth/password/change'] = (r) =>
          r.headers['Authorization'] == 'Bearer a2' ? (204, null) : (401, {'detail': 'Token expired'});
      app.api.on['POST /auth/refresh'] = (_) => (200, {'access_token': 'a2', 'refresh_token': 'r2'});
      await _fill(tester, _change, 'save-password');
      expect(app.api.to('POST /auth/password/change').last.headers['Cookie'], 'mm_refresh=r2');
    });

    testWidgets('a wrong current password is explained and can be corrected', (tester) async {
      final app = await open(tester);
      app.api.on['POST /auth/password/change'] = (_) => (400, {'detail': 'Current password is incorrect'});
      await _fill(tester, _change, 'save-password');
      expect(find.text('Current password is incorrect'), findsOneWidget);
      expect(app.tokens.value, isNotNull);
    });

    testWidgets('length and repetition are checked before sending', (tester) async {
      final app = await open(tester);
      await _fill(tester, {..._change, 'new-password': 'short', 'repeat-password': 'short'}, 'save-password');
      expect(find.text(tr('app.passwordLength')), findsOneWidget);
      final long = 'x' * 129;
      await _fill(tester, {..._change, 'new-password': long, 'repeat-password': long}, 'save-password');
      expect(find.text(tr('app.passwordLength')), findsOneWidget);
      await _fill(tester, {..._change, 'repeat-password': 'different-1'}, 'save-password');
      expect(find.text(tr('password.mismatch')), findsOneWidget);
      expect(app.api.to('POST /auth/password/change'), isEmpty);
    });
  });

  group('a new password is required', () {
    testWidgets('after signing in, only that screen is open', (tester) async {
      final app = _signedIn();
      app.api.student(me: {'must_change_password': true});
      await app.start(tester);
      expect(find.text(tr('mustChange.title')), findsOneWidget);
      _container(tester).read(routerProvider).go('/student');
      await tester.pumpAndSettle();
      expect(find.text(tr('mustChange.title')), findsOneWidget);

      app.api.on['POST /auth/password/change'] = (_) {
        app.api.student();
        return (204, null);
      };
      await _fill(tester, _change, 'save-password');
      expect(find.text('Welcome, Test'), findsOneWidget);
    });

    testWidgets('a reset while the app is open leads there and back', (tester) async {
      final app = _signedIn();
      await app.start(tester);
      _container(tester).read(routerProvider).go('/student?tab=results');
      await tester.pumpAndSettle();
      app.api.student(me: {'must_change_password': true});
      app.api.on['GET /x'] = (_) => (403, {'detail': 'refused'});
      await _container(tester).read(sessionApiProvider).get('/x').then((_) {}, onError: (_) {});
      await tester.pumpAndSettle();
      expect(find.text(tr('mustChange.title')), findsOneWidget);

      app.api.on['POST /auth/password/change'] = (_) {
        app.api.student();
        return (204, null);
      };
      await _fill(tester, _change, 'save-password');
      expect('${_container(tester).read(routerProvider).state.uri}', '/student?tab=results');
    });

    testWidgets('any other 403 changes nothing', (tester) async {
      final app = _signedIn();
      await app.start(tester);
      app.api.on['GET /x'] = (_) => (403, {'detail': 'refused'});
      await _container(tester).read(sessionApiProvider).get('/x').then((_) {}, onError: (_) {});
      await tester.pumpAndSettle();
      expect(find.text('Welcome, Test'), findsOneWidget);
    });

    testWidgets('signing out is possible', (tester) async {
      final app = _signedIn();
      app.api.student(me: {'must_change_password': true});
      await app.start(tester);
      await _tap(tester, find.text(tr('common.signOut')));
      expect(find.byKey(const Key('sign-in')), findsOneWidget);
      expect(app.tokens.value, isNull);
    });
  });

  group('forgot password', () {
    Future<TestApp> open(WidgetTester tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      app.api.on['POST /auth/password/reset-request'] = (_) => (202, {'status': 'accepted'});
      await app.start(tester);
      await _tap(tester, find.text(tr('forgotPassword.forgotYourPassword')));
      return app;
    }

    testWidgets('shows one message for every address', (tester) async {
      final app = await open(tester);
      await _fill(tester, {'email': ' student@example.edu '}, 'send-link');
      expect(app.api.bodyOf('POST /auth/password/reset-request'), {'email': 'student@example.edu'});
      expect(find.text(tr('forgotPassword.ifAnAccountExistsFor')), findsOneWidget);
    });

    testWidgets('tells students without an email whom to ask', (tester) async {
      final app = await open(tester);
      expect(find.text(tr('forgotPassword.studentsWhoSignInWith')), findsOneWidget);
      await _fill(tester, {'email': '23CS001'}, 'send-link');
      expect(find.text(tr('app.enterEmail')), findsOneWidget);
      expect(app.api.to('POST /auth/password/reset-request'), isEmpty);
    });

    testWidgets('too many requests are explained', (tester) async {
      final app = await open(tester);
      app.api.on['POST /auth/password/reset-request'] = (_) =>
          (429, {'detail': 'Too many reset requests; try again later.'});
      await _fill(tester, {'email': 'a@example.edu'}, 'send-link');
      expect(find.text('Too many reset requests; try again later.'), findsOneWidget);
    });

    testWidgets('back returns to signing in', (tester) async {
      await open(tester);
      await _tap(tester, find.byType(BackButton));
      expect(find.byKey(const Key('sign-in')), findsOneWidget);
    });
  });

  group('reset link', () {
    const fields = {'new-password': 'new-password-1', 'repeat-password': 'new-password-1'};

    Future<TestApp> open(WidgetTester tester, Reply reply) async {
      final app = TestApp();
      app.api.on['POST /auth/password/reset-confirm'] = (_) => reply;
      await app.start(tester);
      tester.element(find.byKey(const Key('sign-in'))).go('/login/reset-password');
      await tester.pumpAndSettle();
      return app;
    }

    testWidgets('a pasted link sets the password', (tester) async {
      final app = await open(tester, (204, null));
      await _fill(tester, {
        'code': 'https://mm.example/reset-password?token=abc-123',
        ...fields,
      }, 'set-password');
      expect(app.api.bodyOf('POST /auth/password/reset-confirm'), {
        'token': 'abc-123',
        'new_password': 'new-password-1',
      });
      await _tap(tester, find.text(tr('resetPassword.signIn')));
      expect(find.byKey(const Key('identifier')), findsOneWidget);
    });

    testWidgets('a used link says so and leads to a new one', (tester) async {
      await open(tester, (401, {'detail': 'Invalid or used reset token'}));
      expect(find.text(tr('app.newLink')), findsNothing);
      await _fill(tester, {'code': 'abc', ...fields}, 'set-password');
      expect(find.text('Invalid or used reset token'), findsOneWidget);
      await _tap(tester, find.text(tr('app.newLink')));
      expect(find.byKey(const Key('send-link')), findsOneWidget);
    });

    test('code or link', () {
      expect(resetCode(' abc_-1 '), 'abc_-1');
      expect(resetCode('https://x.example/reset-password#token=abc'), 'abc');
      expect(resetCode('https://x.example/reset-password?a=1&token=abc&b=2'), 'abc');
    });
  });

  for (final brightness in Brightness.values) {
    testWidgets('everyone can use the forms (${brightness.name}, 360 dp, large text)', (tester) async {
      tester.platformDispatcher.platformBrightnessTestValue = brightness;
      tester.platformDispatcher.textScaleFactorTestValue = 1.5;
      tester.view.physicalSize = const Size(360, 800);
      tester.view.devicePixelRatio = 1;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      final semantics = tester.ensureSemantics();
      final app = TestApp();
      await app.start(tester);
      for (final page in ['/login/forgot-password', '/login/reset-password']) {
        _container(tester).read(routerProvider).go(page);
        await tester.pumpAndSettle();
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      }
      semantics.dispose();
    });
  }
}
