// US-99: the Super Admin helps any user.
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'platform_support.dart';
import 'staff_support.dart';
import 'support.dart';

const _users = '/admin/users';

Map<String, Object?> _row({String status = 'active', List<String> roles = const ['teacher']}) => {
  'id': 21,
  'full_name': 'Meena Test',
  'email': 'meena@example.edu',
  'status': status,
  'is_super_admin': false,
  'platform_roles': <String>[],
  'colleges': [
    {
      'institution_id': 1,
      'code': 'ABC',
      'name': 'ABC College',
      'roll_number': null,
      'membership_status': 'active',
      'roles': roles,
    },
  ],
};

void main() {
  Future<TestApp> open(WidgetTester tester, {Map<String, Object?>? row}) async {
    final app = platformApp();
    app.api.on['GET $_users'] = (_) => (
      200,
      {
        'items': [row ?? _row()],
        'total': 51,
        'page': 1,
        'page_size': 50,
        'pages': 2,
      },
    );
    await app.start(tester);
    await app.go(tester, '/platform/users');
    await type(tester, 'Name, email or roll number', 'mee');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Search'));
    await scrollTo(tester, find.text('Meena Test'));
    return app;
  }

  Future<void> reason(WidgetTester tester, String button) async {
    await tester.enterText(find.byType(TextField).last, 'Asked by phone');
    await tapOn(tester, find.widgetWithText(FilledButton, button));
  }

  testWidgets('search needs two characters or a filter', (tester) async {
    final app = platformApp();
    await app.start(tester);
    await app.go(tester, '/platform/users');
    await type(tester, 'Name, email or roll number', 'm');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Search'));
    expect(find.text('Enter at least 2 characters to search'), findsOneWidget);
    expect(app.api.to('GET $_users'), isEmpty);
  });

  testWidgets('a user is found by name, college and role, page by page', (tester) async {
    final app = await open(tester);
    expect(find.textContaining('ABC · Faculty'), findsOneWidget);
    await scrollTo(tester, find.byTooltip('Next'));
    await tapOn(tester, find.byTooltip('Next'));
    expect(app.api.to('GET $_users').last.url.queryParameters, {'q': 'mee', 'page': '2'});
    await tester.drag(find.byType(ListView), const Offset(0, 3000));
    await tester.pumpAndSettle();
    await choose(tester, 'College', 'XYZ College (XYZ)');
    await choose(tester, 'Role', 'Student');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Search'));
    expect(app.api.to('GET $_users').last.url.queryParameters, {
      'q': 'mee',
      'institution_id': '2',
      'role': 'student',
      'page': '1',
    });
  });

  testWidgets('an account is disabled with a reason', (tester) async {
    final app = await open(tester);
    app.api.on['POST $_users/21/disable'] = (_) => (200, _row(status: 'disabled'));
    await more(tester, 'Disable');
    expect(find.textContaining('signed out everywhere at once'), findsOneWidget);
    await reason(tester, 'Disable account');
    expect(app.api.bodyOf('POST $_users/21/disable'), {'reason': 'Asked by phone'});
    expect(app.api.to('GET $_users'), hasLength(2)); // loaded again
  });

  testWidgets('a disabled account can only be enabled', (tester) async {
    final app = await open(tester, row: _row(status: 'disabled'));
    app.api.on['POST $_users/21/enable'] = (_) => (200, _row());
    await tapOn(tester, find.byTooltip('More actions'));
    expect(find.text('Send access link'), findsNothing);
    await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, 'Enable'));
    await reason(tester, 'Enable account');
    expect(app.api.to('POST $_users/21/enable'), hasLength(1));
  });

  testWidgets('an access link that could not be emailed is shown once', (tester) async {
    final app = await open(tester);
    app.api.on['POST $_users/21/access-link'] = (_) =>
        (200, {'email_sent': false, 'token': 'one-time', 'expires_at': '2027-01-03T00:00:00Z'});
    await more(tester, 'Send access link');
    expect(app.api.to('POST $_users/21/access-link'), isEmpty);
    await tapOn(tester, find.widgetWithText(FilledButton, 'Send access link'));
    expect(find.text('https://mm.example/reset-password?token=one-time'), findsOneWidget);
    await tapOn(tester, find.text('Done'));
    expect(find.textContaining('one-time'), findsNothing);
  });

  testWidgets('a password is reset with a reason', (tester) async {
    final app = await open(tester);
    app.api.on['POST $_users/21/reset-password'] = (_) =>
        (200, {'email_sent': true, 'sent_to': 'meena@example.edu'});
    await more(tester, 'Reset password');
    await reason(tester, 'Reset password');
    expect(app.api.bodyOf('POST $_users/21/reset-password'), {'reason': 'Asked by phone'});
  });

  testWidgets('roles change, but not those of the last College Admin', (tester) async {
    final app = await open(tester, row: _row(roles: ['institution_admin']));
    app.api.on['PUT $_users/21/roles'] = (_) => (409, {'detail': 'This is the last College Admin'});
    await more(tester, 'Change roles');
    await tapOn(tester, find.widgetWithText(CheckboxListTile, 'College Admin'));
    await tapOn(tester, find.text('Save roles'));
    expect(find.text('Choose at least one role.'), findsOneWidget);
    await tapOn(tester, find.widgetWithText(CheckboxListTile, 'Faculty'));
    await reason(tester, 'Save roles');
    expect(app.api.bodyOf('PUT $_users/21/roles'), {
      'institution_id': 1,
      'roles': ['teacher'],
      'reason': 'Asked by phone',
    });
    expect(find.text('This is the last College Admin'), findsOneWidget);
  });

  group('a new user', () {
    const path = '/admin/institutions/1/users';
    Future<TestApp> open(WidgetTester tester) async {
      final app = platformApp();
      app.api.on['GET /admin/institutions/1/user-options'] = (_) => (
        200,
        {
          'departments': [
            {'id': 4, 'name': 'Computer Science', 'code': 'CSE'},
          ],
          'programmes': [
            {
              'id': 5,
              'code': 'BTCSE',
              'name': 'B.Tech CSE',
              'semesters': 8,
              'batches': [
                {
                  'id': 6,
                  'name': '2025-29',
                  'current_semester': 3,
                  'sections': [
                    {'id': 7, 'name': 'A'},
                  ],
                },
              ],
            },
          ],
        },
      );
      await app.start(tester);
      await app.go(tester, '/platform/colleges');
      await more(tester, 'Add user');
      return app;
    }

    testWidgets('staff with roles and a department', (tester) async {
      final app = await open(tester);
      app.api.on['POST $path'] = (_) =>
          (201, {'full_name': 'Ravi Test', 'email_sent': true, 'sent_to': 'ravi@example.edu'});
      await type(tester, 'Full name', 'Ravi Test');
      await tapOn(tester, find.text('Create user'));
      expect(find.text('Staff accounts need an email address.'), findsOneWidget);
      await type(tester, 'Email', 'ravi@example.edu');
      await tapOn(tester, find.text('College Admin'));
      await choose(tester, 'Department (optional)', 'Computer Science');
      await tapOn(tester, find.text('Create user'));
      expect(app.api.bodyOf('POST $path'), {
        'full_name': 'Ravi Test',
        'email': 'ravi@example.edu',
        'roles': ['teacher', 'institution_admin'],
        'central_reviewer': false,
        'department_id': 4,
      });
      expect(find.text('A set-password email was sent to ravi@example.edu.'), findsOneWidget);
    });

    testWidgets('a student gets a link that is shown once', (tester) async {
      final app = await open(tester);
      app.api.on['POST $path'] = (_) => (
        201,
        {
          'full_name': 'Asha Test',
          'email_sent': false,
          'token': 'student-link',
          'roll_number': '25CS001',
          'institution_code': 'ABC',
        },
      );
      await tapOn(tester, find.text('Student'));
      await type(tester, 'Full name', 'Asha Test');
      await type(tester, 'Roll number', '25CS001');
      await tapOn(tester, find.text('Create user'));
      expect(find.textContaining('choose programme, batch and section'), findsOneWidget);
      await choose(tester, 'Programme', 'BTCSE B.Tech CSE');
      await choose(tester, 'Batch', '2025-29');
      await choose(tester, 'Section', RegExp(r'^A$'));
      await tapOn(tester, find.text('Create user'));
      expect(app.api.bodyOf('POST $path'), {
        'full_name': 'Asha Test',
        'email': null,
        'roles': ['student'],
        'roll_number': '25CS001',
        'programme_id': 5,
        'batch_id': 6,
        'section_id': 7,
        'current_semester': null,
      });
      expect(find.textContaining('student-link'), findsOneWidget);
      expect(find.textContaining('college code ABC and roll number 25CS001'), findsOneWidget);
    });
  });

  testWidgets('a staff file is checked first and then imported', (tester) async {
    final app = platformApp();
    const path = '/admin/institutions/1/import';
    app.api.on['POST $path'] = (r) => (
      200,
      {
        'kind': 'staff',
        'committed': (jsonDecode(r.body) as Map)['commit'],
        'valid_rows': 2,
        'created': 2,
        'updated': 0,
        'error_rows': 1,
        'emails_sent': 1,
        'emails_not_sent': 1,
        'errors': [
          {'row': 4, 'message': 'This email belongs to a student'},
        ],
      },
    );
    app.files.chosen = (name: 'staff.csv', bytes: Uint8List.fromList(utf8.encode('full_name,email\n')));
    await app.start(tester);
    await app.go(tester, '/platform/colleges');
    await more(tester, 'Import users');
    await tapOn(tester, find.text('Staff (faculty and college admins)'));
    await tapOn(tester, find.text('Choose a file'));
    await tapOn(tester, find.text('Check file'));
    expect(app.api.bodyOf('POST $path'), {'csv_text': 'full_name,email\n', 'commit': false, 'kind': 'staff'});
    await tapOn(tester, find.text('Import 2 valid row(s)'));
    expect(app.api.bodyOf('POST $path')['commit'], isTrue);
    await scrollTo(tester, find.textContaining('did not get a set-password email'));
    await scrollTo(tester, find.textContaining('This email belongs to a student'));
  });
}
