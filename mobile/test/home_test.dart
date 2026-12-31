// US-73: exams, results and profile.
import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/student/exam.dart';
import 'package:masterminds_app/features/student/student_home.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

Map<String, Object?> _exam(int id, String title, [Map<String, Object?> more = const {}]) => {
  'id': id,
  'institution_id': 1,
  'institution_name': 'ABC College',
  'title': title,
  'course_code': 'CS301',
  'course_name': 'Operating Systems',
  'offering_name': null,
  'exam_type': 'CIA-1',
  'status': 'live',
  'start_at': '2026-12-27T04:30:00Z',
  'end_at': '2026-12-27T10:30:00Z',
  'duration_minutes': 60,
  'attempt_limit': 1,
  'results_published': false,
  'can_start': true,
  'attempts': <Object>[],
  ...more,
};

Map<String, Object?> _attempt(int id, String status, {num? marks}) => {
  'id': id,
  'attempt_no': id % 10,
  'status': status,
  'started_at': '2026-12-27T04:31:00Z',
  'submitted_at': null,
  'awarded_marks': marks,
  'total_marks': marks == null ? null : 20,
};

TestApp _app(List<Object?> exams) {
  final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
    ..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api.on['GET /student/exams'] = (_) => (200, exams);
  return app;
}

/// The list builds only what is near the screen: make the screen tall.
void _tall(WidgetTester tester, {double width = 400}) {
  tester.view.physicalSize = Size(width, 6000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

double _y(WidgetTester tester, String text) => tester.getTopLeft(find.text(text)).dy;

Finder _in(String title, Finder what) => find.descendant(
  of: find.ancestor(of: find.text(title), matching: find.byType(Card)),
  matching: what,
);

void main() {
  testWidgets('exams are grouped by course with all details', (tester) async {
    _tall(tester);
    await _app([
      _exam(1, 'Unit test B', {'course_code': 'MA101', 'course_name': 'Maths'}),
      _exam(2, 'Unit test A'),
      _exam(3, 'Second OS test', {'status': 'scheduled', 'can_start': false}),
      _exam(6, 'Late test', {'can_start': false, 'entry_closed': true}),
      _exam(4, 'Another college', {'institution_id': 2}),
      _exam(5, 'No course', {'course_code': null}),
    ]).start(tester);
    expect(_y(tester, 'CS301 Operating Systems'), lessThan(_y(tester, 'Unit test A')));
    expect(_y(tester, 'Second OS test'), lessThan(_y(tester, 'MA101 Maths')));
    expect(_y(tester, 'MA101 Maths'), lessThan(_y(tester, 'Unit test B')));
    expect(find.text('Other exams'), findsOneWidget);
    expect(find.text('Another college'), findsNothing);
    expect(_in('Unit test A', find.text('CIA-1 · 60 min')), findsOneWidget);
    expect(_in('Unit test A', find.text('Live')), findsOneWidget);
    expect(_in('Second OS test', find.text('Not open yet')), findsOneWidget);
    expect(_in('Second OS test', find.text('Start')), findsNothing);
    expect(_in('Late test', find.text('Late entry has closed')), findsOneWidget);
  });

  testWidgets('times are in the phone\'s zone, with its name', (tester) async {
    _tall(tester);
    await _app([_exam(1, 'Unit test')]).start(tester);
    final local = DateTime.utc(2026, 12, 27, 4, 30).toLocal();
    final hour = local.hour % 12 == 0 ? 12 : local.hour % 12;
    final shown = tester.widget<Text>(find.textContaining('Opens ')).data!;
    expect(shown, contains('$hour:${'${local.minute}'.padLeft(2, '0')}'));
    expect(shown, endsWith(local.timeZoneName));
    // A time without a zone is UTC as well.
    final naive = StudentExam.fromJson(_exam(1, 'x', {'start_at': '2026-12-27T04:30:00'}));
    expect(naive.startAt, DateTime.utc(2026, 12, 27, 4, 30));
  });

  testWidgets('in Urdu, times and names keep their own direction', (tester) async {
    _tall(tester);
    final app = _app([_exam(1, 'Unit test')])..settings.language = 'ur';
    app.api.on['GET /public/colleges/ABC'] = (_) => (
      200,
      {
        ...FakeApi.abc,
        'enabled_languages': ['en', 'ur'],
        'default_language': 'ur',
      },
    );
    await app.start(tester);
    final zone = DateTime.utc(2026, 12, 27, 4, 30).toLocal().timeZoneName;
    expect(find.textContaining(RegExp('\u2068\\d+:\\d\\d\\s[AP]M $zone\u2069')), findsNWidgets(2));
  });

  testWidgets('an open attempt comes first and can be resumed', (tester) async {
    _tall(tester);
    final app = _app([
      _exam(1, 'New exam', {'course_code': 'AA100'}),
      _exam(2, 'Running exam', {
        'can_start': false,
        'attempts': [_attempt(21, 'in_progress')],
      }),
    ]);
    await app.start(tester);
    expect(_y(tester, 'Running exam'), lessThan(_y(tester, 'New exam')));
    expect(find.text('Running exam'), findsOneWidget);
    expect(find.widgetWithText(FilledButton, 'Resume'), findsOneWidget);
  });

  testWidgets('no Start when every attempt is used, and no marks before release', (tester) async {
    _tall(tester);
    await _app([
      _exam(1, 'Used up', {
        'can_start': false,
        'attempts': [_attempt(11, 'submitted')],
      }),
      _exam(2, 'Closed exam', {
        'status': 'closed',
        'can_start': false,
        'attempts': [_attempt(21, 'submitted')],
      }),
    ]).start(tester);
    expect(find.text('Start'), findsNothing);
    expect(find.text(tr('app.noAttempts')), findsOneWidget);
    expect(find.text(tr('app.notReleased')), findsNWidgets(2));
    expect(find.textContaining('out of'), findsNothing);
  });

  testWidgets('released marks are shown for every attempt', (tester) async {
    _tall(tester);
    await _app([
      _exam(1, 'Old exam', {
        'status': 'published',
        'can_start': false,
        'results_published': true,
        'attempt_limit': 2,
        'attempts': [_attempt(11, 'submitted', marks: 7), _attempt(12, 'submitted', marks: 12.5)],
      }),
    ]).start(tester);
    expect(find.text('7 out of 20'), findsOneWidget);
    expect(find.text('12.5 out of 20'), findsOneWidget);
    expect(find.textContaining('attempt 2'), findsOneWidget);
  });

  testWidgets('nothing yet', (tester) async {
    await _app([]).start(tester);
    expect(find.text(tr('student.noUpcoming')), findsOneWidget);
    await tester.scrollUntilVisible(find.text(tr('student.noResults')), 200);
  });

  testWidgets('pulling down loads the list again', (tester) async {
    final app = _app([]);
    await app.start(tester);
    app.api.on['GET /student/exams'] = (_) => (200, [_exam(1, 'New exam')]);
    await tester.fling(find.text(tr('student.noUpcoming')), const Offset(0, 400), 1000);
    await tester.pumpAndSettle();
    expect(find.text('New exam'), findsOneWidget);
  });

  testWidgets('a refused list says why and can be tried again', (tester) async {
    final app = _app([]);
    app.api.on['GET /student/exams'] = (_) => (500, {'detail': 'Broken'});
    await app.start(tester);
    expect(find.text('Broken'), findsOneWidget);
    app.api.on['GET /student/exams'] = (_) => (200, [_exam(1, 'New exam')]);
    await tester.tap(find.text(tr('app.retry')));
    await tester.pumpAndSettle();
    expect(find.text('Broken'), findsNothing);
    expect(find.text('New exam'), findsOneWidget);
  });

  testWidgets('offline shows the last list, its time and no working Start', (tester) async {
    _tall(tester);
    final app = _app([_exam(1, 'Unit test')]);
    await app.start(tester);
    await tester.pumpWidget(const SizedBox()); // the app is closed
    app.api.offline = true;
    await app.start(tester);
    expect(find.text('Unit test'), findsOneWidget);
    expect(find.textContaining('No connection. This list was loaded'), findsOneWidget);
    final start = tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Start'));
    expect(start.onPressed, isNull);

    app.api.offline = false;
    await tester.fling(find.text('Unit test'), const Offset(0, 2500), 3000);
    await tester.pumpAndSettle();
    expect(find.textContaining('No connection'), findsNothing);
    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Start')).onPressed, isNotNull);
  });

  testWidgets('my profile', (tester) async {
    _tall(tester);
    final app = _app([]);
    app.api.on['GET /student/profile'] = (_) => (
      200,
      {
        'full_name': 'Test Student',
        'email': 'student@example.edu',
        'roll_number': '23CS001',
        'programme_code': 'BTECH',
        'programme_name': 'Computer Science',
        'batch': '2023-27',
        'section': 'A',
        'current_semester': 7,
      },
    );
    await app.start(tester);
    await tester.tap(find.byTooltip(tr('student.profile')));
    await tester.pumpAndSettle();
    expect(app.api.to('GET /student/profile').single.url.queryParameters, {'institution_id': '1'});
    for (final text in [
      'Test Student',
      '23CS001',
      'student@example.edu',
      'BTECH Computer Science',
      '2023-27',
      'A',
      '7',
    ]) {
      expect(find.text(text), findsOneWidget, reason: text);
    }
    expect(find.byType(TextField), findsNothing);
  });

  group('one person never sees another\'s list', () {
    testWidgets('after signing out', (tester) async {
      final app = _app([_exam(1, 'Private exam')]);
      await app.start(tester);
      expect(app.data.text, contains('Private exam'));
      await tester.tap(find.byTooltip(tr('common.signOut')));
      await tester.pumpAndSettle();
      expect(app.data.text, isNull);
    });

    testWidgets('when a list arrives after signing out', (tester) async {
      final app = _app([]);
      await app.start(tester);
      final exams = StudentExam.parseList([_exam(1, 'Private exam')]);
      await app.data.delete();
      await app.data.saveExams((userId: 7, collegeId: 1), exams, DateTime.now());
      expect(app.data.text, isNull);
    });

    test('when the phone is full, or the app is killed while signing in', () async {
      final user = MemoryUser()..text = '{"user": 7, "college": "ABC", "exams": []}';
      user.full = true;
      await user.openFor(const Me(id: 8, fullName: 'Other Student', colleges: [], rolesByCollege: {}), 'ABC');
      expect(user.text, isNull);
    });

    testWidgets('when somebody else signs in after the session ended', (tester) async {
      final app = _app([_exam(1, 'Private exam')]);
      await app.start(tester);
      await tester.pumpWidget(const SizedBox());
      app.tokens.value = null;
      await app.start(tester);
      expect(find.text('Private exam'), findsNothing);
      app.api
        ..student(me: {'id': 8, 'full_name': 'Other Student'})
        ..on['GET /student/exams'] = (_) => throw TimeoutException('slow');
      await tester.enterText(find.byKey(const Key('identifier')), '23CS002');
      await tester.enterText(find.byKey(const Key('password')), 'pw');
      await tester.ensureVisible(find.byKey(const Key('sign-in')));
      await tester.tap(find.byKey(const Key('sign-in')));
      await tester.pumpAndSettle();
      expect(find.text('Welcome, Other'), findsOneWidget);
      expect(find.text('Private exam'), findsNothing);
      expect(app.data.text, isNot(contains('Private exam')));
    });
  });

  for (final (language, brightness) in [
    ('en', Brightness.light),
    ('hi', Brightness.dark),
    ('ur', Brightness.light),
    ('es', Brightness.dark),
  ]) {
    testWidgets('largest text on a 360 dp phone ($language, ${brightness.name})', (tester) async {
      _tall(tester, width: 360);
      tester.platformDispatcher
        ..textScaleFactorTestValue = 2
        ..platformBrightnessTestValue = brightness;
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      final semantics = tester.ensureSemantics();
      final app = _app([]);
      app.api
        ..student(me: {'language': language})
        ..on['GET /public/colleges/ABC'] = ((_) => (
          200,
          {
            ...FakeApi.abc,
            'enabled_languages': ['en', 'hi', 'ur', 'es'],
          },
        ))
        ..on['GET /student/profile'] = (_) => (200, {'full_name': 'Test Student', 'roll_number': '23CS001'});
      app.api.on['GET /student/exams'] = (_) => (
        200,
        [
          _exam(1, 'Unit test'),
          _exam(2, 'Running exam', {
            'attempts': [_attempt(21, 'in_progress')],
          }),
          _exam(3, 'Old exam', {
            'status': 'published',
            'results_published': true,
            'attempts': [_attempt(31, 'submitted', marks: 7)],
          }),
        ],
      );
      await app.start(tester); // text that does not fit fails the test
      expect(find.byType(StudentHome), findsOneWidget);
      for (final page in ['/student', '/student/profile', '/student/password']) {
        ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp))).read(routerProvider).go(page);
        await tester.pumpAndSettle();
        await expectLater(tester, meetsGuideline(textContrastGuideline));
        await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
        await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      }
      semantics.dispose();
    });
  }
}
