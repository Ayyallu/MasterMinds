// US-82: the home of faculty, Heads of Department and College Admins.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

const _base = '/institutions/1';
const _abc = {'id': 1, 'code': 'ABC', 'name': 'ABC College'};
const _xyz = {'id': 2, 'code': 'XYZ', 'name': 'XYZ College'};

Map<String, Object?> _exam(int id, String title, String status) => {
  'id': id,
  'title': title,
  'status': status,
  'offering_name': 'CS301 A',
  'exam_type': 'CIA-1',
  'start_at': '2026-12-28T04:30:00Z',
  'end_at': '2026-12-28T10:30:00Z',
};

Map<String, Object?> _dashboard({bool admin = false, bool hod = false}) => {
  'role': admin ? 'admin' : 'faculty',
  'is_hod': hod,
  'exams_by_status': {'draft': 2, 'awaiting_approval': 2, 'scheduled': 1, 'live': 1},
  'live_exams': [_exam(1, 'Live test', 'live')],
  'upcoming_exams': [_exam(2, 'Next test', 'scheduled')],
  'awaiting_approval': [
    _exam(3, 'Waiting test', 'awaiting_approval'),
    _exam(4, 'Other department', 'awaiting_approval'),
  ],
  'to_decide': [
    if (admin || hod) _exam(3, 'Waiting test', 'awaiting_approval'),
    if (admin) _exam(4, 'Other department', 'awaiting_approval'),
  ],
  'draft_exams': [_exam(5, 'Draft test', 'draft')],
  'questions_in_review': 7,
  'offerings': [
    {
      'id': 1,
      'name': 'CS301 A',
      'course_id': 1,
      'course_code': 'CS301',
      'course_name': 'Operating Systems',
      'term_name': 'Odd 2026',
      'students': 42,
    },
  ],
  'ai_usage': {
    'month': '2026-12',
    'jobs': 3,
    'questions': 30,
    'spent_inr': '12.50',
    'unpriced_jobs': 0,
    'by_course': <Object>[],
  },
  if (admin) ...{
    'pending_registrations': 4,
    'ai_budget': {
      'month': '2026-12',
      'effective_budget_inr': '1000.00',
      'spent_inr': '850.00',
      'reserved_inr': '0.00',
      'percent_used': 85.0,
      'warning': true,
      'used_up': false,
    },
  },
};

TestApp _app(String role, {bool hod = false, Map<String, Object?> me = const {}}) {
  final admin = role == 'institution_admin';
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  final api = app.api
    ..student(
      me: {
        'full_name': 'Rao Kumar',
        'roles_by_institution': {
          '1': [role],
        },
        ...me,
      },
    );
  api.on['GET $_base/dashboard'] = (_) => (200, _dashboard(admin: admin, hod: hod));
  api.on['GET $_base/exams'] = (_) => (
    200,
    [
      _exam(1, 'Live test', 'live'),
      _exam(3, 'Waiting test', 'awaiting_approval'),
      _exam(5, 'Draft test', 'draft'),
      _exam(6, 'Old test', 'archived'),
    ],
  );
  api.on['POST $_base/questions/search'] = (_) => (
    200,
    [
      {
        'version_id': 9,
        'text': 'Which one is a scheduler?',
        'type': 'single_mcq',
        'difficulty': 'easy',
        'marks': 2,
        'co_code': 'CO1',
        'explanation': 'SECRET EXPLANATION',
        'options': [
          {'id': 1, 'text': 'SECRET OPTION', 'is_correct': true},
        ],
      },
    ],
  );
  api.on['GET $_base/members'] = (_) => (
    200,
    [
      {
        'user_id': 5,
        'full_name': 'Meena Test',
        'email': 'meena@example.edu',
        'register_number': '21CS042',
        'joined_at': '2026-12-20T04:30:00Z',
      },
    ],
  );
  return app;
}

