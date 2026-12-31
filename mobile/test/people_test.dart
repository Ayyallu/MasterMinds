// US-93: students, registrations, staff and invitations.
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _students = '$base/students';

Map<String, Object?> _student(int id, String name, {Map<String, Object?> more = const {}}) => {
  'user_id': id,
  'roll_number': '21CS00$id',
  'full_name': name,
  'email': null,
  'status': 'active',
  'programme_id': 1,
  'programme_code': 'BECSE',
  'batch_id': 2,
  'batch': '2023-27',
  'section_id': 3,
  'section': 'A',
  'current_semester': 5,
  ...more,
};

Map<String, Object?> _page(List<Object?> items, {int? total, int page = 1}) => {
  'items': items,
  'total': total ?? items.length,
  'page': page,
  'page_size': 50,
};

Future<TestApp> _open(WidgetTester tester, String path, {void Function(FakeApi api)? on}) async {
  final app = staffApp('institution_admin');
  app.api.on['GET $_students'] = (_) => (200, _page([_student(1, 'Asha Test')]));
  app.api.on['GET $_students/options'] = (_) => (
    200,
    {
      'programmes': [
        {
          'id': 1,
          'code': 'BECSE',
          'name': 'Computer Science',
          'semesters': 8,
          'batches': [
            {
              'id': 2,
              'name': '2023-27',
              'current_semester': 5,
              'sections': [
                {'id': 3, 'name': 'A'},
                {'id': 4, 'name': 'B'},
              ],
            },
          ],
        },
      ],
    },
  );
  on?.call(app.api);
  await app.start(tester);
  await app.go(tester, path);
  return app;
}

Finder _inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));

Future<void> _more(WidgetTester tester, String item) async {
  await tapOn(tester, find.byTooltip('More actions').first);
  await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
}

Future<void> _choose(WidgetTester tester, String field, String value) async {
  await tapOn(tester, find.widgetWithText(PickField, field));
  await tapOn(tester, find.widgetWithText(ListTile, value));
}

Future<void> _enter(WidgetTester tester, String field, String text) async {
  await tester.enterText(find.widgetWithText(TextField, field), text);
  await tester.pump();
}

