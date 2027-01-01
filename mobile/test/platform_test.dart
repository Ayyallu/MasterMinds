// US-97 and US-98: the Super Admin signs in and manages colleges.
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/app.dart' show routerProvider;
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/auth/session.dart';
import 'package:material_ui/material_ui.dart';

import 'platform_support.dart';
import 'staff_support.dart';
import 'support.dart';

void main() {
  group('US-97 second factor', () {
    Future<TestApp> signIn(WidgetTester tester, {Map<String, Object?> me = const {}}) async {
      final app = platformApp(me: me)..tokens.value = null;
      final accepted = app.api.on['POST /auth/login']!;
      app.api.on['POST /auth/login'] = (r) {
        final body = jsonDecode(r.body) as Map<String, Object?>;
        return switch (body) {
          {'totp_code': '123456'} || {'recovery_code': 'aaaa-bbbb'} => accepted(r),
          {'totp_code': _} => (401, {'detail': 'Invalid MFA code'}),
          {'recovery_code': _} => (401, {'detail': 'Invalid or already used recovery code'}),
          _ => (401, {'detail': 'MFA code required'}),
        };
      };
      await app.start(tester);
      await tester.enterText(find.byKey(const Key('identifier')), 'root@example.edu');
      await tester.enterText(find.byKey(const Key('password')), 'synthetic-pass');
      await tapOn(tester, find.byKey(const Key('sign-in')));
      return app;
    }

    testWidgets('the code of the authenticator is asked for, and a wrong one explained', (tester) async {
      final app = await signIn(tester);
      expect(find.text('Multi-factor authentication'), findsOneWidget);
      await tapOn(tester, find.byKey(const Key('sign-in')));
      expect(find.text('Enter the code'), findsOneWidget);
      await type(tester, 'Authenticator code', '000000');
      await tapOn(tester, find.byKey(const Key('sign-in')));
      expect(find.text('Invalid MFA code'), findsOneWidget);
      expect(app.tokens.value, isNull);
      app.api.on['POST /auth/login'] = (_) => (429, {'detail': 'Too many wrong codes. Try again later.'});
      await type(tester, 'Authenticator code', '000001');
      await tapOn(tester, find.byKey(const Key('sign-in')));
      expect(find.text('Too many wrong codes. Try again later.'), findsOneWidget);
    });

    testWidgets('the right code opens the platform', (tester) async {
      final app = await signIn(tester);
      await type(tester, 'Authenticator code', '123456');
      await tapOn(tester, find.byKey(const Key('sign-in')));
      expect(find.text('Platform overview'), findsOneWidget);
      expect(app.tokens.value, isNotNull);
    });

    testWidgets('a recovery code works instead, once', (tester) async {
      final app = await signIn(tester);
      await tapOn(tester, find.text('Lost your authenticator? Use a recovery code'));
      await type(tester, 'Recovery code', 'used-code');
      await tapOn(tester, find.byKey(const Key('sign-in')));
      expect(find.text('Invalid or already used recovery code'), findsOneWidget);
      await type(tester, 'Recovery code', 'aaaa-bbbb');
      await tapOn(tester, find.byKey(const Key('sign-in')));
      expect(app.api.bodyOf('POST /auth/login'), {
        'email': 'root@example.edu',
        'password': 'synthetic-pass',
        'recovery_code': 'aaaa-bbbb',
      });
      expect(find.text('Platform overview'), findsOneWidget);
    });

    testWidgets('without a second factor only its set-up is open', (tester) async {
      final app = platformApp(me: {'mfa_enabled': false, 'mfa_setup_required': true});
      const uri = 'otpauth://totp/MasterMinds:root?secret=SYNTHETICKEY&issuer=MasterMinds';
      app.api
        ..on['POST /auth/mfa/setup'] = ((_) => (200, {'secret': 'SYNTHETICKEY', 'otpauth_uri': uri}))
        ..on['POST /auth/mfa/enable'] = ((_) {
          app.api.superAdmin();
          return (
            200,
            {
              'recovery_codes': ['code-1', 'code-2'],
            },
          );
        });
      await app.start(tester);
      await app.go(tester, '/platform/colleges');
      expect(app.api.to('GET /admin/institutions'), isEmpty);
      await tapOn(tester, find.text('Set up authenticator'));
      expect(find.text('SYNTHETICKEY'), findsOneWidget);
      await tapOn(tester, find.text('Open my authenticator app'));
      expect('${app.opened.single}', uri);
      await type(tester, 'Verification code', '123456');
      await tapOn(tester, find.text('Enable MFA'));
      expect(find.text('code-1\ncode-2'), findsOneWidget);
      await tapOn(tester, find.text('Save as a file'));
      expect(utf8.decode(app.files.shared.single.bytes), contains('code-2'));
      final go = find.widgetWithText(FilledButton, 'Continue to MasterMinds');
      await scrollTo(tester, go);
      expect(tester.widget<FilledButton>(go).onPressed, isNull);
      await tapOn(tester, find.text('I have saved my recovery codes'));
      await tapOn(tester, go);
      expect(find.text('Platform overview'), findsOneWidget);
      expect(app.data.saved.values.join(), isNot(contains('code-1')));
    });

    testWidgets('new recovery codes, and help for a colleague', (tester) async {
      final app = platformApp();
      app.api
        ..on['POST /auth/mfa/recovery-codes'] = ((_) => (
          200,
          {
            'recovery_codes': ['new-1'],
          },
        ))
        ..on['GET /auth/super-admins'] = ((_) => (
          200,
          [
            {'id': 7, 'full_name': 'Root Test', 'email': null, 'mfa_enabled': true, 'recovery_codes_left': 9},
            {
              'id': 8,
              'full_name': 'Other Admin',
              'email': 'other@example.edu',
              'mfa_enabled': true,
              'recovery_codes_left': 0,
            },
          ],
        ))
        ..on['POST /auth/super-admins/8/mfa-reset'] = ((_) => (204, null));
      await app.start(tester);
      await app.go(tester, '/platform/settings');
      await tapOn(tester, find.text('New recovery codes'));
      await type(tester, 'Authenticator code', '123456');
      await tapOn(tester, find.text('Create new codes'));
      expect(find.text('new-1'), findsOneWidget);
      await tapOn(tester, find.text('I have saved my recovery codes'));
      await tapOn(tester, find.text('Done'));

      await tapOn(tester, find.text('Super Admins'));
      expect(find.text('Root Test (you)'), findsOneWidget);
      await tapOn(tester, find.text('Reset MFA')); // only the colleague has it
      await tester.enterText(find.byType(TextField).last, 'Lost phone');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Reset MFA'));
      expect(app.api.bodyOf('POST /auth/super-admins/8/mfa-reset'), {'reason': 'Lost phone'});
      expect(find.textContaining('MFA reset for Other Admin'), findsOneWidget);
    });

    testWidgets('a colleague resets my second factor while I work', (tester) async {
      final app = platformApp();
      await app.start(tester);
      app.api
        ..on['GET /admin/institutions'] = ((_) => (403, {'detail': 'Set up MFA first'}))
        ..superAdmin({'mfa_enabled': false, 'mfa_setup_required': true});
      await app.go(tester, '/platform/colleges');
      expect(find.text('Set up authenticator'), findsOneWidget);
    });
  });

  test('a Super Admin never works as staff of a college', () {
    final me = Me.fromJson({
      'id': 1,
      'full_name': 'Root',
      'is_super_admin': true,
      'colleges': [abcMe],
      'roles_by_institution': {
        '1': ['teacher'],
      },
    });
    expect(me.collegeToOpen(), isNull);
    expect(Me.fromJson(me.toJson()).isSuperAdmin, isTrue);
  });

  group('US-98 colleges', () {
    testWidgets('home shows what needs attention', (tester) async {
      final app = platformApp();
      await app.start(tester);
      expect(find.bySemanticsLabel('Active colleges: 3'), findsOneWidget);
      expect(find.bySemanticsLabel('Pending registrations: 1'), findsOneWidget);
      await scrollTo(tester, find.text('AI budget used: 85.5%'));
      await scrollTo(tester, find.text('Institution disabled'));
      expect(app.container(tester).read(sessionProvider), isA<SignedInPlatform>());
      await app.go(tester, '/staff/exams');
      // No page of another role.
      final router = app.container(tester).read(routerProvider);
      expect(router.routerDelegate.currentConfiguration.uri.path, '/platform');
    });

    testWidgets('a request is approved, and the password shown once', (tester) async {
      final app = platformApp();
      app.api.on['POST /admin/registrations/5/approve'] = (_) => (
        200,
        {
          'admin_email': 'head@example.edu',
          'admin_temp_password': 'once-only',
          'admin_setup_email_sent': false,
        },
      );
      await app.start(tester);
      await app.go(tester, '/platform/requests');
      await tapOn(tester, find.text('Approve'));
      await type(tester, 'Admin email', 'head@example.edu');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Approve').last);
      expect(app.api.bodyOf('POST /admin/registrations/5/approve'), {
        'admin_full_name': 'Asha Test',
        'admin_email': 'head@example.edu',
      });
      expect(find.text('once-only'), findsOneWidget);
      await tapOn(tester, find.text('Done'));
      expect(find.text('once-only'), findsNothing);
    });

    testWidgets('a request is rejected with a reason', (tester) async {
      final app = platformApp();
      app.api.on['POST /admin/registrations/5/reject'] = (_) => (204, null);
      await app.start(tester);
      await app.go(tester, '/platform/requests');
      await tapOn(tester, find.text('Reject'));
      await tester.enterText(find.byType(TextField).last, 'Duplicate code');
      await tapOn(tester, find.text('Reject request'));
      expect(app.api.bodyOf('POST /admin/registrations/5/reject'), {'reason': 'Duplicate code'});
    });

    testWidgets('a college is disabled only after a yes, and found by its city', (tester) async {
      final app = platformApp();
      app.api.on['POST /admin/institutions/1/disable'] = (_) => (200, <String, Object?>{});
      await app.start(tester);
      await app.go(tester, '/platform/colleges');
      await tester.enterText(find.byType(TextField), 'chennai');
      await tester.pumpAndSettle();
      expect(find.text('XYZ College'), findsOneWidget);
      expect(find.text('ABC College'), findsNothing);
      await tester.enterText(find.byType(TextField), 'abc');
      await tester.pumpAndSettle();
      await more(tester, 'Disable');
      expect(find.textContaining('open sessions stop at once'), findsOneWidget);
      expect(app.api.to('POST /admin/institutions/1/disable'), isEmpty);
      await tapOn(tester, find.widgetWithText(FilledButton, 'Disable'));
      expect(app.api.to('POST /admin/institutions/1/disable'), hasLength(1));
    });

    testWidgets('a logo of at most 1 MB', (tester) async {
      final app = platformApp();
      app.api.on['PUT /institutions/1/logo'] = (_) => (200, <String, Object?>{});
      await app.start(tester);
      await app.go(tester, '/platform/colleges');
      app.files.chosen = (name: 'big.png', bytes: null);
      await more(tester, 'Add logo');
      expect(find.text('Logo must be 1 MB or smaller.'), findsOneWidget);
      app.files.chosen = (name: 'logo.png', bytes: Uint8List.fromList([1, 2, 3]));
      await more(tester, 'Add logo');
      expect(app.api.to('PUT /institutions/1/logo'), hasLength(1));
    });

    testWidgets('a college is created with its first admin', (tester) async {
      final app = platformApp();
      app.api.on['POST /admin/institutions'] = (_) =>
          (201, {'admin_email': 'admin@example.edu', 'admin_setup_email_sent': true});
      await app.start(tester);
      await app.go(tester, '/platform/colleges');
      await tapOn(tester, find.text('New institution'));
      await tapOn(tester, find.text('Create institution'));
      expect(find.text('Fill in: Institution name'), findsOneWidget);
      for (final (label, value) in const [
        ('Institution name', 'New College'),
        ('Institution code', 'new1'),
        ('Official email', 'office@example.edu'),
        ('Phone', '+91 44 1234 5678'),
        ('Address line 1', '1 Test Road'),
        ('City', 'Pune'),
        ('State', 'MH'),
        ('Postal code', '411001'),
        ('Country', 'India'),
        ('Admin full name', 'Asha Test'),
        ('Admin email', 'admin@example.edu'),
      ]) {
        await scrollTo(tester, find.widgetWithText(TextField, label));
        await type(tester, label, value);
      }
      await tapOn(tester, find.text('Create institution'));
      expect(find.text('Fill in: Institution type'), findsOneWidget);
      await tester.drag(find.byType(Scrollable).first, const Offset(0, 3000));
      await tester.pumpAndSettle();
      await choose(tester, 'Institution type', 'College');
      await tapOn(tester, find.text('Create institution'));
      final body = app.api.bodyOf('POST /admin/institutions');
      expect(body['code'], 'NEW1');
      expect(body['institution_type'], 'college');
      expect(body['time_zone'], 'Asia/Kolkata');
      expect(body['admin_password'], isNull);
      expect(find.textContaining('We emailed admin@example.edu'), findsOneWidget);
    });

    testWidgets('an edit sends the whole profile back', (tester) async {
      final app = platformApp();
      app.api.on['PUT /admin/institutions/1'] = (_) => (200, <String, Object?>{});
      await app.start(tester);
      await app.go(tester, '/platform/colleges');
      await more(tester, 'Edit');
      await type(tester, 'Institution name', 'ABC Autonomous');
      await tapOn(tester, find.text('Save'));
      final body = app.api.bodyOf('PUT /admin/institutions/1');
      expect(body['name'], 'ABC Autonomous');
      expect(body['address_line1'], '1 Test Road');
      expect(body.containsKey('code'), isFalse);
      expect(find.text('Institutions'), findsOneWidget);
    });
  });

  test('the texts are in every language', () {
    for (final key in ['app.superAdmin', 'app.reviewer', 'app.noAuthenticator']) {
      expect(tr(key), isNot(key));
    }
  });
}
