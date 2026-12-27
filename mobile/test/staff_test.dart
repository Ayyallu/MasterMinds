// US-82: the home of faculty, Heads of Department and College Admins.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/core/format.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/student/reminders.dart' show clockProvider;
import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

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
  api.on['GET /public/colleges/ABC'] = (_) => (
    200,
    {
      ...FakeApi.abc,
      'enabled_languages': ['en', 'ur'],
      'default_language': 'en',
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
      expect(find.widgetWithText(ListTile, translate(language, 'admin.questionsInReview')), findsOneWidget);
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

  group('deciding on an exam (US-83)', () {
    const path = '$_base/exams/3';
    Map<String, Object?> exam({String status = 'awaiting_approval', int department = 5, String? reason}) => {
      ..._exam(3, 'Waiting test', status),
      'department_id': department,
      'num_questions': 15,
      'duration_minutes': 60,
      'attempt_limit': 1,
      'late_entry_minutes': 10,
      'rejection_reason': reason,
      'randomize': true,
      'result_release_rule': 'manual',
      'frozen': status != 'awaiting_approval',
      'timezone': 'Asia/Kolkata',
      'weightage': 20.0,
      'negative_marking': false,
      'distribution': [
        {'count': 10, 'type': 'single_mcq', 'difficulty': 'easy', 'bloom_level': 'apply', 'co_code': 'CO1'},
        {'count': 5, 'type': null, 'difficulty': null},
      ],
    };

    TestApp app(String role, {Map<String, Object?> me = const {}, bool chosen = false}) {
      final app = _app(role, me: me);
      app.api.on['GET $path'] = (_) => (200, exam(status: chosen ? 'approved' : 'awaiting_approval'));
      app.api.on['GET $path/preview'] = (_) => (
        200,
        [
          if (chosen)
            {
              'version_id': 9,
              'text': r'What is $x^2$ for 2?',
              'type': 'single_mcq',
              'difficulty': 'easy',
              'marks': 2,
              'co_code': 'CO1',
              'bloom_level': 'apply',
              'options': [
                {'id': 1, 'text': 'Four', 'is_correct': null},
                {'id': 2, 'text': 'Five', 'is_correct': null},
              ],
            },
        ],
      );
      app.api.on['GET $path/coverage'] = (_) => (
        200,
        {
          'total_marks': chosen ? 2 : 0,
          'questions': chosen ? 1 : 0,
          'by_co': [
            {'code': 'CO1', 'description': 'Schedule', 'questions': 1, 'marks': 2, 'percent': 100.0},
            {'code': 'CO2', 'description': 'Page', 'questions': 0, 'marks': 0, 'percent': 0.0},
          ],
          'by_bloom': [
            {'level': 'remember', 'label': 'Remember', 'questions': 0, 'marks': 0, 'percent': 0.0},
            {'level': 'apply', 'label': 'Apply', 'questions': 1, 'marks': 2, 'percent': 100.0},
          ],
        },
      );
      return app;
    }

    Future<void> open(WidgetTester tester, TestApp app) async {
      await app.start(tester);
      await _tap(tester, _tile('Awaiting approval', 2));
      await _tap(tester, find.text('Waiting test'));
      expect(find.text('Exam'), findsOneWidget);
    }

    const hodMe = {
      'hod_by_institution': {
        '1': [5],
      },
    };

    testWidgets('shows settings and rules, and approves', (tester) async {
      final a = app('institution_admin');
      await open(tester, a);
      expect(find.text('20%'), findsOneWidget);
      await _to(tester, find.text('10 × Single choice · Easy · Apply · CO1'));
      expect(find.text('5 × Any type'), findsOneWidget);
      expect(find.text('Blueprint: 15 questions'), findsOneWidget);

      a.api.on['POST $path/approve'] = (_) {
        a.api.on['GET $path'] = (_) => (200, exam(status: 'approved'));
        return (200, exam(status: 'approved'));
      };
      await _tap(tester, find.text('Approve'));
      expect(find.text('Exam approved.'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
      expect(a.api.to('POST $path/approve'), hasLength(1));
    });

    testWidgets('chosen questions with tags and coverage, no keys', (tester) async {
      await open(tester, app('institution_admin', chosen: true));
      await _to(tester, find.text('Coverage (2 marks)'));
      await _to(tester, find.textContaining('Questions: 0'));
      expect(find.textContaining('CO2'), findsOneWidget);
      expect(find.textContaining('Remember'), findsNothing);
      await _to(tester, find.textContaining('Five', findRichText: true));
      expect(find.text('1 · Single choice · Easy · Marks: 2 · CO1 · Apply'), findsOneWidget);
    });

    testWidgets('too few questions: says which rule is short and changes nothing', (tester) async {
      final a = app('institution_admin');
      const message =
          'Not enough approved questions for this exam. Easy single-answer MCQ: 4 of 10 available.';
      a.api.on['POST $path/approve'] = (_) => (409, {'detail': message});
      await open(tester, a);
      await _tap(tester, find.text('Approve'));
      expect(find.text(message), findsOneWidget);
      expect(find.text('Approve'), findsOneWidget);
      expect(find.text('Exam approved.'), findsNothing);
    });

    testWidgets('sending back needs a reason, which is kept when the connection fails', (tester) async {
      final a = app('teacher', me: hodMe);
      await open(tester, a);
      await _tap(tester, find.text('Send back'));
      final send = find.descendant(of: find.byType(AlertDialog), matching: find.text('Send back'));
      await _tap(tester, send);
      expect(find.text('A reason is required'), findsOneWidget);
      expect(a.api.to('POST $path/reject'), isEmpty);

      await tester.enterText(find.byType(TextField), '  Add   questions on CO2 ');
      a.api.offline = true;
      await _tap(tester, send);
      expect(find.text(tr('app.network')), findsOneWidget);

      a.api.offline = false;
      a.api.on['POST $path/reject'] = (_) {
        a.api.on['GET $path'] = (_) => (200, exam(status: 'draft', reason: 'Add questions on CO2'));
        return (200, exam(status: 'draft'));
      };
      await _tap(tester, send);
      expect(a.api.bodyOf('POST $path/reject'), {'reason': 'Add questions on CO2'});
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('Sent back: Add questions on CO2'), findsOneWidget);
    });

    testWidgets('no buttons for faculty or the head of another department', (tester) async {
      for (final me in [
        const <String, Object?>{},
        {
          'hod_by_institution': {
            '1': [6],
            '2': [5],
          },
        },
      ]) {
        await tester.pumpWidget(const SizedBox());
        await open(tester, app('teacher', me: me));
        expect(find.text('Approve'), findsNothing);
        expect(find.text('Send back'), findsNothing);
      }
    });

    testWidgets('someone was faster: the message and the new status', (tester) async {
      final a = app('teacher', me: hodMe);
      await open(tester, a);
      a.api.on['POST $path/approve'] = (_) => (409, {'detail': "This action isn't available now."});
      a.api.on['GET $path'] = (_) => (200, exam(status: 'draft', reason: 'Too long'));
      await _tap(tester, find.text('Approve'));
      expect(find.text("This action isn't available now."), findsOneWidget);
      expect(find.text('Draft'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
    });

    testWidgets('fits a small phone with large text', (tester) async {
      tester.view.physicalSize = const Size(360, 740);
      tester.view.devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
      final a = app('institution_admin', me: {'language': 'ur'}, chosen: true);
      a.api.on['GET $path'] = (_) => (200, exam());
      await a.start(tester);
      await a.go(tester, '/staff/exams/3');
      for (var i = 0; i < 10; i++) {
        await tester.drag(find.byType(ListView).last, const Offset(0, -400));
        await tester.pump();
        expect(tester.takeException(), isNull);
      }
      await _tap(tester, find.text(translate('ur', 'reviewReason.sendBack')));
      expect(tester.takeException(), isNull);
    });
  });

  group('running an exam (US-85)', () {
    const path = '$_base/exams/3';
    final now = DateTime.utc(2026, 12, 27, 6);
    Map<String, Object?> exam(
      String status, {
      String? start = '2026-12-28T04:30:00Z',
      String? end = '2026-12-28T10:30:00Z',
    }) => {
      ..._exam(3, 'My test', status),
      'start_at': start,
      'end_at': end,
      'department_id': 5,
      'num_questions': 15,
      'duration_minutes': 90,
      'attempt_limit': 1,
      'randomize': true,
      'result_release_rule': 'manual',
      'timezone': 'Asia/Kolkata',
      'distribution': <Object>[],
    };

    late TestApp app;
    void set(Map<String, Object?> value) => app.api.on['GET $path'] = (_) => (200, value);

    Future<void> open(
      WidgetTester tester,
      Map<String, Object?> value, {
      String role = 'institution_admin',
    }) async {
      app = _app(role)..overrides.add(clockProvider.overrideWithValue(() => now));
      set(value);
      app.api.on['GET $path/preview'] = (_) => (200, <Object>[]);
      app.api.on['GET $path/coverage'] = (_) =>
          (200, {'total_marks': 0, 'questions': 0, 'by_co': <Object>[], 'by_bloom': <Object>[]});
      app.api.on['GET $_base/profile'] = (_) => (200, {'time_zone': 'America/New_York'});
      await app.start(tester);
      await app.go(tester, '/staff/exams/3');
    }

    /// Answers an action and changes the exam to [status].
    void answer(String action, String status) => app.api.on['POST $path/$action'] = (_) {
      set(exam(status));
      return (200, exam(status));
    };

    Future<void> menu(WidgetTester tester, String item) async {
      await _tap(tester, find.byTooltip('More actions'));
      await _tap(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
    }

    Finder inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));

    testWidgets('schedules in the college\'s time zone', (tester) async {
      await open(tester, exam('approved', start: null, end: null));
      answer('schedule', 'scheduled');
      await _tap(tester, find.text('Schedule'));
      expect(inDialog('America/New_York'), findsOneWidget);
      await _tap(tester, inDialog('Schedule'));
      expect(find.text('Choose a start and an end.'), findsOneWidget);

      await _tap(tester, find.widgetWithText(PickField, 'Start'));
      await _tap(tester, find.text('30'));
      await _tap(tester, find.text('OK'));
      await _tap(tester, find.text('OK'));
      // 90 minutes later, the length of the exam.
      expect(find.textContaining('10:30'), findsOneWidget);
      await _tap(tester, inDialog('Schedule'));
      expect(app.api.bodyOf('POST $path/schedule'), {
        'start_at': '2026-12-30T14:00:00.000Z',
        'end_at': '2026-12-30T15:30:00.000Z',
        'timezone': 'America/New_York',
      });
      expect(find.text('Exam scheduled.'), findsOneWidget);
    });

    testWidgets('shows the times in the exam\'s zone and in mine', (tester) async {
      await open(tester, exam('scheduled'));
      expect(find.textContaining(RegExp(r'10:00\sAM\nAsia/Kolkata\nYour time: ')), findsOneWidget);
    });

    testWidgets('closing warns first', (tester) async {
      await open(tester, exam('live'));
      answer('close', 'closed');
      await _tap(tester, find.text('Close exam now'));
      expect(find.textContaining('Attempts in progress are submitted'), findsOneWidget);
      await _tap(tester, find.text('Cancel'));
      expect(app.api.to('POST $path/close'), isEmpty);
      await _tap(tester, find.text('Close exam now'));
      await _tap(tester, inDialog('Close exam'));
      expect(app.api.to('POST $path/close'), hasLength(1));
      expect(find.text('Closed'), findsOneWidget);
    });

    testWidgets('cancelling needs a reason', (tester) async {
      await open(tester, exam('scheduled'));
      answer('cancel', 'cancelled');
      await menu(tester, 'Cancel exam');
      await _tap(tester, inDialog('Cancel exam'));
      expect(find.text('A reason is required'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Moved to next term');
      await _tap(tester, inDialog('Cancel exam'));
      expect(app.api.bodyOf('POST $path/cancel'), {'reason': 'Moved to next term'});
      expect(find.text('Cancelled'), findsOneWidget);
      expect(find.byTooltip('More actions'), findsNothing);
    });

    testWidgets('a live exam is closed, not cancelled', (tester) async {
      await open(tester, exam('live'));
      await menu(tester, 'Cancel exam');
      expect(find.textContaining('it cannot be cancelled'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      await _tap(tester, inDialog('Close exam now'));
      expect(find.text('Close this exam now?'), findsOneWidget);
    });

    testWidgets('reopen and archive', (tester) async {
      await open(tester, exam('approved'));
      answer('reopen', 'draft');
      await menu(tester, 'Reopen');
      await _tap(tester, inDialog('Reopen'));
      expect(find.text('Draft'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await open(tester, exam('published'));
      answer('archive', 'archived');
      await _tap(tester, find.text('Archive'));
      await _tap(tester, inDialog('Archive'));
      expect(find.text('Archived'), findsOneWidget);
    });

    testWidgets('faculty have none of these', (tester) async {
      for (final status in ['approved', 'scheduled', 'live', 'published']) {
        await tester.pumpWidget(const SizedBox());
        await open(tester, exam(status), role: 'teacher');
        expect(find.byTooltip('More actions'), findsNothing);
        expect(find.byType(FilledButton), findsNothing);
      }
    });

    testWidgets('the status changes by itself when the time comes', (tester) async {
      await open(tester, exam('scheduled', start: '2026-12-27T06:01:00Z'));
      expect(find.text('Scheduled'), findsOneWidget);
      set(exam('live'));
      await tester.pump(const Duration(seconds: 63));
      await tester.pumpAndSettle();
      expect(find.text('Live'), findsOneWidget);
      expect(find.text('Close exam now'), findsOneWidget);
    });

    testWidgets('a refusal is shown and the exam is loaded again', (tester) async {
      await open(tester, exam('approved'));
      app.api.on['POST $path/reopen'] = (_) =>
          (409, {'detail': 'Only approved/scheduled exams can be reopened'});
      set(exam('cancelled'));
      await menu(tester, 'Reopen');
      await _tap(tester, inDialog('Reopen'));
      expect(find.text('Only approved/scheduled exams can be reopened'), findsOneWidget);
      expect(find.text('Cancelled'), findsOneWidget);
    });
  });

  test('wall-clock times survive a change to summer time', () {
    final berlin = knownZones['Europe/Berlin']!;
    expect(tz.TZDateTime(berlin, 2027, 3, 27, 9).toUtc().hour, 8);
    expect(tz.TZDateTime(berlin, 2027, 3, 29, 9).toUtc().hour, 7);
    expect(knownZones.keys, containsAll(['UTC', 'Asia/Kolkata', 'Asia/Dubai', 'America/New_York']));
  });
}
