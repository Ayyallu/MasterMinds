// US-70: accounts made in the app. US-105: asking for their deletion.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart' show staffApp, tapOn;
import 'support.dart';

const _register = 'POST /students/self-register';
const _accept = 'POST /invitations/accept';
const _deletion = '/auth/me/deletion';

Future<void> _fill(WidgetTester tester, Map<String, String> fields) async {
  for (final MapEntry(:key, :value) in fields.entries) {
    await tester.enterText(find.byKey(Key(key)), value);
  }
  await tester.pump();
}

Map<String, Object?> _college({String? status, int? years, String? reason}) => {
  'institution_id': 1,
  'college': 'ABC College',
  'records_kept_years': years,
  'status': status,
  'requested_at': status == null ? null : '2026-12-20T08:00:00Z',
  'decided_at': reason == null ? null : '2026-12-22T08:00:00Z',
  'reason': reason,
};

void main() {
  const account = {'full-name': ' Asha Test ', 'new-password': 'password-1', 'repeat-password': 'password-1'};

  testWidgets('a student registers and waits for approval', (tester) async {
    final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
    var taken = true;
    app.api.on[_register] = (_) => taken
        ? (409, {'detail': 'This register number already has an account.'})
        : (201, {'user_id': 7, 'status': 'pending_admin_approval'});
    await app.start(tester);
    await tapOn(tester, find.text('Create your student account'));
    expect(find.text('ABC College'), findsOneWidget);
    await _fill(tester, {...account, 'repeat-password': 'other-pass', 'roll-number': '21CS042'});
    await tapOn(tester, find.byType(SubmitButton));
    expect(find.text("The two passwords don't match."), findsOneWidget);
    await _fill(tester, account);
    await tapOn(tester, find.byType(SubmitButton));
    expect(find.text('This register number already has an account.'), findsOneWidget);
    expect(find.text('21CS042'), findsOneWidget);
    taken = false;
    await tapOn(tester, find.byType(SubmitButton));
    expect(app.api.bodyOf(_register), {
      'institution_code': 'ABC',
      'register_number': '21CS042',
      'full_name': 'Asha Test',
      'password': 'password-1',
    });
    expect(find.textContaining('pending approval'), findsOneWidget);
    await tapOn(tester, find.text('Sign in'));
    expect(find.byKey(const Key('sign-in')), findsOneWidget);
  });

  testWidgets('a college has to be chosen first', (tester) async {
    final app = TestApp();
    await app.start(tester);
    await tapOn(tester, find.text('Create your student account'));
    await tapOn(tester, find.byType(SubmitButton));
    expect(find.text('Choose your college first.'), findsOneWidget);
    expect(app.api.to(_register), isEmpty);
  });

  testWidgets('an invitation link sets up the account', (tester) async {
    tester.platformDispatcher.defaultRouteNameTestValue = 'https://mm.example/invite?token=inv-code';
    addTearDown(tester.platformDispatcher.clearDefaultRouteNameTestValue);
    final app = TestApp();
    var valid = false;
    app.api.on[_accept] = (_) =>
        valid ? (201, {'user_id': 8}) : (400, {'detail': 'This invitation is no longer valid'});
    await app.start(tester);
    expect(find.byKey(const Key('code')), findsNothing);
    await _fill(tester, account);
    await tapOn(tester, find.byType(SubmitButton));
    expect(find.text('This invitation is no longer valid'), findsOneWidget);
    expect(find.text('Ask your college for a new invitation.'), findsOneWidget);
    // Somebody with an account of another college joins on the website.
    await tapOn(tester, find.text('I already have an account'));
    expect(app.opened.single, Uri.parse('https://mm.example/invite?token=inv-code'));
    valid = true;
    await tapOn(tester, find.byType(SubmitButton));
    expect(app.api.bodyOf(_accept), {
      'token': 'inv-code',
      'full_name': 'Asha Test',
      'password': 'password-1',
    });
    expect(find.text('Your account is ready. Sign in to continue.'), findsOneWidget);
  });

  testWidgets('an invitation code can be pasted as a link', (tester) async {
    final app = TestApp();
    app.api.on[_accept] = (_) => (201, {'user_id': 8});
    await app.start(tester);
    await tapOn(tester, find.text('I have an invitation'));
    await _fill(tester, {...account, 'code': 'https://mm.example/invite?token=pasted'});
    await tapOn(tester, find.byType(SubmitButton));
    expect(app.api.bodyOf(_accept)['token'], 'pasted');
  });

  testWidgets('asks for deletion with the password, and takes it back', (tester) async {
    final app = staffApp('teacher');
    var state = _college(years: 5);
    app.api.on['GET $_deletion'] = (_) => (200, [state]);
    app.api.on['POST $_deletion'] = (_) => (400, {'detail': 'Current password is incorrect'});
    app.api.on['DELETE $_deletion'] = (_) => (200, [state = _college(status: 'withdrawn')]);
    await app.start(tester);
    await app.go(tester, '/staff/settings');
    await tapOn(tester, find.text('Delete my account'));
    expect(find.textContaining('Your roll number with your exam answers'), findsOneWidget);
    expect(find.text('ABC College keeps these records for 5 years.'), findsOneWidget);
    await tapOn(tester, find.byType(SubmitButton));
    expect(app.api.to('POST $_deletion'), isEmpty);
    await _fill(tester, {'deletion-password': 'secret-1'});
    await tapOn(tester, find.byType(SubmitButton));
    expect(find.text('Current password is incorrect'), findsOneWidget);
    app.api.on['POST $_deletion'] = (_) => (201, [state = _college(status: 'open')]);
    await tapOn(tester, find.byType(SubmitButton));
    expect(app.api.bodyOf('POST $_deletion'), {'password': 'secret-1'});
    expect(find.text('Requested on Sun, Dec 20. Waiting for ABC College.'), findsOneWidget);
    await tapOn(tester, find.text('Withdraw request'));
    expect(find.byKey(const Key('deletion-password')), findsOneWidget);
  });

  testWidgets('says why the college declined, and that an exam comes first', (tester) async {
    final app = staffApp('teacher');
    app.api.on['GET $_deletion'] = (_) =>
        (200, [_college(status: 'declined', reason: 'Results are not final')]);
    app.api.on['POST $_deletion'] = (_) => (409, {'detail': 'An exam is in progress. Finish it first.'});
    await app.start(tester);
    await app.go(tester, '/staff/settings/delete-account');
    expect(find.textContaining('Results are not final'), findsOneWidget);
    expect(find.textContaining('has not said how long'), findsOneWidget);
    await _fill(tester, {'deletion-password': 'secret-1'});
    await tapOn(tester, find.byType(SubmitButton));
    expect(find.text('An exam is in progress. Finish it first.'), findsOneWidget);
  });

  testWidgets('the new pages fit a small phone with large text', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    final app = TestApp(settings: MemorySettings(lastCollege: abcCollege));
    await app.start(tester);
    for (final page in ['/login', '/login/register', '/login/invite']) {
      await app.go(tester, page);
      expect(tester.takeException(), isNull, reason: page);
    }
  });
}
