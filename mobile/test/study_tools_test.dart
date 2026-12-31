// US-126 to US-129: course material, the demo exam, the exam calendar and
// reported questions.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/exam/exam_clock.dart';
import 'package:material_ui/material_ui.dart';
import 'package:printing/printing.dart';

import 'staff_support.dart';
import 'support.dart';

Map<String, Object?> _exam(
  int id,
  String title,
  DateTime start, {
  bool practice = false,
  String status = 'scheduled',
  List<Object> attempts = const [],
}) => {
  'id': id,
  'institution_id': 1,
  'title': title,
  'course_code': 'CS301',
  'course_name': 'Operating Systems',
  'exam_type': practice ? 'Practice' : 'CIA-1',
  'status': status,
  'start_at': start.toUtc().toIso8601String(),
  'end_at': start.add(const Duration(hours: 2)).toUtc().toIso8601String(),
  'time_zone': 'Asia/Kolkata',
  'duration_minutes': 60,
  'attempt_limit': 1,
  'results_published': false,
  'can_start': false,
  'practice': practice,
  'attempts': attempts,
};

Map<String, Object?> _attempt(String status) => {'id': 31, 'attempt_no': 1, 'status': status};

class _Clock extends ExamClock {
  Duration passed = Duration.zero;
  @override
  Duration get running => passed;
}

Future<TestApp> _student(
  WidgetTester tester, {
  List<Object> exams = const [],
  MemorySettings? settings,
  _Clock? clock,
}) async {
  final app = TestApp(settings: settings)..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api
    ..student()
    ..on['GET /student/exams'] = ((_) => (200, exams))
    ..on['GET /student/profile'] = ((_) => (200, {'full_name': 'Test Student', 'roll_number': '23CS001'}));
  if (clock != null) app.overrides.add(examClockProvider.overrideWithValue(clock));
  await app.start(tester);
  return app;
}

