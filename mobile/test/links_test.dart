// US-69: links in emails open the right screen in the app.
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:masterminds_app/features/auth/links.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _site = 'https://mm.example';

/// What the phone does when a link is tapped while the app is open.
Future<void> _tap(WidgetTester tester, String link) async {
  await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
    'flutter/navigation',
    const JSONMethodCodec().encodeMethodCall(
      MethodCall('pushRouteInformation', {'location': link, 'state': null}),
    ),
    (_) {},
  );
  await tester.pumpAndSettle();
}

/// The app is opened by the link.
void _openedBy(WidgetTester tester, String link) {
  tester.platformDispatcher.defaultRouteNameTestValue = link;
  addTearDown(tester.platformDispatcher.clearDefaultRouteNameTestValue);
}

String _where(WidgetTester tester) =>
    '${tester.widget<MaterialApp>(find.byType(MaterialApp)).routerConfig!.routeInformationProvider!.value.uri}';

void main() {
  test('only the known pages of the website', () {
    final links = Links(Uri.parse('$_site/'));
    String open(String link) => links.open(Uri.parse(link));
    expect(open('$_site/login?college=ABC&next=/student'), '/login?link=1&from=%2Fstudent&college=ABC');
    expect(open('$_site/login?next=https://evil.example/student'), isNot(contains('evil')));
    expect(open('$_site/admin/exams/12'), '/start?link=1&from=%2Fstaff%2Fexams%2F12');
    expect(open('$_site/admin/exams/new'), '/start?link=1');
    expect(open('$_site/register-institution'), '/start?link=1');
    for (final other in [
      'https://evil.example/student',
      'http://mm.example/reset-password?token=x',
      'https://mm.example.evil.example/login',
      'https://mm.example:444/login',
      'mm:reset-password?token=x',
    ]) {
      expect(open(other), '/start', reason: other);
      expect(links.takeToken(), isNull);
    }
  });

  testWidgets('a password link fills in the code, which is kept nowhere', (tester) async {
    _openedBy(tester, '$_site/reset-password?token=secret-code');
    final app = TestApp();
    app.api.on['POST /auth/password/reset-confirm'] = (_) => (200, {'detail': 'ok'});
    await app.start(tester);
    expect(find.byKey(const Key('code')), findsNothing);
    expect(find.text('secret-code'), findsNothing);
    expect(_where(tester), '/login/reset-password?link=1');
    await tester.enterText(find.byKey(const Key('new-password')), 'new-password-1');
    await tester.enterText(find.byKey(const Key('repeat-password')), 'new-password-1');
    await tapOn(tester, find.byKey(const Key('set-password')));
    expect(app.api.bodyOf('POST /auth/password/reset-confirm')['token'], 'secret-code');

    await app.go(tester, '/login/reset-password');
    expect(find.byKey(const Key('code')), findsOneWidget);
    expect(find.text('secret-code'), findsNothing);
    expect('${app.data.saved}', isNot(contains('secret-code')));
  });

  testWidgets('a password link also works while signed in', (tester) async {
    final app = staffApp('teacher');
    await app.start(tester);
    await _tap(tester, '$_site/reset-password?token=a');
    expect(find.text('Set your password'), findsOneWidget);
  });

  testWidgets('an exam email chooses the college, or opens the home screen', (tester) async {
    _openedBy(tester, '$_site/login?college=ABC&next=%2Fstudent');
    await TestApp().start(tester);
    expect(find.text('ABC College'), findsOneWidget);
    expect(find.text('Roll number'), findsOneWidget);
  });

  testWidgets('an unknown college is explained', (tester) async {
    await TestApp().start(tester);
    await _tap(tester, '$_site/login?college=NOPE&next=%2Fstudent');
    expect(find.textContaining("This college link isn't recognised"), findsOneWidget);
  });

  testWidgets('a notice for staff opens the exam', (tester) async {
    final app = staffApp('institution_admin');
    app.api.on['GET $base/exams/3'] = (_) => (404, {'detail': 'Exam not found'});
    _openedBy(tester, '$_site/admin/exams/3');
    await app.start(tester);
    expect(_where(tester), '/staff/exams/3');
    await _tap(tester, '$_site/admin/questions');
    expect(_where(tester), '/staff/questions?mine=true');
    await _tap(tester, '$_site/login?college=ABC&next=/student');
    expect(_where(tester), '/staff');
    await _tap(tester, 'https://evil.example/admin/exams/3');
    expect(_where(tester), '/staff');
    expect(app.opened, isEmpty);
  });

  testWidgets('Android gets its own pages in the browser', (tester) async {
    final asked = <Object?>[];
    tester.binding.defaultBinaryMessenger.setMockMethodCallHandler(
      const MethodChannel('masterminds/browser'),
      (call) async {
        asked.add(call.arguments);
        return true;
      },
    );
    expect(await openOutside(Uri.parse('$_site/admin/exams/3'), website: Uri.parse(_site)), isTrue);
    expect(asked, ['$_site/admin/exams/3']);
  });
}
