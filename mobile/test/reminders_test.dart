// US-79: reminders before an exam.
import 'dart:async';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/student/reminders.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

final _now = DateTime.utc(2026, 12, 27, 6);

Map<String, Object?> _exam(int id, String title, String start, [Map<String, Object?> more = const {}]) => {
  'id': id,
  'institution_id': 1,
  'title': title,
  'course_code': 'CS301',
  'course_name': 'Operating Systems',
  'exam_type': 'CIA-1',
  'status': 'scheduled',
  'start_at': start,
  'end_at': '2026-12-31T10:30:00Z',
  'duration_minutes': 60,
  'attempt_limit': 1,
  'results_published': false,
  'can_start': false,
  'attempts': <Object>[],
  ...more,
};

const _monday = '2026-12-28T10:00:00Z';

TestApp _app(List<Object?> exams, {int? chosenBy}) {
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api.on['GET /student/exams'] = (_) => (200, exams);
  app.settings.remindersFor = chosenBy;
  app.phone.isAllowed = chosenBy != null;
  app.overrides.add(clockProvider.overrideWithValue(() => _now));
  return app;
}

/// Loads the exam list again.
Future<void> _reload(WidgetTester tester, TestApp app, List<Object?> exams) async {
  app.api.on['GET /student/exams'] = (_) => (200, exams);
  await tester.drag(find.byType(ListView), const Offset(0, 400));
  await tester.pumpAndSettle();
}

Future<void> _profile(WidgetTester tester) async {
  await tester.tap(find.byTooltip('My profile'));
  await tester.pumpAndSettle();
  await tester.ensureVisible(find.text('Exam reminders'));
  await tester.pumpAndSettle();
}

Finder get _switch => find.byType(SwitchListTile);