void main() {
  group('course material (US-126)', () {
    Map<String, Object?> material({bool locked = false}) => {
      'courses': [
        {
          'id': 5,
          'code': 'CS301',
          'name': 'Operating Systems',
          'locked': locked,
          'locked_until': locked ? '2030-01-01T10:00:00Z' : null,
          'files': [
            if (!locked) ...[
              {
                'id': 3,
                'title': 'Unit 1',
                'filename': 'unit1.pdf',
                'content_type': 'application/pdf',
                'size_bytes': 250000,
                'page_count': 12,
              },
              {
                'id': 4,
                'title': 'Reading list',
                'filename': 'list.txt',
                'content_type': 'text/plain',
                'size_bytes': 900,
                'page_count': null,
              },
            ],
          ],
        },
      ],
    };

    testWidgets('is read in the app, saved, and closed by an exam', (tester) async {
      final app = await _student(tester);
      app.api
        ..on['GET /student/material'] = ((_) => (200, material()))
        ..on['GET /student/material/3'] = ((_) => (200, utf8.encode('%PDF-1.4')))
        ..on['GET /student/material/4'] = ((_) => (200, utf8.encode('Silberschatz, chapter 8')));
      await scrollTo(tester, find.text('Course material'));
      await tapOn(tester, find.text('Course material'));
      expect(find.textContaining('PDF · 12 pages'), findsOneWidget);

      await tapOn(tester, find.text('Open').last);
      expect(find.text('Silberschatz, chapter 8'), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();

      await tester.tap(find.text('Open').first);
      await tester.pump();
      await tester.pump(const Duration(seconds: 1));
      expect(find.byType(PdfPreview), findsOneWidget);
      await tester.pageBack();
      await tester.pumpAndSettle();

      await tapOn(tester, find.text('Save').first);
      expect(app.files.shared.single.name, 'unit1.pdf');
      expect(app.files.shared.single.type, 'application/pdf');

      // An exam starts while the page is open.
      app.api
        ..on['GET /student/material'] = ((_) => (200, material(locked: true)))
        ..on['GET /student/material/3'] = ((_) =>
            (409, {'detail': 'Course material is closed while you have an exam', 'locked': true}));
      await tapOn(tester, find.text('Save').first);
      expect(find.textContaining('Closed while you have an exam, until'), findsOneWidget);
      expect(find.text('Unit 1'), findsNothing);
      expect(app.files.shared, hasLength(1));
    });
  });

  group('the demo (US-127)', () {
    testWidgets('is the real screen, sends nothing and is offered until it is done', (tester) async {
      final app = await _student(tester);
      await tapOn(tester, find.widgetWithText(OutlinedButton, 'Try the exam screen'));
      final asked = app.api.requests.length;
      expect(find.text('Demo, nothing is saved'), findsOneWidget);
      expect(find.textContaining('Question 1 of 5'), findsOneWidget);
      await tapOn(tester, find.text('Mars'));
      Future<void> next() => tapOn(tester, find.byIcon(Icons.arrow_forward));
      await next();
      await tapOn(tester, find.text('2'));
      await tapOn(tester, find.text('8'));
      await next();
      await tapOn(tester, find.text('True'));
      await next();
      await tester.enterText(find.byKey(const Key('number')), 'sixty');
      await next();
      await tester.enterText(find.byKey(const Key('written')), 'I like maths.');
      expect(find.text('Demo, nothing is saved'), findsOneWidget);
      Future<void> submit() async {
        await tapOn(tester, find.byKey(const Key('submit')));
        await tapOn(tester, find.widgetWithText(FilledButton, 'Submit exam'));
      }

      await submit();
      expect(find.text(tr('exam.correctFirst', {'questions': '4'})), findsOneWidget);
      await tapOn(tester, find.byTooltip('Previous question'));
      await tester.enterText(find.byKey(const Key('number')), '60');
      await next();
      await submit();
      expect(find.text('It worked'), findsOneWidget);
      expect(app.api.requests.length, asked);
      expect(app.data.saved.keys.where((part) => part.contains('answer')), isEmpty);

      await tapOn(tester, find.text('Try again'));
      expect(find.textContaining('Question 1 of 5'), findsOneWidget);
      expect(find.textContaining('0/5'), findsOneWidget);
      await tester.binding.handlePopRoute();
      await tester.pumpAndSettle();
      expect(find.byIcon(Icons.person_outline), findsOneWidget);
      expect(find.text('Try the exam screen', skipOffstage: false), findsNothing);
      await tapOn(tester, find.byIcon(Icons.person_outline));
      await tapOn(tester, find.text('Try the exam screen'));
      expect(find.text('Demo, nothing is saved'), findsOneWidget);
      await app.go(tester, '/student');
    });

    testWidgets('ends by itself after 5 minutes', (tester) async {
      final clock = _Clock();
      final app = await _student(tester, clock: clock);
      await app.go(tester, '/student/try');
      expect(find.text('05:00'), findsOneWidget);
      clock.passed = const Duration(minutes: 4, seconds: 5);
      await tester.pump(const Duration(seconds: 1));
      expect(find.text('00:55'), findsOneWidget);
      clock.passed = const Duration(minutes: 5);
      await tester.pump(const Duration(seconds: 1));
      await tester.pumpAndSettle();
      expect(find.textContaining('The time ran out'), findsOneWidget);
    });

    for (final status in ['submitted', 'in_progress']) {
      testWidgets('is not offered with an attempt that is $status', (tester) async {
        final app = await _student(
          tester,
          exams: [
            _exam(4, 'CIA-1', DateTime.now(), status: 'live', attempts: [_attempt(status)]),
          ],
        );
        expect(find.text('Try the exam screen', skipOffstage: false), findsNothing);
        await app.go(tester, '/student/profile');
        expect(
          find.text('Try the exam screen', skipOffstage: false),
          status == 'submitted' ? findsOneWidget : findsNothing,
        );
      });
    }
  });

  group('the calendar (US-128)', () {
    final now = DateTime.now();
    // Two months ahead, so that this month is empty.
    final day = DateTime(now.year, now.month + 2, 12, 10);
    late final month = DateFormat.yMMMM('en').format(day);

    testWidgets('shows a month by day and puts an exam into the phone\'s calendar', (tester) async {
      final exams = [
        _exam(1, 'Unit test 2', day),
        _exam(2, 'Try unit 2', day.add(const Duration(days: 2)), practice: true),
      ];
      final app = await _student(tester, exams: exams);
      app.api.on['GET /student/exams/1/calendar.ics'] = (_) => (200, utf8.encode('BEGIN:VCALENDAR'));
      await tapOn(tester, find.text('Exam calendar'));
      expect(find.textContaining('No exams in'), findsOneWidget);
      await tapOn(tester, find.text('Go to $month'));
      expect(find.text(DateFormat.MMMMEEEEd('en').format(day)), findsOneWidget);
      expect(find.text('CS301 Operating Systems · 60 min'), findsNWidgets(2));
      expect(find.text('Practice test'), findsOneWidget);
      await tapOn(tester, find.text('Unit test 2'));
      expect(find.textContaining('Your college planned it in Asia/Kolkata'), findsOneWidget);
      await tapOn(tester, find.text('Add to my calendar'));
      expect(app.files.shared.single.name, 'exam-1.ics');
      expect(app.files.shared.single.type, 'text/calendar');
      await tapOn(tester, find.text('Close'));

      // The college moves the exam.
      exams[0] = _exam(1, 'Unit test 2', day.add(const Duration(days: 1)));
      await app.go(tester, '/student');
      await tester.drag(find.byType(ListView), const Offset(0, 1000)); // to the top
      await tester.pumpAndSettle();
      await tester.fling(find.byType(ListView), const Offset(0, 400), 1000);
      await tester.pumpAndSettle();
      expect(find.textContaining('An exam in your own calendar was moved.'), findsOneWidget);
      await tapOn(tester, find.widgetWithText(OutlinedButton, 'Exam calendar'));
      await tapOn(tester, find.widgetWithText(OutlinedButton, 'Unit test 2'));
      expect(find.textContaining('still has the old time'), findsOneWidget);
      await tapOn(tester, find.text('Add the new time'));
      expect(find.textContaining('still has the old time'), findsNothing);
    });

    testWidgets('keeps nothing when the file could not be loaded, or for another person', (tester) async {
      final settings = MemorySettings()
        ..studyNotes = jsonEncode({
          'user': 99,
          'demo': true,
          'added': {
            '1': ['2020-01-01T00:00:00Z', '2020-01-01T01:00:00Z'],
          },
        });
      final app = await _student(tester, exams: [_exam(1, 'Unit test 2', day)], settings: settings);
      expect(find.textContaining('was moved', skipOffstage: false), findsNothing);
      expect(find.text('Try the exam screen', skipOffstage: false), findsWidgets);
      app.api.on['GET /student/exams/1/calendar.ics'] = (_) => (404, {'detail': 'Not found'});
      await tapOn(tester, find.text('Exam calendar'));
      await tapOn(tester, find.text('Go to $month'));
      await tapOn(tester, find.text('Unit test 2'));
      await tapOn(tester, find.text('Add to my calendar'));
      expect(find.text('Not found'), findsOneWidget);
      expect(jsonDecode(settings.studyNotes!)['user'], 99);
    });
  });

  group('reported questions (US-129)', () {
    testWidgets('a student reports a question of a result', (tester) async {
      Object? report;
      final app = await _student(tester);
      app.api
        ..on['GET /attempts/31/result'] = ((_) => (
          200,
          {
            'exam_title': 'CIA-1',
            'attempt_no': 1,
            'total_marks': 2,
            'awarded_marks': 0,
            'questions': [
              {
                'version_id': 90,
                'type': 'numerical',
                'text': 'How many?',
                'marks': 2,
                'awarded': 0,
                'correct': false,
                'answered': true,
                'your_answer': '3',
                'options': <Object>[],
                'report': report,
              },
            ],
          },
        ))
        ..on['POST /student/question-reports'] = ((_) => (201, {'reason': 'other', 'outcome': null}));
      await app.go(tester, '/student/results/31');
      await tapOn(tester, find.text('Report this question'));
      expect(find.textContaining('This does not change your marks.'), findsOneWidget);
      await tapOn(tester, find.text('What is wrong?'));
      await tapOn(tester, find.text('Something else'));
      await tapOn(tester, find.text('Send report'));
      expect(app.api.to('POST /student/question-reports'), isEmpty); // needs words
      await tester.enterText(find.byType(TextField), 'The unit is missing');
      await tapOn(tester, find.text('Send report'));
      expect(app.api.bodyOf('POST /student/question-reports'), {
        'attempt_id': 31,
        'version_id': 90,
        'reason': 'other',
        'comment': 'The unit is missing',
      });
      expect(find.text('Thank you. Your faculty will look at it.'), findsOneWidget);
      expect(find.text('You reported this question'), findsOneWidget);

      report = {'reason': 'other', 'outcome': 'corrected', 'reply': 'Thank you, it is corrected.'};
      await app.go(tester, '/student');
      await app.go(tester, '/student/results/31');
      expect(find.text('Thank you, it is corrected.'), findsOneWidget);
      expect(find.text('Report this question'), findsNothing);
    });

    testWidgets('faculty see each question once and answer', (tester) async {
      final app = staffApp('teacher');
      Map<String, Object?>? version;
      var waiting = true;
      app.api
        ..on['GET $base/question-reports'] = ((request) => (
          200,
          {
            'waiting': waiting ? 1 : 0,
            'questions': [
              if (waiting && request.url.queryParameters['decided'] == 'false')
                {
                  'question_id': 9,
                  'question': {
                    'question_id': 9,
                    'version_id': 90,
                    'version_no': 1,
                    'type': 'single_mcq',
                    'text': 'What maps pages?',
                    'marks': 2,
                    'status': 'approved',
                    'options': [
                      {'id': 1, 'text': 'Page table', 'is_correct': true},
                    ],
                  },
                  'course_code': 'CS301',
                  'course_name': 'Operating Systems',
                  'reports': 6,
                  'reasons': [
                    {'reason': 'unclear', 'count': 4},
                    {'reason': 'many_answers', 'count': 2},
                  ],
                  'comments': ['Both can be right'],
                  'shared': false,
                  'can_retire': false,
                  'new_version': version,
                  'outcome': null,
                  'reply': null,
                },
            ],
          },
        ))
        ..on['POST $base/question-reports/9'] = ((_) {
          waiting = false;
          return (200, {'answered': 6});
        });
      await app.start(tester);
      await app.go(tester, '/staff/question-reports');
      expect(find.text('6 students'), findsOneWidget);
      expect(find.text('The question is unclear: 4'), findsOneWidget);
      await tapOn(tester, find.text('Answer the reports'));
      expect(find.text('Edit the question in the question bank first.'), findsOneWidget);
      expect(find.text('Only a College Admin can retire a question.'), findsOneWidget);
      await tapOn(tester, find.text('What did you do?'));
      expect(find.text('Corrected'), findsNothing);
      await tapOn(tester, find.text('Nothing wrong'));
      await tapOn(tester, find.text('Cancel'));

      await tapOn(tester, find.text('Open in the question bank'));
      expect(find.textContaining('Only one question is shown'), findsOneWidget);
      expect(app.api.bodyOf('POST $base/questions/search'), {'question_id': 9});

      version = {'version_no': 2, 'status': 'draft'};
      await app.go(tester, '/staff/question-reports');
      await tapOn(tester, find.text('Answer the reports'));
      await tapOn(tester, find.text('What did you do?'));
      await tapOn(tester, find.text('Corrected'));
      await tester.enterText(find.byType(TextField), 'It is corrected.');
      await tapOn(tester, find.text('Send reply'));
      expect(app.api.bodyOf('POST $base/question-reports/9'), {
        'outcome': 'corrected',
        'reply': 'It is corrected.',
      });
      expect(find.text('No reported questions are waiting'), findsOneWidget);
    });
  });
}
