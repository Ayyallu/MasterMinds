// US-82: the home of faculty, Heads of Department and College Admins.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/core/format.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/core/widgets.dart' show ActionBar;
import 'package:masterminds_app/features/student/reminders.dart' show clockProvider;
import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

import 'staff_support.dart';
import 'support.dart';

Future<void> _menu(WidgetTester tester) async {
  await tester.tap(find.byIcon(Icons.menu));
  await tester.pumpAndSettle();
}

Finder _tile(String label, int number) => find.bySemanticsLabel('$label: $number');

void main() {
  testWidgets('faculty see their own work and nothing of the College Admin', (tester) async {
    final app = staffApp('teacher');
    await app.start(tester);
    expect(find.text('Your courses and exams'), findsOneWidget);
    expect(find.text('Faculty'), findsOneWidget);
    expect(_tile('Drafts', 2), findsOneWidget);
    expect(_tile('My questions in review', 7), findsOneWidget);
    expect(find.textContaining('Students waiting'), findsNothing);
    await scrollTo(tester, find.text('Live test'));
    expect(find.text('Waiting for your approval'), findsNothing);
    await scrollTo(tester, find.text('Next test'));
    await scrollTo(tester, find.text('CS301 Operating Systems'));
    expect(find.text('42 students'), findsOneWidget);
    await scrollTo(tester, find.text('Jobs: 3 · Questions: 30'));
    expect(find.text('AI budget this month'), findsNothing);
  });

  testWidgets('a College Admin sees approvals, students waiting and the budget', (tester) async {
    await staffApp('institution_admin').start(tester);
    expect(find.text('College Admin'), findsOneWidget);
    expect(_tile('Students waiting for approval', 4), findsOneWidget);
    await scrollTo(tester, find.text('Other department'));
    expect(find.text('Waiting for your approval'), findsOneWidget);
    await scrollTo(tester, find.text('Above 80%'));
    expect(find.text('₹850.00 of ₹1000.00'), findsOneWidget);
    expect(find.text('AI budget used: 85%'), findsOneWidget);
  });

  testWidgets('a Head of Department sees the exams of their department to decide', (tester) async {
    await staffApp('teacher', hod: true).start(tester);
    expect(_tile('Questions to review', 12), findsOneWidget);
    expect(find.text('Head of Department'), findsOneWidget);
    await scrollTo(tester, find.text('Waiting test'));
    expect(find.text('Other department'), findsNothing);
  });

  testWidgets('a number opens its list, filtered the same way', (tester) async {
    final app = staffApp('institution_admin');
    await app.start(tester);
    await tapOn(tester, _tile('Drafts', 2));
    expect(find.text('Draft test'), findsOneWidget);
    expect(find.text('Live test'), findsNothing);

    await tapOn(tester, find.text('All'));
    expect(find.text('Live test'), findsOneWidget);
    expect(find.text('Old test'), findsNothing);

    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tapOn(tester, _tile('Students waiting for approval', 4));
    expect(find.text('Meena Test'), findsOneWidget);
    expect(find.text('21CS042'), findsOneWidget);
    expect(app.api.to('GET $base/members').single.url.queryParameters, {
      'status': 'pending',
      'page': '1',
      'page_size': '200',
    });
  });

  testWidgets('questions in review: own ones for faculty', (tester) async {
    for (final (role, label, mine) in [
      ('teacher', 'My questions in review', true),
      ('institution_admin', 'Questions in review', false),
    ]) {
      final app = staffApp(role);
      await tester.pumpWidget(const SizedBox());
      await app.start(tester);
      await tapOn(tester, _tile(label, 7));
      expect(find.textContaining('Which one is a scheduler?', findRichText: true), findsOneWidget);
      expect(jsonDecode(app.api.to('POST $base/questions/search').single.body), {
        'status': 'in_review',
        if (mine) 'mine': true,
      });
    }
  });

  testWidgets('the menu has only what the role has', (tester) async {
    await staffApp('teacher').start(tester);
    await _menu(tester);
    expect(find.widgetWithText(ListTile, 'Exams'), findsOneWidget);
    expect(find.widgetWithText(ListTile, 'Students waiting for approval'), findsNothing);

    await tester.pumpWidget(const SizedBox());
    final app = staffApp('institution_admin');
    await app.start(tester);
    await _menu(tester);
    expect(find.widgetWithText(ListTile, 'Students waiting for approval'), findsOneWidget);
    await tapOn(tester, find.widgetWithText(ListTile, 'Open the website'));
    await tester.pumpAndSettle();
    expect('${app.opened.single}', 'https://mm.example/admin');
  });

  testWidgets('settings and sign out', (tester) async {
    final app = staffApp('teacher');
    await app.start(tester);
    await _menu(tester);
    await tapOn(tester, find.widgetWithText(ListTile, 'Settings'));
    expect(find.byKey(const Key('theme')), findsOneWidget);
    expect(find.text('Exam reminders'), findsNothing);
    await tapOn(tester, find.text(tr('password.title')));
    expect(find.text(tr('password.submit')), findsOneWidget);
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await tester.tap(find.byType(BackButton));
    await tester.pumpAndSettle();
    await _menu(tester);
    await tapOn(tester, find.text('Sign out'));
    expect(app.tokens.value, isNull);
    expect(find.text('Your courses and exams'), findsNothing);
  });

  testWidgets('without a connection it says so and tries again', (tester) async {
    final app = staffApp('teacher');
    app.api.on['GET $base/dashboard'] = (_) => (503, {'detail': 'Busy'});
    await app.start(tester);
    expect(find.text('Try again'), findsOneWidget);
    app.api.on['GET $base/dashboard'] = (_) => (200, dashboard());
    await tapOn(tester, find.text('Try again'));
    expect(_tile('Drafts', 2), findsOneWidget);
  });

  testWidgets('an answer of an unexpected shape is an error, not a crash', (tester) async {
    final app = staffApp('teacher');
    app.api.on['GET $base/dashboard'] = (_) => (200, {'role': 'faculty'});
    await app.start(tester);
    expect(find.text(tr('app.serverError')), findsOneWidget);
    expect(tester.takeException(), isNull);
  });

  testWidgets('faculty in one college and student in another: each has its home', (tester) async {
    Map<String, Object?> me(int last) => {
      'full_name': 'Rao Kumar',
      'colleges': [abcMe, xyzMe],
      'roles_by_institution': {
        '1': ['teacher'],
        '2': ['student'],
      },
      'last_institution_id': last,
    };
    final app = staffApp('teacher', me: me(1));
    app.api.on['GET /public/colleges/XYZ'] = (_) => (200, {...xyzMe, 'has_logo': false});
    app.api.on['PUT /auth/me/college'] = (request) {
      app.api.student(me: me(2));
      return app.api.on['GET /auth/me']!(request);
    };
    await app.start(tester);
    expect(find.text('Your courses and exams'), findsOneWidget);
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
      await staffApp('institution_admin', me: {'language': language}).start(tester);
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
      expect(
        find.widgetWithText(ListTile, translate(language, 'adminQuestions.questionBank')),
        findsOneWidget,
      );
      expect(tester.takeException(), isNull);
    });
  }

  testWidgets('meets the guidelines for size, labels and contrast', (tester) async {
    final handle = tester.ensureSemantics();
    await staffApp('institution_admin').start(tester);
    await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
    await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
    await expectLater(tester, meetsGuideline(textContrastGuideline));
    handle.dispose();
  });

  group('deciding on an exam (US-83)', () {
    const path = '$base/exams/3';
    Map<String, Object?> exam({String status = 'awaiting_approval', int department = 5, String? reason}) => {
      ...examRow(3, 'Waiting test', status),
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
      final app = staffApp(role, me: me);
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
      await tapOn(tester, _tile('Awaiting approval', 2));
      await tapOn(tester, find.text('Waiting test'));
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
      await scrollTo(tester, find.text('10 × Single choice · Easy · Apply · CO1'));
      expect(find.text('5 × Any type'), findsOneWidget);
      expect(find.text('Blueprint: 15 questions'), findsOneWidget);

      a.api.on['POST $path/approve'] = (_) {
        a.api.on['GET $path'] = (_) => (200, exam(status: 'approved'));
        return (200, exam(status: 'approved'));
      };
      await tapOn(tester, find.text('Approve'));
      expect(find.text('Exam approved.'), findsOneWidget);
      expect(find.text('Approve'), findsNothing);
      expect(a.api.to('POST $path/approve'), hasLength(1));
    });

    testWidgets('chosen questions with tags and coverage, no keys', (tester) async {
      await open(tester, app('institution_admin', chosen: true));
      await scrollTo(tester, find.text('Coverage (2 marks)'));
      await scrollTo(tester, find.textContaining('Questions: 0'));
      expect(find.textContaining('CO2'), findsOneWidget);
      expect(find.textContaining('Remember'), findsNothing);
      await scrollTo(tester, find.textContaining('Five', findRichText: true));
      expect(find.text('1 · Single choice · Easy · Marks: 2 · CO1 · Apply'), findsOneWidget);
    });

    testWidgets('too few questions: says which rule is short and changes nothing', (tester) async {
      final a = app('institution_admin');
      const message =
          'Not enough approved questions for this exam. Easy single-answer MCQ: 4 of 10 available.';
      a.api.on['POST $path/approve'] = (_) => (409, {'detail': message});
      await open(tester, a);
      await tapOn(tester, find.text('Approve'));
      expect(find.text(message), findsOneWidget);
      expect(find.text('Approve'), findsOneWidget);
      expect(find.text('Exam approved.'), findsNothing);
    });

    testWidgets('sending back needs a reason, which is kept when the connection fails', (tester) async {
      final a = app('teacher', me: hodMe);
      await open(tester, a);
      await tapOn(tester, find.text('Send back'));
      final send = find.descendant(of: find.byType(AlertDialog), matching: find.text('Send back'));
      await tapOn(tester, send);
      expect(find.text('A reason is required'), findsOneWidget);
      expect(a.api.to('POST $path/reject'), isEmpty);

      await tester.enterText(find.byType(TextField), '  Add   questions on CO2 ');
      a.api.offline = true;
      await tapOn(tester, send);
      expect(find.text(tr('app.network')), findsOneWidget);

      a.api.offline = false;
      a.api.on['POST $path/reject'] = (_) {
        a.api.on['GET $path'] = (_) => (200, exam(status: 'draft', reason: 'Add questions on CO2'));
        return (200, exam(status: 'draft'));
      };
      await tapOn(tester, send);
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
      await tapOn(tester, find.text('Approve'));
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
      await tapOn(tester, find.text(translate('ur', 'reviewReason.sendBack')));
      expect(tester.takeException(), isNull);
    });
  });

  group('running an exam (US-85)', () {
    const path = '$base/exams/3';
    final now = DateTime.utc(2026, 12, 27, 6);
    Map<String, Object?> exam(
      String status, {
      String? start = '2026-12-28T04:30:00Z',
      String? end = '2026-12-28T10:30:00Z',
    }) => {
      ...examRow(3, 'My test', status),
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
      app = staffApp(role)..overrides.add(clockProvider.overrideWithValue(() => now));
      set(value);
      app.api.on['GET $path/preview'] = (_) => (200, <Object>[]);
      app.api.on['GET $path/coverage'] = (_) =>
          (200, {'total_marks': 0, 'questions': 0, 'by_co': <Object>[], 'by_bloom': <Object>[]});
      app.api.on['GET $base/profile'] = (_) => (200, {'time_zone': 'America/New_York'});
      await app.start(tester);
      await app.go(tester, '/staff/exams/3');
    }

    /// Answers an action and changes the exam to [status].
    void answer(String action, String status) => app.api.on['POST $path/$action'] = (_) {
      set(exam(status));
      return (200, exam(status));
    };

    Future<void> menu(WidgetTester tester, String item) async {
      await tapOn(tester, find.byTooltip('More actions'));
      await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
    }

    Finder inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));

    testWidgets('schedules in the college\'s time zone', (tester) async {
      await open(tester, exam('approved', start: null, end: null));
      answer('schedule', 'scheduled');
      await tapOn(tester, find.text('Schedule'));
      expect(inDialog('America/New_York'), findsOneWidget);
      await tapOn(tester, inDialog('Schedule'));
      expect(find.text('Choose a start and an end.'), findsOneWidget);

      // The day and time offered: today in the college's zone, at 9.
      final there = tz.getLocation('America/New_York');
      final today = tz.TZDateTime.now(there);
      final start = tz.TZDateTime(there, today.year, today.month, today.day, 9);
      String utc(DateTime time) =>
          DateTime.fromMillisecondsSinceEpoch(time.millisecondsSinceEpoch, isUtc: true).toIso8601String();
      await tapOn(tester, find.widgetWithText(PickField, 'Start'));
      await tapOn(tester, find.text('OK'));
      await tapOn(tester, find.text('OK'));
      // 90 minutes later, the length of the exam.
      expect(find.textContaining('10:30'), findsOneWidget);
      await tapOn(tester, inDialog('Schedule'));
      expect(app.api.bodyOf('POST $path/schedule'), {
        'start_at': utc(start),
        'end_at': utc(start.add(const Duration(minutes: 90))),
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
      await tapOn(tester, find.text('Close exam now'));
      expect(find.textContaining('Attempts in progress are submitted'), findsOneWidget);
      await tapOn(tester, find.text('Cancel'));
      expect(app.api.to('POST $path/close'), isEmpty);
      await tapOn(tester, find.text('Close exam now'));
      await tapOn(tester, inDialog('Close exam'));
      expect(app.api.to('POST $path/close'), hasLength(1));
      expect(find.text('Closed'), findsOneWidget);
    });

    testWidgets('cancelling needs a reason', (tester) async {
      await open(tester, exam('scheduled'));
      answer('cancel', 'cancelled');
      await menu(tester, 'Cancel exam');
      await tapOn(tester, inDialog('Cancel exam'));
      expect(find.text('A reason is required'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Moved to next term');
      await tapOn(tester, inDialog('Cancel exam'));
      expect(app.api.bodyOf('POST $path/cancel'), {'reason': 'Moved to next term'});
      expect(find.text('Cancelled'), findsOneWidget);
      expect(find.byTooltip('More actions'), findsNothing);
    });

    testWidgets('a live exam is closed, not cancelled', (tester) async {
      await open(tester, exam('live'));
      await menu(tester, 'Cancel exam');
      expect(find.textContaining('it cannot be cancelled'), findsOneWidget);
      expect(find.byType(TextField), findsNothing);
      await tapOn(tester, inDialog('Close exam now'));
      expect(find.text('Close this exam now?'), findsOneWidget);
    });

    testWidgets('reopen and archive', (tester) async {
      await open(tester, exam('approved'));
      answer('reopen', 'draft');
      await menu(tester, 'Reopen');
      await tapOn(tester, inDialog('Reopen'));
      expect(find.text('Draft'), findsOneWidget);

      await tester.pumpWidget(const SizedBox());
      await open(tester, exam('published'));
      answer('archive', 'archived');
      await tapOn(tester, find.text('Archive'));
      await tapOn(tester, inDialog('Archive'));
      expect(find.text('Archived'), findsOneWidget);
    });

    testWidgets('faculty have none of these', (tester) async {
      for (final status in ['approved', 'scheduled', 'live', 'published']) {
        await tester.pumpWidget(const SizedBox());
        await open(tester, exam(status), role: 'teacher');
        expect(find.byTooltip('More actions'), findsNothing);
        expect(find.byType(ActionBar), findsNothing);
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
      await tapOn(tester, inDialog('Reopen'));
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