void main() {
  testWidgets('the phone asks only when reminders are turned on', (tester) async {
    final app = _app([_exam(1, 'Unit test', _monday)]);
    await app.start(tester);
    expect(app.phone.asked, 0);
    expect(app.phone.plans, isEmpty);

    await tester.tap(find.text('Remind me before exams'));
    await tester.pumpAndSettle();
    expect(app.phone.asked, 1);
    expect(find.text('Remind me before exams'), findsNothing);
    expect(app.phone.plans.values.map((p) => p.at), [
      DateTime.utc(2026, 12, 27, 10),
      DateTime.utc(2026, 12, 28, 9, 45),
    ]);
  });

  testWidgets('a reminder has the title and the time, and no person', (tester) async {
    final app = _app([_exam(1, 'Unit test', _monday)], chosenBy: 7);
    await app.start(tester);
    final plan = app.phone.plans.values.first;
    expect(plan.title, 'Unit test');
    expect(plan.body, startsWith('Starts '));
    expect(plan.body, contains('2026'));
    expect('${plan.title} ${plan.body} ${plan.payload}', isNot(contains('Asha')));
    expect(app.phone.asked, 0);
  });

  testWidgets('times that have passed and exams that are not coming have none', (tester) async {
    final app = _app([
      _exam(1, 'In two hours', '2026-12-27T08:00:00Z'),
      _exam(2, 'In five minutes', '2026-12-27T06:05:00Z'),
      _exam(3, 'Live', _monday, {'status': 'live'}),
      _exam(4, 'Closed', _monday, {'status': 'closed'}),
      _exam(5, 'No time', _monday, {'start_at': null}),
    ], chosenBy: 7);
    await app.start(tester);
    expect(app.phone.plans.values.map((p) => p.title), ['In two hours']);
  });

  testWidgets('a moved exam gets new times and a cancelled one loses them', (tester) async {
    final app = _app([_exam(1, 'Moved', _monday), _exam(2, 'Cancelled', _monday)], chosenBy: 7);
    await app.start(tester);
    expect(app.phone.plans, hasLength(4));

    await _reload(tester, app, [_exam(1, 'Moved', '2026-12-29T10:00:00Z')]);
    expect(app.phone.plans.values.map((p) => (p.title, p.at)), [
      ('Moved', DateTime.utc(2026, 12, 28, 10)),
      ('Moved', DateTime.utc(2026, 12, 29, 9, 45)),
    ]);
  });

  testWidgets('never more than the phone keeps, the next ones first', (tester) async {
    final app = _app([
      for (var i = 40; i > 0; i--) _exam(i, 'Exam $i', _now.add(Duration(days: i + 1)).toIso8601String()),
    ], chosenBy: 7);
    await app.start(tester);
    expect(app.phone.plans, hasLength(60));
    expect(app.phone.plans.values.map((p) => p.title), contains('Exam 1'));
    expect(app.phone.plans.values.map((p) => p.title), isNot(contains('Exam 40')));
  });

  testWidgets('permission refused: how to turn it on, and the rest works', (tester) async {
    final app = _app([_exam(1, 'Unit test', _monday)]);
    app.phone.answer = false;
    await app.start(tester);
    await _profile(tester);
    await tester.tap(_switch);
    await tester.pumpAndSettle();
    expect(app.phone.plans, isEmpty);
    expect(find.textContaining("Turn them on in the phone's settings"), findsOneWidget);
    await tester.ensureVisible(find.text('Open settings'));
    await tester.tap(find.text('Open settings'));
    expect(app.phone.settingsOpened, 1);

    // Allowed in the settings; back in the app.
    app.phone.isAllowed = true;
    for (final state in [
      AppLifecycleState.inactive,
      AppLifecycleState.hidden,
      AppLifecycleState.paused,
      AppLifecycleState.hidden,
      AppLifecycleState.inactive,
      AppLifecycleState.resumed,
    ]) {
      tester.binding.handleAppLifecycleStateChanged(state);
    }
    await tester.pumpAndSettle();
    expect(find.text('Open settings'), findsNothing);
    expect(app.phone.plans, hasLength(2));
  });

  testWidgets('a phone that may be late says so', (tester) async {
    final app = _app([_exam(1, 'Unit test', _monday)], chosenBy: 7);
    app.phone.isOnTime = false;
    await app.start(tester);
    expect(app.phone.plans.values.every((p) => !p.onTime), isTrue);
    await _profile(tester);
    expect(find.textContaining('may show reminders late'), findsOneWidget);
  });

  testWidgets('turning off and signing out remove them', (tester) async {
    final app = _app([_exam(1, 'Unit test', _monday)], chosenBy: 7);
    await app.start(tester);
    await _profile(tester);
    await tester.tap(_switch);
    await tester.pumpAndSettle();
    expect(app.phone.plans, isEmpty);
    await tester.tap(_switch);
    await tester.pumpAndSettle();
    expect(app.phone.plans, hasLength(2));

    await tester.pageBack();
    await tester.pumpAndSettle();
    await tester.tap(find.byTooltip('Sign out'));
    await tester.pumpAndSettle();
    expect(app.phone.plans, isEmpty);
  });

  testWidgets('a list that arrives after signing out plans nothing', (tester) async {
    final app = _app([], chosenBy: 7);
    await app.start(tester);
    final container = app.container(tester);
    final reminders = container.read(remindersProvider.notifier);
    unawaited(reminders.signedOut());
    await reminders.plan(7, const []);
    expect(container.read(remindersProvider), RemindersState.off);
    expect(app.phone.plans, isEmpty);
  });

  testWidgets("somebody else's reminders are removed", (tester) async {
    final app = _app([_exam(1, 'Unit test', _monday)], chosenBy: 99);
    app.phone.plans[2] = (at: _now, title: 'Old', body: '', payload: '99:1', onTime: true);
    await app.start(tester);
    expect(app.phone.plans, isEmpty);
    expect(find.text('Remind me before exams'), findsOneWidget);
  });

  group('a tapped reminder', () {
    const two = {
      'colleges': [
        {'id': 1, 'code': 'ABC', 'name': 'ABC College'},
        {'id': 2, 'code': 'XYZ', 'name': 'XYZ College'},
      ],
      'roles_by_institution': {
        '1': ['student'],
        '2': ['student'],
      },
    };

    testWidgets("opens the exam's college, also when it started the app", (tester) async {
      final app = _app([
        _exam(1, 'ABC exam', _monday),
        _exam(2, 'XYZ exam', _monday, {'institution_id': 2}),
      ], chosenBy: 7);
      final exams = app.api.on['GET /student/exams']!;
      app.api.student(me: two);
      app.api.on['GET /student/exams'] = exams;
      app.api.on['PUT /auth/me/college'] = app.api.on['GET /auth/me']!;
      app.phone.launchedBy = '7:2';
      await app.start(tester);
      expect(find.text('XYZ exam'), findsOneWidget);

      await _profile(tester);
      app.phone.tap('7:1');
      await tester.pumpAndSettle();
      expect(find.text('ABC exam'), findsOneWidget);
    });

    testWidgets('waits for the sign-in and does nothing for somebody else', (tester) async {
      final app = _app([_exam(1, 'Unit test', _monday)], chosenBy: 7);
      app.phone.launchedBy = '99:2';
      await app.start(tester);
      expect(find.text('ABC College'), findsOneWidget);
      app.phone.tap('nonsense');
      await tester.pumpAndSettle();
      expect(tester.takeException(), isNull);
    });
  });
}