void main() {
  testWidgets('approves and rejects who registered', (tester) async {
    final app = await _open(tester, '/staff/students');
    app.api.on['POST $base/memberships/approve'] = (_) => (200, {'user_id': 5, 'status': 'active'});
    app.api.on['POST $base/memberships/reject'] = (_) => (409, {'detail': 'Already approved'});
    await tapOn(tester, find.widgetWithText(SubmitButton, 'Approve'));
    expect(app.api.bodyOf('POST $base/memberships/approve'), {'user_id': 5});
    expect(find.text('Student approved.'), findsOneWidget);
    expect(app.api.to('GET $base/members'), hasLength(2));

    await tapOn(tester, find.text('Reject'));
    expect(find.textContaining('will not be able to sign in'), findsOneWidget);
    expect(app.api.to('POST $base/memberships/reject'), isEmpty);
    await tapOn(tester, _inDialog('Reject'));
    expect(find.text('Already approved'), findsOneWidget);
  });

  testWidgets('finds students, 50 per page', (tester) async {
    final app = await _open(
      tester,
      '/staff/people',
      on: (api) =>
          api.on['GET $_students'] = (r) =>
              (200, _page([_student(1, 'Page ${r.url.queryParameters['page']}')], total: 51)),
    );
    expect(find.text('BECSE · 2023-27 · A · Semester 5'), findsOneWidget);
    await tapOn(tester, find.byTooltip('Next'));
    expect(find.text('Page 2'), findsOneWidget);
    expect(find.text('2 / 2'), findsOneWidget);

    await tester.enterText(find.byType(TextField), ' asha ');
    await tester.testTextInput.receiveAction(TextInputAction.search);
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Filters'));
    await _choose(tester, 'Programme', 'BECSE Computer Science');
    await _choose(tester, 'Batch', '2023-27');
    await _choose(tester, 'Section', 'B');
    await tapOn(tester, _inDialog('Find'));
    expect(app.api.to('GET $_students').last.url.queryParameters, {
      'q': 'asha',
      'programme_id': '1',
      'batch_id': '2',
      'section_id': '4',
      'page': '1',
    });
    expect(find.text('Filters (3)'), findsOneWidget);
  });

  testWidgets('adds a student; entries stay when the number is taken; the link is shown once', (
    tester,
  ) async {
    final app = await _open(tester, '/staff/people');
    var taken = true;
    app.api.on['POST $_students'] = (_) => taken
        ? (409, {'detail': 'This roll number is already used in this college'})
        : (201, {'user_id': 9, 'full_name': 'New Test', 'email_sent': false, 'token': 'one+time'});
    await tapOn(tester, find.text('Add student'));
    await tapOn(tester, _inDialog('Save'));
    expect(find.text('Enter a name.'), findsOneWidget);
    await _enter(tester, 'Full name', 'New Test');
    await _enter(tester, 'Roll number', '21CS009');
    await tapOn(tester, _inDialog('Save'));
    expect(find.text('Choose a programme, a batch and a section.'), findsOneWidget);
    await _choose(tester, 'Programme', 'BECSE Computer Science');
    await _choose(tester, 'Batch', '2023-27');
    await _choose(tester, 'Section', 'A');
    expect(find.text('Batch semester (5)'), findsOneWidget);
    await tapOn(tester, _inDialog('Save'));
    expect(find.text('This roll number is already used in this college'), findsOneWidget);
    expect(find.text('New Test'), findsOneWidget);

    taken = false;
    await tapOn(tester, _inDialog('Save'));
    expect(app.api.bodyOf('POST $_students'), {
      'full_name': 'New Test',
      'roll_number': '21CS009',
      'email': null,
      'programme_id': 1,
      'batch_id': 2,
      'section_id': 3,
      'current_semester': null,
    });
    const link = 'https://mm.example/reset-password?token=one%2Btime';
    expect(find.text(link), findsOneWidget);

    Object? copied;
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(SystemChannels.platform, (call) async {
      if (call.method == 'Clipboard.setData') copied = (call.arguments as Map)['text'];
      return null;
    });
    await tapOn(tester, find.text('Copy'));
    expect(copied, link);
    await tester.binding.handlePopRoute();
    await tester.pumpAndSettle();
    expect(find.text(link), findsOneWidget);
    await tapOn(tester, _inDialog('Done'));
    expect(find.text(link), findsNothing);
    expect('${app.data.saved}', isNot(contains('one+time')));
  });

  testWidgets('moves a student and says what needs attention', (tester) async {
    final app = await _open(tester, '/staff/people');
    app.api.on['PUT $_students/1'] = (_) =>
        (200, {'user_id': 1, 'stale_registrations': 2, 'offerings_not_registered': 1});
    await _more(tester, 'Edit');
    await _choose(tester, 'Section', 'B');
    await tapOn(tester, _inDialog('Save'));
    final body = app.api.bodyOf('PUT $_students/1');
    expect((body['section_id'], body['current_semester'], body['roll_number']), (4, 5, '21CS001'));
    expect(find.textContaining('Still registered in 2 course offering(s)'), findsOneWidget);
    expect(find.textContaining('Register new section students'), findsOneWidget);
  });

  testWidgets('a student of the old model has to be placed again', (tester) async {
    await _open(
      tester,
      '/staff/people',
      on: (api) => api.on['GET $_students'] = (_) => (
        200,
        _page([
          _student(1, 'Asha Test', more: {'programme_code': null, 'email': 'asha@example.edu'}),
        ]),
      ),
    );
    await _more(tester, 'Edit');
    expect(find.textContaining('placed by the data migration'), findsOneWidget);
    expect(find.text('Only the Super Admin can change an email that is already set.'), findsOneWidget);
    await tapOn(tester, _inDialog('Save'));
    expect(find.text('Choose a programme, a batch and a section.'), findsOneWidget);
  });

  testWidgets('resets with a new password, shown once', (tester) async {
    final app = await _open(tester, '/staff/people');
    app.api.on['POST $_students/1/reset-password'] = (_) =>
        (200, {'user_id': 1, 'method': 'set_by_admin', 'email_sent': false});
    await _more(tester, 'Reset password');
    await tapOn(tester, find.text('Set a new password now'));
    await tapOn(tester, find.text('Generate'));
    await tapOn(tester, _inDialog('Reset password'));
    expect(find.text('A reason is required'), findsOneWidget);
    await _enter(tester, 'Reason', 'Forgot it');
    await tapOn(tester, _inDialog('Reset password'));
    final body = app.api.bodyOf('POST $_students/1/reset-password');
    final password = body['new_password']! as String;
    expect(password, matches(RegExp(r'^[A-HJ-NP-Za-hjkmnp-z2-9]{12}$')));
    expect(body['reason'], 'Forgot it');
    expect(find.text(password), findsOneWidget);
    await tapOn(tester, _inDialog('Done'));
    expect(find.text(password), findsNothing);
  });

  testWidgets('resets with a link, and is refused during an exam', (tester) async {
    final app = await _open(tester, '/staff/people');
    app.api.on['POST $_students/1/reset-password'] = (_) =>
        (200, {'user_id': 1, 'method': 'link', 'email_sent': true, 'sent_to': 'asha@example.edu'});
    Future<void> reset() async {
      await _more(tester, 'Reset password');
      await _enter(tester, 'Reason', 'Forgot it');
      await tapOn(tester, _inDialog('Reset password'));
    }

    await reset();
    expect(app.api.bodyOf('POST $_students/1/reset-password'), {'reason': 'Forgot it'});
    expect(find.textContaining('emailed to asha@example.edu'), findsOneWidget);

    const message = 'This student is writing an exam.';
    app.api.on['POST $_students/1/reset-password'] = (_) => (409, {'detail': message});
    await reset();
    expect(find.text(message), findsOneWidget);
    expect(find.byType(AlertDialog), findsNothing);
  });

  testWidgets('extra time for all exams or one', (tester) async {
    final app = await _open(tester, '/staff/people');
    app.api.on['GET $base/accommodations'] = (_) => (
      200,
      [
        {'id': 6, 'exam_id': 1, 'exam_title': 'Live test', 'duration_minutes': 50, 'extra_percent': 25},
      ],
    );
    app.api.on['PUT $base/accommodations'] = (_) => (200, <String, Object?>{});
    app.api.on['DELETE $base/accommodations/6'] = (_) {
      app.api.on['GET $base/accommodations'] = (_) => (200, <Object>[]);
      return (204, null);
    };
    await _more(tester, 'Extra time');
    expect(find.text('Live test: +25% (13 min)'), findsOneWidget);
    await tapOn(tester, find.byTooltip('Remove extra time for Live test'));
    expect(find.text('No extra time.'), findsOneWidget);
    await _enter(tester, 'Extra time (%)', '201');
    await tapOn(tester, find.text('Save extra time'));
    expect(find.text('Enter extra time between 1 and 200 percent'), findsOneWidget);
    await _enter(tester, 'Extra time (%)', '50');
    await _choose(tester, 'Exam', 'Draft test');
    await tapOn(tester, find.text('Save extra time'));
    expect(app.api.bodyOf('PUT $base/accommodations'), {
      'student_user_id': 1,
      'exam_id': 5,
      'extra_percent': 50,
    });
    expect(find.byType(AlertDialog), findsNothing);
  });

  testWidgets('invites, sends again and revokes', (tester) async {
    Map<String, Object?> invitation(int id, String status) => {
      'id': id,
      'email': 'person$id@example.edu',
      'role': 'teacher',
      'register_number': null,
      'status': status,
      'expires_at': '2027-01-10T04:30:00Z',
      'created_by_name': 'Rao Kumar',
    };
    final app = await _open(
      tester,
      '/staff/invitations',
      on: (api) =>
          api.on['GET $base/invitations'] = (_) =>
              (200, [invitation(1, 'pending'), invitation(2, 'accepted')]),
    );
    expect(find.byTooltip('More actions'), findsOneWidget);

    app.api.on['POST $base/invitations'] = (_) => (201, {'id': 3, 'email': null, 'invitation_token': 'abc'});
    await tapOn(tester, find.text('Invite a member'));
    await _enter(tester, 'Email (optional)', 'new@example.edu');
    await tapOn(tester, _inDialog('Create invitation'));
    expect(app.api.bodyOf('POST $base/invitations'), {
      'role': 'teacher',
      'email': 'new@example.edu',
      'register_number': null,
    });
    expect(find.text('https://mm.example/invite?token=abc'), findsOneWidget);
    await tapOn(tester, _inDialog('Done'));

    app.api.on['POST $base/invitations/1/resend'] = (_) =>
        (200, {'id': 1, 'email': 'person1@example.edu', 'email_sent': true});
    await _more(tester, 'Re-send');
    expect(find.text('Invitation sent to person1@example.edu.'), findsOneWidget);

    app.api.on['POST $base/invitations/1/revoke'] = (_) => (200, {'id': 1, 'changed': true});
    await _more(tester, 'Revoke');
    await tapOn(tester, _inDialog('Revoke'));
    expect(find.text('Invitation revoked'), findsOneWidget);

    await tapOn(tester, find.text('Expired'));
    expect(app.api.to('GET $base/invitations').last.url.queryParameters, {'status': 'expired'});
  });

  testWidgets('a password link for a member of staff', (tester) async {
    final app = await _open(
      tester,
      '/staff/members',
      on: (api) => api.on['GET $base/members'] = (_) => (
        200,
        [
          {
            'user_id': 5,
            'full_name': 'Asha Test',
            'email': null,
            'roles': ['student'],
            'status': 'active',
          },
          {
            'user_id': 6,
            'full_name': 'Priya Test',
            'email': 'p@example.edu',
            'roles': ['teacher'],
            'status': 'active',
          },
        ],
      ),
    );
    expect(find.text('Asha Test'), findsNothing);
    app.api.on['POST $base/members/6/access-link'] = (_) => (201, {'email_sent': false, 'token': 'xyz'});
    await _more(tester, 'Password link');
    await tapOn(tester, _inDialog('Password link'));
    expect(find.text('https://mm.example/reset-password?token=xyz'), findsOneWidget);
  });

  testWidgets('people that come in pages are all shown, once', (tester) async {
    Map<String, Object?> person(int id, String name) => {
      'user_id': id,
      'full_name': name,
      'email': null,
      'roles': ['institution_admin', 'teacher'],
      'status': 'active',
    };
    final app = await _open(
      tester,
      '/staff/members',
      on: (api) => api.on['GET $base/members'] = (r) {
        final query = r.url.queryParameters;
        final first = query['page'] == '1';
        return (
          200,
          {
            'items': [
              if (query['role'] == 'teacher') first ? person(1, 'Zoya Test') : person(2, 'Bala Test'),
              if (query['role'] == 'institution_admin') person(2, 'Bala Test'),
            ],
            'total': 2,
            'next_page': first && query['role'] == 'teacher' ? 2 : null,
          },
        );
      },
    );
    expect(find.text('Bala Test'), findsOneWidget);
    expect(find.text('Zoya Test'), findsOneWidget);
    expect(app.api.to('GET $base/members'), hasLength(3));
  });

  testWidgets('dialogs fit a small phone with large text', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await _open(tester, '/staff/people');
    for (final item in ['Edit', 'Reset password', 'Extra time']) {
      await _more(tester, item);
      expect(tester.takeException(), isNull);
      await tapOn(tester, _inDialog('Cancel'));
    }
  });
}