/// Scrolls down to [finder] on the page in front.
Future<void> _to(WidgetTester tester, Finder finder) => tester.scrollUntilVisible(
  finder,
  200,
  scrollable: find
      .byWidgetPredicate((w) => w is Scrollable && w.axisDirection == AxisDirection.down)
      .hitTestable()
      .last,
);

Future<void> _tap(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

Future<void> _menu(WidgetTester tester) async {
  await tester.tap(find.byIcon(Icons.menu));
  await tester.pumpAndSettle();
}

Finder _tile(String label, int number) => find.bySemanticsLabel('$label: $number');

void main() {
  testWidgets('faculty see their own work and nothing of the College Admin', (tester) async {
    final app = _app('teacher');
    await app.start(tester);
    expect(find.text('Welcome, Rao'), findsOneWidget);
    expect(find.text('Faculty'), findsOneWidget);
    expect(_tile('Drafts', 2), findsOneWidget);
    expect(_tile('My questions in review', 7), findsOneWidget);
    expect(find.textContaining('Students waiting'), findsNothing);
    await _to(tester, find.text('Live test'));
    expect(find.text('Waiting for your approval'), findsNothing);
    await _to(tester, find.text('Next test'));
    await _to(tester, find.text('CS301 Operating Systems'));
    expect(find.text('42 students'), findsOneWidget);
    await _to(tester, find.text('Jobs: 3 · Questions: 30'));
    expect(find.text('AI budget this month'), findsNothing);
  });

  testWidgets('a College Admin sees approvals, students waiting and the budget', (tester) async {
    await _app('institution_admin').start(tester);
    expect(find.text('College Admin'), findsOneWidget);
    expect(_tile('Students waiting for approval', 4), findsOneWidget);
    await _to(tester, find.text('Other department'));
    expect(find.text('Waiting for your approval'), findsOneWidget);
    await _to(tester, find.text('Above 80%'));
    expect(find.text('₹850.00 of ₹1000.00'), findsOneWidget);
    expect(find.text('AI budget used: 85%'), findsOneWidget);
  });

  testWidgets('a Head of Department sees the exams of their department to decide', (tester) async {
    await _app('teacher', hod: true).start(tester);
    expect(find.text('Head of Department'), findsOneWidget);
    await _to(tester, find.text('Waiting test'));
    expect(find.text('Other department'), findsNothing);
  });

  testWidgets('a number opens its list, filtered the same way', (tester) async {
    final app = _app('institution_admin');
    await app.start(tester);
    await _tap(tester, _tile('Drafts', 2));
    expect(find.text('Draft test'), findsOneWidget);
    expect(find.text('Live test'), findsNothing);

    await _tap(tester, find.text('All'));
    expect(find.text('Live test'), findsOneWidget);
    expect(find.text('Old test'), findsNothing);

    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await _tap(tester, _tile('Students waiting for approval', 4));
    expect(find.text('Meena Test'), findsOneWidget);
    expect(find.text('21CS042'), findsOneWidget);
    expect(app.api.to('GET $_base/members').single.url.queryParameters, {'status': 'pending'});
  });

  testWidgets('questions in review: own ones for faculty, never with the key', (tester) async {
    for (final (role, label, mine) in [
      ('teacher', 'My questions in review', true),
      ('institution_admin', 'Questions in review', false),
    ]) {
      final app = _app(role);
      await tester.pumpWidget(const SizedBox());
      await app.start(tester);
      await _tap(tester, _tile(label, 7));
      expect(find.textContaining('Which one is a scheduler?', findRichText: true), findsOneWidget);
      expect(find.textContaining('SECRET', findRichText: true), findsNothing);
      expect(jsonDecode(app.api.to('POST $_base/questions/search').single.body), {
        'status': 'in_review',
        'mine': mine,
      });
    }
  });

  testWidgets('the menu has only what the role has', (tester) async {
    await _app('teacher').start(tester);
    await _menu(tester);
    expect(find.widgetWithText(ListTile, 'Exams'), findsOneWidget);
    expect(find.widgetWithText(ListTile, 'Students waiting for approval'), findsNothing);

    await tester.pumpWidget(const SizedBox());
    final app = _app('institution_admin');
    await app.start(tester);
    await _menu(tester);
    expect(find.widgetWithText(ListTile, 'Students waiting for approval'), findsOneWidget);
    await tester.tap(find.widgetWithText(ListTile, 'Open the website'));
    await tester.pumpAndSettle();
    expect('${app.opened.single}', 'https://mm.example/admin');
  });

  testWidgets('settings and sign out', (tester) async {
    final app = _app('teacher');
    await app.start(tester);
    await _menu(tester);
    await tester.tap(find.widgetWithText(ListTile, 'Settings'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('theme')), findsOneWidget);
    expect(find.text('Exam reminders'), findsNothing);
    await _tap(tester, find.text(tr('password.title')));
    expect(find.text(tr('password.submit')), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await _menu(tester);
    await tester.tap(find.text('Sign out'));
    await tester.pumpAndSettle();
    expect(app.tokens.value, isNull);
    expect(find.text('Welcome, Rao'), findsNothing);
  });

  testWidgets('without a connection it says so and tries again', (tester) async {
    final app = _app('teacher');
    app.api.on['GET $_base/dashboard'] = (_) => (503, {'detail': 'Busy'});
    await app.start(tester);
    expect(find.text('Try again'), findsOneWidget);
    app.api.on['GET $_base/dashboard'] = (_) => (200, _dashboard());
    await _tap(tester, find.text('Try again'));
    expect(_tile('Drafts', 2), findsOneWidget);
  });

  testWidgets('an answer of an unexpected shape is an error, not a crash', (tester) async {
    final app = _app('teacher');
    app.api.on['GET $_base/dashboard'] = (_) => (200, {'role': 'faculty'});
    await app.start(tester);
    expect(find.text(tr('app.serverError')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('faculty in one college and student in another: each has its home', (tester) async {
    Map<String, Object?> me(int last) => {
      'full_name': 'Rao Kumar',
      'colleges': [_abc, _xyz],
      'roles_by_institution': {
        '1': ['teacher'],
        '2': ['student'],
      },
      'last_institution_id': last,
    };
    final app = _app('teacher', me: me(1));
    app.api.on['GET /public/colleges/XYZ'] = (_) => (200, {..._xyz, 'has_logo': false});
    app.api.on['PUT /auth/me/college'] = (request) {
      app.api.student(me: me(2));
      return app.api.on['GET /auth/me']!(request);
    };
    await app.start(tester);
    expect(find.text('Welcome, Rao'), findsOneWidget);
    expect(_tile('Drafts', 2), findsOneWidget);

    await tester.tap(find.byTooltip('Switch college'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('XYZ College (XYZ)').last);
    await tester.pumpAndSettle();
    expect(find.text(tr('student.resultsTitle')), findsOneWidget);
    expect(find.byIcon(Icons.menu), findsNothing);
  });

  for (final language in ['en', 'ur']) {
    testWidgets('fits a small phone with large text ($language)', (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      await _app('institution_admin', me: {'language': language}).start(tester);
      for (var i = 0; i < 12; i++) {
        await tester.drag(find.byType(ListView).first, const Offset(0, -500));
        await tester.pump();
        expect(tester.takeException(), isNull);
      }
      for (var i = 0; i < 12; i++) {
        await tester.drag(find.byType(ListView).first, const Offset(0, 500));
      }
      await tester.pumpAndSettle();
      await _menu(tester);
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('meets the guidelines for size, labels and contrast', (tester) async {
    final handle = tester.ensureSemantics();
    await _app('institution_admin').start(tester);
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    await expectLater(tester, meetsGuideline(textContrastGuideline));
    handle.dispose();
  });
}
