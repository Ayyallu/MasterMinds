// US-72: language, theme and text size.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/preferences.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

TestApp _app({List<String> on = const ['en', 'ur', 'es'], String def = 'en', String? choice}) {
  final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
    ..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api
    ..student(me: {'language': choice})
    ..on['GET /public/colleges/ABC'] = ((_) =>
        (200, {...FakeApi.abc, 'default_language': def, 'enabled_languages': on}))
    ..on['GET /student/profile'] = ((_) => (200, {'full_name': 'Test Student', 'roll_number': '23CS001'}))
    ..on['PUT /auth/me/language'] = (_) => (200, <String, Object>{});
  return app;
}

Future<void> _openProfile(WidgetTester tester) async {
  await tester.tap(find.byIcon(Icons.person_outline));
  await tester.pumpAndSettle();
}

Future<void> _choose(WidgetTester tester, String key, String option) async {
  await tester.ensureVisible(find.byKey(Key(key)));
  await tester.tap(find.byKey(Key(key)));
  await tester.pumpAndSettle();
  await tester.tap(find.text(option).last);
  await tester.pumpAndSettle();
}

void main() {
  String home(String language) => translate(language, 'student.upcomingTitle');

  testWidgets('the college\'s default is used when nothing was chosen', (tester) async {
    await _app(on: ['en', 'hi'], def: 'hi').start(tester);
    expect(find.text(home('hi')), findsOneWidget);
    expect(find.text('ABC College'), findsOneWidget); // names stay as they are
  });

  testWidgets('choosing Urdu turns the layout round and is saved', (tester) async {
    final app = _app();
    await app.start(tester);
    await _openProfile(tester);
    await _choose(tester, 'language', 'اردو');
    expect(app.api.bodyOf('PUT /auth/me/language'), {'language': 'ur'});
    expect(find.text(translate('ur', 'student.profile')), findsOneWidget);
    expect(Directionality.of(tester.element(find.byKey(const Key('language')))), TextDirection.rtl);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    expect(find.text(home('ur')), findsOneWidget);
    expect(app.settings.language, 'ur');
  });

  testWidgets('a choice that could not be saved says so', (tester) async {
    final app = _app();
    app.api.on['PUT /auth/me/language'] = (_) => (500, {'detail': 'Not saved'});
    await app.start(tester);
    await _openProfile(tester);
    await _choose(tester, 'language', 'Español');
    expect(find.text('Not saved'), findsOneWidget);
  });

  testWidgets('a language that the college turned off gives way to its default', (tester) async {
    await _app(on: ['en', 'hi'], def: 'hi', choice: 'es').start(tester);
    expect(find.text(home('hi')), findsOneWidget);
    await _openProfile(tester);
    await tester.tap(find.byKey(const Key('language')));
    await tester.pumpAndSettle();
    expect(find.text('Español'), findsNothing);
  });

  testWidgets('one language: nothing to choose', (tester) async {
    await _app(on: ['en']).start(tester);
    await _openProfile(tester);
    expect(find.byKey(const Key('language')), findsNothing);
  });

  testWidgets('the sign-in form takes the language of the picked college', (tester) async {
    final app = TestApp();
    app.api.on['GET /public/colleges'] = (_) => (
      200,
      [
        {
          ...FakeApi.abc,
          'default_language': 'es',
          'enabled_languages': ['en', 'es'],
        },
      ],
    );
    await app.start(tester);
    await tester.enterText(find.byKey(const Key('college-search')), 'abc');
    await tester.pump(const Duration(milliseconds: 400));
    await tester.pumpAndSettle();
    await tester.tap(find.text('ABC College'));
    await tester.pumpAndSettle();
    expect(find.text(translate('es', 'login.rollNumber')), findsOneWidget);
  });

  testWidgets('without a connection the last language stays', (tester) async {
    final app = _app(choice: 'es')..settings.language = 'es';
    app.api.offline = true;
    await app.start(tester);
    expect(find.text(translate('es', 'app.network')), findsOneWidget);
  });

  test('effective language', () {
    const college = College(code: 'A', name: 'A', defaultLanguage: 'fr', languages: ['fr', 'hi']);
    expect(effectiveLanguage(null, college), 'en'); // a language this version does not have
    expect(effectiveLanguage('hi', college), 'hi');
  });

  group('theme', () {
    Brightness shown(WidgetTester tester) => Theme.of(tester.element(find.byType(Scaffold).last)).brightness;

    testWidgets('follows the phone, also while the app is open', (tester) async {
      addTearDown(tester.platformDispatcher.clearPlatformBrightnessTestValue);
      tester.platformDispatcher.platformBrightnessTestValue = Brightness.light;
      await _app().start(tester);
      expect(shown(tester), Brightness.light);
      tester.platformDispatcher.platformBrightnessTestValue = Brightness.dark;
      await tester.pumpAndSettle();
      expect(shown(tester), Brightness.dark);
    });

    testWidgets('can be chosen', (tester) async {
      final app = _app();
      await app.start(tester);
      await _openProfile(tester);
      await _choose(tester, 'theme', 'Dark');
      expect(shown(tester), Brightness.dark);
      expect(app.settings.theme, 'dark');
      await _choose(tester, 'theme', 'System theme');
      expect(app.settings.theme, isNull);
    });
  });
}
