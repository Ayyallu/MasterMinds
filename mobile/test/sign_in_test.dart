// US-66: one test or more per acceptance scenario.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

final _identifier = find.byKey(const Key('identifier'));
final _password = find.byKey(const Key('password'));
final _search = find.byKey(const Key('college-search'));
final _submit = find.byKey(const Key('sign-in'));

Future<void> _signIn(WidgetTester tester, String identifier, String password) async {
  await tester.enterText(_identifier, identifier);
  await tester.enterText(_password, password);
  await tester.pump();
  await tester.ensureVisible(_submit);
  await tester.tap(_submit);
  await tester.pumpAndSettle();
}

Future<void> _typeCollege(WidgetTester tester, String text) async {
  await tester.enterText(_search, text);
  await tester.pump(const Duration(milliseconds: 400));
  await tester.pumpAndSettle();
}

void main() {
  group('find my college', () {
    testWidgets('three letters search, a tap picks', (tester) async {
      final app = TestApp();
      await app.start(tester);

      await _typeCollege(tester, 'AB');
      expect(app.api.to('GET /public/colleges'), isEmpty);

      await _typeCollege(tester, 'pun');
      expect(app.api.to('GET /public/colleges').single.url.queryParameters, {'q': 'pun'});
      expect(find.text('ABC College'), findsOneWidget);
      expect(find.text('Pune'), findsOneWidget);

      await tester.tap(find.text('ABC College'));
      await tester.pumpAndSettle();
      expect(_search, findsNothing);
      expect(find.text(tr('picker.notYours')), findsOneWidget);
    });

    testWidgets('typing sends one search, not one per letter', (tester) async {
      final app = TestApp();
      await app.start(tester);
      for (final part in ['pun', 'pune', 'pune c']) {
        await tester.enterText(_search, part);
        await tester.pump(const Duration(milliseconds: 100));
      }
      await tester.pump(const Duration(milliseconds: 400));
      await tester.pumpAndSettle();
      expect(app.api.to('GET /public/colleges').single.url.queryParameters['q'], 'pune c');
    });

    testWidgets('no match and a refused search say so', (tester) async {
      final app = TestApp();
      app.api.on['GET /public/colleges'] = (_) => (200, <Object>[]);
      await app.start(tester);
      await _typeCollege(tester, 'xyz');
      expect(find.text(tr('picker.noMatch')), findsOneWidget);

      app.api.on['GET /public/colleges'] = (_) =>
          (429, {'detail': 'Too many searches; try again in a minute.'});
      await _typeCollege(tester, 'xyzz');
      expect(find.text('Too many searches; try again in a minute.'), findsOneWidget);
    });
  });

  group('student signs in', () {
    testWidgets('with roll number and college', (tester) async {
      final app = TestApp();
      await app.start(tester);
      await _typeCollege(tester, 'abc');
      await tester.tap(find.text('ABC College'));
      await tester.pumpAndSettle();
      await _signIn(tester, ' 23CS001 ', 'right-password');

      expect(app.api.bodyOf('POST /auth/login'), {
        'institution_code': 'ABC',
        'register_number': '23CS001',
        'password': 'right-password',
      });
      expect(app.api.to('GET /auth/me').single.headers['Authorization'], 'Bearer access-1');
      expect(find.text('Hello, Test Student'), findsOneWidget);
      expect(find.text('ABC College'), findsOneWidget);
      expect(app.tokens.value?.access, 'access-1');
      expect(app.tokens.value?.refresh, 'refresh-1');
      expect(app.settings.lastCollege?.code, 'ABC');
    });

    testWidgets('opens the college they signed in to, not the last one', (tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      app.api.student(
        me: {
          'roles_by_institution': {
            '1': ['student'],
            '2': ['student'],
          },
          'last_institution_id': 2,
          'colleges': [
            {'id': 2, 'code': 'XYZ', 'name': 'XYZ College'},
            {'id': 1, 'code': 'ABC', 'name': 'ABC College'},
          ],
        },
      );
      await app.start(tester);
      await _signIn(tester, '23CS001', 'pw');
      expect(find.text('ABC College'), findsOneWidget);
      expect(find.text('XYZ College'), findsNothing);
    });

    testWidgets('by email needs no college and does not remember one', (tester) async {
      final app = TestApp();
      await app.start(tester);
      expect(_search, findsOneWidget);
      await tester.enterText(_identifier, 'student@example.edu');
      await tester.pump();
      expect(_search, findsNothing);
      await _signIn(tester, 'student@example.edu', 'pw');
      expect(app.api.bodyOf('POST /auth/login'), {'email': 'student@example.edu', 'password': 'pw'});
      expect(find.text('Hello, Test Student'), findsOneWidget);
      expect(app.settings.lastCollege, isNull);
    });

    testWidgets('missing entries are asked for without a request', (tester) async {
      final app = TestApp();
      await app.start(tester);
      await _signIn(tester, '', '');
      expect(find.text(tr('app.enterIdentifier')), findsOneWidget);
      await _signIn(tester, '23CS001', 'pw');
      expect(find.text(tr('login.chooseCollege')), findsOneWidget);
      await _signIn(tester, 'a@example.edu', '');
      expect(find.text(tr('app.enterPassword')), findsOneWidget);
      expect(app.api.to('POST /auth/login'), isEmpty);
    });
  });

  group('remembered college', () {
    testWidgets('is already chosen and can be changed', (tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      await app.start(tester);
      expect(find.text('ABC College'), findsOneWidget);
      expect(_search, findsNothing);

      await tester.tap(find.text(tr('picker.notYours')));
      await tester.pumpAndSettle();
      expect(_search, findsOneWidget);
      expect(app.settings.lastCollege, isNull);
    });

    testWidgets('is forgotten when the server no longer has it', (tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      app.api.on['GET /public/colleges/ABC'] = (_) => (404, {'detail': 'College not found'});
      await app.start(tester);
      expect(find.text(tr('app.collegeGone')), findsOneWidget);
      expect(_search, findsOneWidget);
      expect(app.settings.lastCollege, isNull);
    });

    testWidgets('is kept when the phone is offline', (tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      app.api.offline = true;
      await app.start(tester);
      expect(find.text('ABC College'), findsOneWidget);
      expect(app.settings.lastCollege?.code, 'ABC');
    });
  });

  group('refused sign-in', () {
    for (final (name, status, message) in [
      ('wrong details', 401, 'Email/roll number or password is incorrect'),
      ('waiting for approval', 403, 'Account is not active'),
      ('too many tries', 429, 'Too many login attempts; try again later.'),
    ]) {
      testWidgets('$name: shows the server message, sends once', (tester) async {
        final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
        app.api.on['POST /auth/login'] = (_) => (status, {'detail': message});
        await app.start(tester);
        await _signIn(tester, '23CS001', 'pw');
        await tester.pump(const Duration(minutes: 2));
        expect(find.text(message), findsOneWidget);
        expect(app.api.to('POST /auth/login'), hasLength(1));
        expect(app.tokens.value, isNull);
        expect(_submit, findsOneWidget);
        // What was typed is still there to correct.
        expect(tester.widget<TextField>(_identifier).controller!.text, '23CS001');
      });
    }

    testWidgets('offline says so and keeps the form', (tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      await app.start(tester);
      app.api.offline = true;
      await _signIn(tester, '23CS001', 'pw');
      expect(find.text(tr('app.network')), findsOneWidget);
    });

    testWidgets('a session that cannot be opened is ended', (tester) async {
      final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
      app.api.on['GET /auth/me'] = (_) => (500, {'detail': 'Internal error'});
      await app.start(tester);
      await _signIn(tester, '23CS001', 'pw');
      expect(find.text('Internal error'), findsOneWidget);
      expect(app.api.bodyOf('POST /auth/logout'), {'refresh_token': 'refresh-1'});
      expect(app.tokens.value, isNull);
    });
  });

  group('not in this release', () {
    testWidgets('staff are sent to the website and keep no session', (tester) async {
      final app = TestApp();
      app.api.student(
        me: {
          'roles_by_institution': {
            '1': ['teacher'],
          },
        },
      );
      await app.start(tester);
      await _signIn(tester, 'faculty@example.edu', 'pw');
      expect(find.text(tr('app.staffTitle')), findsOneWidget);
      expect(app.tokens.value, isNull);
      expect(app.api.bodyOf('POST /auth/logout'), {'refresh_token': 'refresh-1'});

      await tester.tap(find.text(tr('app.openWebsite')));
      await tester.pumpAndSettle();
      expect(app.opened.single.toString(), 'https://mm.example/login');

      await tester.tap(find.text(tr('app.backToSignIn')));
      await tester.pumpAndSettle();
      expect(_submit, findsOneWidget);
    });

    testWidgets('an account with a second factor is staff', (tester) async {
      final app = TestApp();
      app.api.on['POST /auth/login'] = (_) => (401, {'detail': 'MFA code required'});
      await app.start(tester);
      await _signIn(tester, 'admin@example.edu', 'pw');
      expect(find.text(tr('app.staffTitle')), findsOneWidget);
    });

    testWidgets('staff in one college who study in another sign in as a student', (tester) async {
      final app = TestApp();
      app.api.student(
        me: {
          'roles_by_institution': {
            '1': ['student'],
            '2': ['institution_admin'],
          },
          'last_institution_id': 2,
          'colleges': [
            {'id': 1, 'code': 'ABC', 'name': 'ABC College'},
            {'id': 2, 'code': 'XYZ', 'name': 'XYZ College'},
          ],
        },
      );
      await app.start(tester);
      await _signIn(tester, 'both@example.edu', 'pw');
      expect(find.text('ABC College'), findsOneWidget);
    });

    testWidgets('a reset password is replaced on the website', (tester) async {
      final app = TestApp()..canOpen = false;
      app.api.student(me: {'must_change_password': true});
      await app.start(tester);
      await _signIn(tester, 'student@example.edu', 'pw');
      expect(find.text(tr('app.passwordTitle')), findsOneWidget);
      expect(app.tokens.value, isNull);
      await tester.tap(find.text(tr('app.openWebsite')));
      await tester.pumpAndSettle();
      expect(find.textContaining('https://mm.example/login'), findsOneWidget); // no browser
    });
  });

  group('opening the app again', () {
    testWidgets('goes straight to the home screen', (tester) async {
      final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
      await app.start(tester);
      expect(find.text('Hello, Test Student'), findsOneWidget);
    });

    testWidgets('an ended session asks to sign in again', (tester) async {
      final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
      app.api.on['GET /auth/me'] = (_) => (401, {'detail': 'Token expired'});
      app.api.on['POST /auth/refresh'] = (_) => (401, {'detail': 'Refresh token expired'});
      await app.start(tester);
      expect(find.text(tr('login.sessionExpired')), findsOneWidget);
      expect(app.tokens.value, isNull);
    });

    testWidgets('offline keeps the session and can be tried again', (tester) async {
      final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
      app.api.offline = true;
      await app.start(tester);
      expect(find.text(tr('app.network')), findsOneWidget);
      expect(app.tokens.value, isNotNull);
      app.api.offline = false;
      await tester.tap(find.text(tr('app.retry')));
      await tester.pumpAndSettle();
      expect(find.text('Hello, Test Student'), findsOneWidget);
    });

    testWidgets('a new installation does not reuse an old session', (tester) async {
      final app = TestApp(settings: MemorySettings(firstRun: true))
        ..tokens.value = const Tokens(access: 'old', refresh: 'old');
      await app.start(tester);
      expect(_submit, findsOneWidget);
      expect(app.tokens.value, isNull);
      expect(app.api.to('GET /auth/me'), isEmpty);
    });
  });

  testWidgets('sign out ends the session here and on the server', (tester) async {
    final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
    await app.start(tester);
    await tester.tap(find.byTooltip(tr('app.signOut')));
    await tester.pumpAndSettle();
    expect(_submit, findsOneWidget);
    expect(app.tokens.value, isNull);
    expect(app.api.bodyOf('POST /auth/logout'), {'refresh_token': 'r'});
  });

  testWidgets('sign out works offline', (tester) async {
    final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
    await app.start(tester);
    app.api.offline = true;
    await tester.tap(find.byTooltip(tr('app.signOut')));
    await tester.pumpAndSettle();
    expect(_submit, findsOneWidget);
    expect(app.tokens.value, isNull);
  });

  group('everyone can use it', () {
    for (final brightness in Brightness.values) {
      testWidgets('contrast, labels and touch size (${brightness.name})', (tester) async {
        tester.platformDispatcher.platformBrightnessTestValue = brightness;
        addTearDown(tester.platformDispatcher.clearPlatformBrightnessTestValue);
        final semantics = tester.ensureSemantics();
        final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
        app.api.on['POST /auth/login'] = (_) =>
            (401, {'detail': 'Email/roll number or password is incorrect'});
        await app.start(tester);
        await _signIn(tester, '23CS001', 'pw');
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
        semantics.dispose();
      });
    }

    testWidgets('a 360 dp phone with the largest text', (tester) async {
      tester.view.physicalSize = const Size(360, 640);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final app = TestApp();
      await app.start(tester); // an overflow fails the test
      await _typeCollege(tester, 'abc');
      await tester.ensureVisible(find.text('ABC College'));
      await tester.tap(find.text('ABC College'));
      await tester.pumpAndSettle();
      await _signIn(tester, '23CS001', 'pw');
      expect(find.text('Hello, Test Student'), findsOneWidget);
    });
  });
}
