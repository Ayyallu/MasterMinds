// US-74 to US-76: starting, answering and submitting an exam.
import 'dart:convert';

import 'package:flutter/rendering.dart' show RenderParagraph;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/app_update.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/exam/attempt.dart';
import 'package:masterminds_app/features/exam/exam_clock.dart';
import 'package:masterminds_app/features/exam/math_text.dart';
import 'package:masterminds_app/features/exam/question_image.dart';
import 'package:masterminds_app/features/student/user_store.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

/// A server with one exam and its rules for attempts.
class ExamServer {
  ExamServer(this.app) {
    app.api
      ..student()
      ..on['GET /student/exams'] = ((_) => (200, [_row()]))
      ..on['POST /exams/1/attempts/start'] = ((_) {
        started = true;
        return (200, _view());
      })
      ..on['GET /attempts/21'] = ((_) => (200, _view()))
      ..on['POST /attempts/21/submit'] = (_) {
        status = 'submitted';
        return (200, _view());
      };
    for (final id in [101, 102, 103]) {
      app.api.on['PUT /attempts/21/answers/$id'] = (r) {
        if (status != 'in_progress') return (409, {'detail': 'Attempt is no longer open for answers'});
        answers[id] = jsonDecode(r.body) as Map<String, Object?>;
        saves.add((id, answers[id]!));
        return (200, {'question_version_id': id, 'answer_version': 1, 'saved': true});
      };
    }
  }

  final TestApp app;
  bool started = false;
  String status = 'in_progress';
  int seconds = 3600;
  final Map<int, Map<String, Object?>> answers = {};
  final List<(int, Map<String, Object?>)> saves = [];

  /// US-12: images of question 101 and of its first option.
  Map<String, Object?>? image;
  Map<String, Object?>? optionImage;

  Map<String, Object?> _row() => {
    'id': 1,
    'institution_id': 1,
    'title': 'Unit test',
    'course_code': 'CS301',
    'course_name': 'Operating Systems',
    'offering_name': null,
    'exam_type': 'CIA-1',
    'status': 'live',
    'start_at': '2026-12-27T04:30:00Z',
    'end_at': '2026-12-27T10:30:00Z',
    'duration_minutes': 60,
    'attempt_limit': 2,
    'results_published': false,
    'can_start': !started,
    'attempts': [
      if (started) {'id': 21, 'attempt_no': 1, 'status': status, 'awarded_marks': null, 'total_marks': null},
    ],
  };

  Map<String, Object?> _view() => {
    'id': 21,
    'exam_id': 1,
    'status': status,
    'attempt_no': 1,
    'started_at': '2026-12-27T04:31:00Z',
    'deadline_at': '2026-12-27T05:31:00Z',
    'submitted_at': null,
    'seconds_remaining': status == 'in_progress' ? seconds : 0,
    'questions': [
      _question(101, 'single_mcq', 'Pick one', ['Red', 'Blue']),
      _question(102, 'multi_mcq', 'Pick some', ['Cat', 'Dog', 'Cow']),
      _question(103, 'numerical', 'Half of minus one', []),
    ],
  };

  Map<String, Object?> _question(int id, String type, String text, List<String> options) => {
    'question_version_id': id,
    'type': type,
    'text': text,
    'marks': 1,
    'options': [
      for (final (i, o) in options.indexed)
        {'id': id * 10 + i, 'text': o, if (id == 101 && i == 0 && optionImage != null) 'image': optionImage},
    ],
    'answer': answers[id],
    if (id == 101 && image != null) 'image': image,
  };
}

/// The test's clock, plus sleep and changes of the phone's time.
class FakeClock extends ExamClock {
  FakeClock(this.tester) : _start = tester.binding.clock.now();
  final WidgetTester tester;
  final DateTime _start;
  Duration slept = Duration.zero;
  Duration changed = Duration.zero;
  @override
  Duration get running => tester.binding.clock.now().difference(_start);
  @override
  DateTime get now => tester.binding.clock.now().add(slept + changed);
}

late FakeClock clock;

(TestApp, ExamServer) _make(WidgetTester tester, {bool started = false}) {
  clock = FakeClock(tester);
  final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
    ..tokens.value = const Tokens(access: 'a', refresh: 'r')
    ..overrides.add(examClockProvider.overrideWith((ref) => clock));
  final server = ExamServer(app)..started = started;
  // Timers of the exam must not outlive a test.
  addTearDown(() => tester.pumpWidget(const SizedBox()));
  return (app, server);
}

/// The exam's timer never settles, so tests pump for a time instead.
Future<void> _wait(WidgetTester tester, [int ms = 700]) async {
  await tester.pump();
  await tester.pump(Duration(milliseconds: ms));
  await tester.pump(const Duration(milliseconds: 300));
}

Future<void> _tap(WidgetTester tester, Finder what, [int ms = 700]) async {
  await tester.ensureVisible(what);
  await tester.tap(what);
  await _wait(tester, ms);
}

/// Requests except the signal that is sent every 30 seconds (US-112).
int _asked(TestApp app) => app.api.requests.where((r) => !r.url.path.endsWith('/signal')).length;

Future<void> _resume(WidgetTester tester, TestApp app) async {
  await app.start(tester);
  await _tap(tester, find.text('Resume'));
}

Future<void> _next(WidgetTester tester) => _tap(tester, find.byTooltip(tr('exam.nextAria')), 100);

String _note(WidgetTester tester) => tester.widget<Text>(find.byKey(const Key('save-note'))).data!;
String _time(WidgetTester tester) => tester.widget<Text>(find.byKey(const Key('time-left'))).data!;

Future<void> _submit(WidgetTester tester) async {
  await _tap(
    tester,
    find.text(tr('exam.questions'), findRichText: true).hitTestable().evaluate().isEmpty
        ? find.textContaining('${tr('exam.questions')} ')
        : find.textContaining(tr('exam.questions')),
  );
  await _tap(tester, find.text(tr('exam.submitExam')));
  await _tap(tester, find.widgetWithText(FilledButton, tr('exam.submitExam')).last);
}

void _lifecycle(WidgetTester tester, List<AppLifecycleState> states) =>
    states.forEach(tester.binding.handleAppLifecycleStateChanged);

void _hide(WidgetTester tester) => _lifecycle(tester, [AppLifecycleState.inactive, AppLifecycleState.hidden]);
void _show(WidgetTester tester) =>
    _lifecycle(tester, [AppLifecycleState.inactive, AppLifecycleState.resumed]);

void main() {
  group('start (US-74)', () {
    testWidgets('says what will happen, then opens the questions in the server\'s order', (tester) async {
      final (app, _) = _make(tester);
      await app.start(tester);
      expect(find.text(tr('app.recorded')), findsOneWidget);
      await _tap(tester, find.text('Start'));
      expect(app.api.to('POST /exams/1/attempts/start'), isEmpty);
      expect(find.textContaining('You have 60 minutes'), findsOneWidget);
      expect(find.text('Attempt 1 of 2.'), findsOneWidget);
      expect(
        find.descendant(of: find.byType(AlertDialog), matching: find.text(tr('app.recorded'))),
        findsOneWidget,
      );
      await _tap(tester, find.widgetWithText(FilledButton, 'Start').last);
      expect(app.api.to('POST /exams/1/attempts/start'), hasLength(1));
      expect(app.api.to('GET /attempts/21'), isEmpty); // no second request in a busy minute
      expect(find.text('Pick one', findRichText: true), findsOneWidget);
      expect(find.textContaining('Question 1 of 3'), findsOneWidget);
    });

    testWidgets('a refused start shows why and loads the list again', (tester) async {
      final (app, _) = _make(tester);
      app.api.on['POST /exams/1/attempts/start'] = (_) =>
          (409, {'detail': 'Late entry closed 10 minutes after the exam started'});
      await app.start(tester);
      await _tap(tester, find.text('Start'));
      await _tap(tester, find.widgetWithText(FilledButton, 'Start').last);
      expect(find.text('Late entry closed 10 minutes after the exam started'), findsOneWidget);
      expect(app.api.to('GET /student/exams'), hasLength(2));
    });

    testWidgets('nothing starts without a connection', (tester) async {
      final (app, server) = _make(tester);
      await app.start(tester);
      app.api.offline = true;
      await _tap(tester, find.text('Start'));
      await _tap(tester, find.widgetWithText(FilledButton, 'Start').last);
      expect(server.started, isFalse);
      expect(find.text(tr('app.network')), findsOneWidget);
    });

    testWidgets('continues on another device with the saved answers', (tester) async {
      final (app, server) = _make(tester, started: true);
      server.answers[101] = {
        'selected_option_ids': [1011],
      };
      server.seconds = 600;
      await _resume(tester, app);
      expect(find.textContaining('1/3'), findsOneWidget);
      expect(_time(tester), startsWith('09:5'));
    });

    testWidgets('goes on without a connection after the app was closed', (tester) async {
      final (app, server) = _make(tester);
      await app.start(tester);
      await _tap(tester, find.text('Start'));
      await _tap(tester, find.widgetWithText(FilledButton, 'Start').last);
      await _tap(tester, find.text('Blue', findRichText: true));
      expect(server.answers[101], {
        'selected_option_ids': [1011],
      });
      app.api.offline = true;
      await _next(tester);
      await _tap(tester, find.text('Dog', findRichText: true));
      await tester.pumpWidget(const SizedBox()); // closed by the system
      clock.slept += const Duration(minutes: 10);
      await _resume(tester, app);
      expect(find.textContaining('2/3'), findsOneWidget);
      expect(_time(tester), startsWith('49:'));
      app.api.offline = false;
      await _wait(tester, 6000);
      expect(server.answers[102], {
        'selected_option_ids': [1021],
      });
      expect(_note(tester), 'Saved');
    });

    testWidgets('an attempt that ended meanwhile cannot be changed', (tester) async {
      final (app, server) = _make(tester, started: true);
      await app.start(tester);
      server.status = 'submitted';
      await _tap(tester, find.text('Resume'));
      expect(find.text(tr('exam.submittedTitle')), findsOneWidget);
      expect(find.text('Pick one', findRichText: true), findsNothing);
    });

    testWidgets('an unknown attempt shows the server\'s message', (tester) async {
      final (app, _) = _make(tester, started: true);
      app.api.on['GET /attempts/21'] = (_) => (404, {'detail': 'Attempt not found'});
      await _resume(tester, app);
      expect(find.text('Attempt not found'), findsOneWidget);
    });
  });

  group('answers (US-75)', () {
    testWidgets('one option, several options, and clearing', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      await _tap(tester, find.text('Red', findRichText: true));
      await _tap(tester, find.text('Blue', findRichText: true));
      expect(server.answers[101], {
        'selected_option_ids': [1011],
      });
      await _tap(tester, find.text(tr('app.clearAnswer')));
      expect(server.answers[101], {'selected_option_ids': <int>[]});
      expect(find.textContaining('0/3'), findsOneWidget);
      await _next(tester);
      await _tap(tester, find.text('Cow', findRichText: true));
      await _tap(tester, find.text('Cat', findRichText: true));
      expect(server.answers[102], {
        'selected_option_ids': [1020, 1022],
      });
      await _tap(tester, find.text('Cow', findRichText: true));
      expect(server.answers[102], {
        'selected_option_ids': [1020],
      });
    });

    testWidgets('a number is sent only when it is complete', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      await _next(tester);
      await _next(tester);
      expect(
        tester.widget<TextField>(find.byKey(const Key('number'))).keyboardType,
        const TextInputType.numberWithOptions(signed: true, decimal: true),
      );
      await tester.enterText(find.byKey(const Key('number')), '3e');
      await _wait(tester);
      expect(server.saves, isEmpty);
      expect(find.text(tr('app.notNumber')), findsOneWidget);
      expect(app.data.saved[UserStore.answersPart], contains('3e'));
      await tester.enterText(find.byKey(const Key('number')), '−۰,5');
      await _wait(tester);
      expect(server.answers[103], {'numerical_value': '-0.5'});
      await tester.enterText(find.byKey(const Key('number')), '');
      await _wait(tester);
      expect(server.answers[103], {'numerical_value': ''});
    });

    testWidgets('is on the phone at once and waits for the connection', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      app.api.offline = true;
      await tester.tap(find.text('Red', findRichText: true));
      await tester.pump();
      expect(app.data.saved[UserStore.answersPart], contains('1010'));
      await _wait(tester);
      expect(_note(tester), 'Saved on this device, will retry (1 waiting)');
      // 1, 2, 4, 8, 15, 15 seconds.
      final before = app.api.to('PUT /attempts/21/answers/101').length;
      await tester.pump(const Duration(seconds: 1));
      await tester.pump(const Duration(seconds: 2));
      await tester.pump(const Duration(seconds: 4));
      expect(app.api.to('PUT /attempts/21/answers/101').length, before + 3);
      await tester.pump(const Duration(seconds: 7));
      expect(app.api.to('PUT /attempts/21/answers/101').length, before + 3);
      app.api.offline = false;
      await tester.pump(const Duration(seconds: 1));
      await tester.pump();
      expect(server.answers[101], isNotNull);
      expect(_note(tester), 'Saved');
    });

    testWidgets('are sent when the student returns to the app', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      app.api.offline = true;
      await _tap(tester, find.text('Red', findRichText: true), 8000);
      _hide(tester);
      app.api.offline = false;
      _show(tester);
      await tester.pump(const Duration(milliseconds: 50));
      expect(server.answers[101], isNotNull);
    });

    testWidgets('one refused answer does not hold up the others', (tester) async {
      final (app, server) = _make(tester, started: true);
      app.api.on['PUT /attempts/21/answers/101'] = (_) => (400, {'detail': 'Not a valid option'});
      await _resume(tester, app);
      await _tap(tester, find.text('Red', findRichText: true));
      expect(find.text('Not a valid option'), findsOneWidget);
      await _next(tester);
      await _tap(tester, find.text('Dog', findRichText: true));
      expect(server.answers[102], isNotNull);
      expect(app.api.to('PUT /attempts/21/answers/101'), hasLength(1));
      await _submit(tester);
      expect(find.textContaining('Question: 1'), findsOneWidget);
      expect(server.status, 'in_progress');
    });

    testWidgets('stops when the college closed the exam, and counts what was too late', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      server.status = 'submitted';
      await _tap(tester, find.text('Red', findRichText: true));
      expect(find.text(tr('exam.submittedTitle')), findsOneWidget);
      expect(find.text(tr('app.lateOne')), findsOneWidget);
      // Nothing of the exam stays on the phone.
      expect(app.data.saved[UserStore.attemptsPart], isNot(contains('Pick one')));
      expect(app.data.saved[UserStore.answersPart], isNot(contains('1010')));
    });

    testWidgets('survive an ended session, for the same student only', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      app.api
        ..on['PUT /attempts/21/answers/101'] = ((_) => (401, {'detail': 'Token expired'}))
        ..on['POST /auth/refresh'] = (_) => (401, {'detail': 'Invalid refresh token'});
      await _tap(tester, find.text('Red', findRichText: true));
      expect(find.text(tr('login.sessionExpired')), findsOneWidget);
      expect(app.data.saved[UserStore.answersPart], contains('1010'));

      app.api.student(me: {'id': 8, 'full_name': 'Other Student'});
      await tester.enterText(find.byKey(const Key('identifier')), '23CS002');
      await tester.enterText(find.byKey(const Key('password')), 'pw');
      await _tap(tester, find.byKey(const Key('sign-in')));
      expect(find.text('Welcome, Other'), findsOneWidget);
      expect(app.data.saved.values.join(), isNot(contains('1010')));
      expect(app.data.saved.values.join(), isNot(contains('Pick one')));
      expect(server.saves, isEmpty);
    });

    testWidgets('signing out warns about answers that are not saved', (tester) async {
      final (app, _) = _make(tester, started: true);
      await _resume(tester, app);
      app.api.offline = true;
      await _tap(tester, find.text('Red', findRichText: true));
      await tester.binding.handlePopRoute();
      await _wait(tester);
      await _tap(tester, find.text(tr('app.leaveExam')));
      await _tap(tester, find.byTooltip(tr('common.signOut')));
      expect(find.text(tr('app.unsavedOne')), findsOneWidget);
    });

    testWidgets('question list with flags, kept on this phone only', (tester) async {
      final (app, _) = _make(tester, started: true);
      await _resume(tester, app);
      final requests = _asked(app);
      await _tap(tester, find.text(tr('exam.flag')));
      expect(_asked(app), requests);
      await _tap(tester, find.text('Red', findRichText: true));
      await _tap(tester, find.textContaining('Questions 1/3 · 1 flagged'));
      expect(find.text('Answered 1 · Not answered 2 · Flagged 1'), findsOneWidget);
      expect(find.bySemanticsLabel('Question 1, answered, flagged'), findsOneWidget);
      expect(find.bySemanticsLabel('Question 3, not answered'), findsOneWidget);
      await _tap(tester, find.byKey(const Key('question-3')));
      expect(find.textContaining('Question 3 of 3'), findsOneWidget);
    });

    testWidgets('a screen reader hears each option and whether it is chosen', (tester) async {
      final semantics = tester.ensureSemantics();
      final (app, _) = _make(tester, started: true);
      await _resume(tester, app);
      await _tap(tester, find.text('Red', findRichText: true));
      expect(
        tester.getSemantics(find.text('Red', findRichText: true)),
        isSemantics(label: 'Red', isChecked: true, isInMutuallyExclusiveGroup: true, hasTapAction: true),
      );
      expect(
        tester.getSemantics(find.text('Blue', findRichText: true)),
        isSemantics(label: 'Blue', isChecked: false),
      );
      semantics.dispose();
    });

    testWidgets('US-12: images load with the session, have their alt text and zoom', (tester) async {
      final semantics = tester.ensureSemantics();
      final (app, server) = _make(tester, started: true);
      server
        ..image = {'id': 7, 'url': '/question-images/7', 'alt': 'Circuit with two bulbs'}
        ..optionImage = {'id': 8, 'url': '/question-images/8', 'alt': 'Red wire'};
      app.api.on['GET /question-images/7'] = (_) => (200, onePixelPng);
      app.api.on['GET /question-images/8'] = (_) => (200, onePixelPng);
      await _resume(tester, app);
      expect(find.bySemanticsLabel('Circuit with two bulbs'), findsWidgets);
      final download = app.api.to('GET /question-images/7').single;
      expect(download.headers['Authorization'], startsWith('Bearer '));
      // The option is still one button; its image has its alt text.
      expect(
        tester.getSemantics(find.text('Red', findRichText: true)),
        isSemantics(isChecked: false, hasTapAction: true, isInMutuallyExclusiveGroup: true),
      );
      expect(find.bySemanticsLabel(RegExp('Red wire')), findsWidgets);
      expect(find.byTooltip('Zoom the image'), findsOneWidget); // beside the option
      await _tap(tester, find.text('Zoom the image'));
      expect(find.byType(InteractiveViewer), findsOneWidget);
      await _tap(tester, find.byTooltip('Close'));
      expect(find.byType(InteractiveViewer), findsNothing);
      // Kept on the phone for offline use: the link and alt text, not the picture.
      final kept = app.data.saved.values.join();
      expect(kept, contains('/question-images/7'));
      expect(kept, isNot(contains(base64Encode(onePixelPng))));
      expect(QuestionImageRef.fromJson({'id': 1}), isNull);
      semantics.dispose();
    });

    test('numbers that the server accepts', () {
      for (final ok in ['3', '-0.5', '1e3', '.5', '3.', '+7', '0e99', '1e30']) {
        expect(isExamNumber(ok), isTrue, reason: ok);
      }
      for (final bad in ['3e', '', '-', '1.2.3', 'abc', '1e31', '1e99999999999999999999', '1' * 41]) {
        expect(isExamNumber(bad), isFalse, reason: bad);
      }
    });
  });

  group('time and submitting (US-76)', () {
    testWidgets('the phone\'s clock does not matter', (tester) async {
      final (app, _) = _make(tester, started: true);
      clock.changed = const Duration(hours: 1);
      await _resume(tester, app);
      expect(_time(tester), startsWith('59:5'));
      clock.changed = const Duration(hours: 5);
      await _wait(tester);
      expect(_time(tester), startsWith('59:5'));
    });

    testWidgets('is right at once after the phone slept, then checked', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      _hide(tester);
      clock.slept += const Duration(minutes: 5);
      app.api.offline = true;
      _show(tester);
      await tester.pump();
      expect(_time(tester), startsWith('54:'));
      app.api.offline = false;
      server.seconds = 3000;
      await _wait(tester, 5100);
      expect(_time(tester), anyOf('50:00', startsWith('49:5')));
    });

    testWidgets('warns at 5 minutes and at 1 minute', (tester) async {
      final (app, server) = _make(tester, started: true);
      server.seconds = 303;
      await _resume(tester, app);
      expect(find.text(tr('app.fiveMinutesLeft')), findsNothing);
      await _wait(tester, 3000);
      expect(find.text(tr('app.fiveMinutesLeft')), findsOneWidget);
      await tester.pump(const Duration(seconds: 11));
      expect(find.text(tr('app.fiveMinutesLeft')), findsNothing);
      await tester.pump(const Duration(seconds: 235));
      expect(find.text(tr('app.oneMinuteLeft')), findsOneWidget);
    });

    testWidgets('submits once after confirming', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      await _tap(tester, find.text('Red', findRichText: true));
      await _tap(tester, find.textContaining('Questions 1/3'));
      await _tap(tester, find.text(tr('exam.submitExam')));
      expect(find.textContaining('You have answered 1 of 3'), findsOneWidget);
      expect(server.status, 'in_progress');
      await _tap(tester, find.widgetWithText(FilledButton, tr('exam.submitExam')).last);
      expect(find.text(tr('exam.submittedTitle')), findsOneWidget);
      expect(app.api.to('POST /attempts/21/submit'), hasLength(1));
      await _tap(tester, find.text(tr('common.backToDashboard')));
      expect(find.text(tr('app.notReleased')), findsOneWidget);
    });

    testWidgets('does not submit while answers wait', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      app.api.on['PUT /attempts/21/answers/101'] = (_) => (503, {'detail': 'busy'});
      await _tap(tester, find.text('Red', findRichText: true));
      await _submit(tester);
      expect(find.text(tr('exam.notYetSavedOne')), findsOneWidget);
      expect(server.status, 'in_progress');
    });

    testWidgets('a lost reply is no problem', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      final submit = app.api.on['POST /attempts/21/submit']!;
      app.api.on['POST /attempts/21/submit'] = (r) {
        submit(r);
        app.api.on['POST /attempts/21/submit'] = submit;
        return (502, {'detail': 'Bad gateway'});
      };
      await _submit(tester);
      expect(find.text('Bad gateway'), findsOneWidget);
      await _submit(tester);
      expect(server.status, 'submitted');
      expect(find.text(tr('exam.submittedTitle')), findsOneWidget);
    });

    testWidgets('sends and submits by itself when the time is up', (tester) async {
      final (app, server) = _make(tester, started: true);
      server.seconds = 4;
      await _resume(tester, app);
      await _wait(tester, 1500);
      await tester.tap(find.text('Red', findRichText: true));
      await _wait(tester, 2500);
      expect(server.answers[101], isNotNull);
      expect(server.status, 'submitted');
      expect(find.text(tr('exam.submittedTitle')), findsOneWidget);
    });

    testWidgets('time up without a connection: says how many were too late', (tester) async {
      final (app, server) = _make(tester, started: true);
      server.seconds = 5;
      await _resume(tester, app);
      app.api.offline = true;
      await _tap(tester, find.text('Red', findRichText: true));
      await _wait(tester, 5000);
      expect(find.text(tr('app.timeUp')), findsOneWidget);
      await tester.tap(find.text('Blue', findRichText: true));
      expect(app.data.saved[UserStore.answersPart], isNot(contains('1011'))); // locked
      server.status = 'submitted';
      app.api.offline = false;
      await _wait(tester, 24000);
      expect(find.text(tr('app.lateOne')), findsOneWidget);
    });

    testWidgets('the home screen says it when the app was closed meanwhile', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      app.api.offline = true;
      await _tap(tester, find.text('Red', findRichText: true));
      await tester.pumpWidget(const SizedBox());
      server.status = 'submitted';
      app.api.offline = false;
      await app.start(tester);
      expect(find.text(tr('app.lateOne')), findsOneWidget);
      expect(app.data.saved.values.join(), isNot(contains('Pick one')));
    });

    testWidgets('a fast phone clock cannot end the exam while offline', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      await tester.pumpWidget(const SizedBox());
      clock.changed = const Duration(hours: 3);
      app.api.offline = true;
      await _resume(tester, app);
      await _tap(tester, find.text('Red', findRichText: true), 3000);
      expect(app.data.saved[UserStore.answersPart], contains('1010'));
      app.api.offline = false;
      await _wait(tester, 9000);
      expect(server.status, 'in_progress');
      expect(server.answers[101], isNotNull);
      expect(_time(tester), startsWith('59:5'));
    });
  });

  testWidgets('the phone reports every 30 seconds that it is connected (US-112)', (tester) async {
    final (app, _) = _make(tester, started: true);
    app.api.on['POST /attempts/21/signal'] = (_) => (204, null);
    await _resume(tester, app);
    await _wait(tester, 5000);
    expect(app.api.to('POST /attempts/21/signal'), hasLength(1));
    app.api.offline = true;
    await _wait(tester, 31000);
    app.api.offline = false;
    await _wait(tester, 31000);
    expect(app.api.to('POST /attempts/21/signal'), hasLength(3));
  });

  group('leaving the app (US-77)', () {
    Future<void> leave(WidgetTester tester, Duration time) async {
      _hide(tester);
      clock.slept += time;
      _show(tester);
      await _wait(tester);
    }

    List<Map<String, Object?>> events(TestApp app) => [
      for (final request in app.api.to('POST /attempts/21/integrity-events'))
        ...((jsonDecode(request.body) as Map<String, Object?>)['events']! as List<Object?>).cast(),
    ];

    testWidgets('3 seconds or more is one event in the server\'s time', (tester) async {
      final (app, _) = _make(tester, started: true);
      clock.changed = const Duration(days: 2); // a wrong phone clock
      app.api.on['POST /attempts/21/integrity-events'] = (_) => (200, {'accepted': 1});
      await _resume(tester, app);
      await leave(tester, const Duration(milliseconds: 2400));
      expect(events(app), isEmpty);
      await leave(tester, const Duration(seconds: 40));
      final event = events(app).single;
      expect(event['kind'], 'left_tab');
      expect(event['duration_seconds'], 40);
      expect(event['client_event_id'], matches(RegExp(r'^[a-z0-9]{32}$')));
      final start = DateTime.parse(event['started_at']! as String);
      expect(start.difference(DateTime.utc(2026, 12, 27, 4, 31)).inSeconds, inInclusiveRange(0, 10));
      expect(app.data.saved[UserStore.eventsPart], isNot(contains('left_tab')));
    });

    testWidgets('offline events wait and are sent in groups of 50, once', (tester) async {
      final (app, _) = _make(tester, started: true);
      app.api.on['POST /attempts/21/integrity-events'] = (_) => (200, {'accepted': 1});
      await _resume(tester, app);
      app.api.offline = true;
      for (var i = 0; i < 60; i++) {
        await leave(tester, const Duration(seconds: 4));
      }
      expect(app.data.saved[UserStore.eventsPart], contains('left_tab'));
      app.api
        ..offline = false
        ..requests.clear();
      await _wait(tester, 6000);
      expect(app.api.to('POST /attempts/21/integrity-events'), hasLength(2));
      expect({for (final e in events(app)) e['client_event_id']}, hasLength(60));
    });

    for (final status in [404, 409, 422]) {
      testWidgets('$status deletes them', (tester) async {
        final (app, _) = _make(tester, started: true);
        app.api.on['POST /attempts/21/integrity-events'] = (_) => (status, {'detail': 'No'});
        await _resume(tester, app);
        await leave(tester, const Duration(seconds: 9));
        await leave(tester, const Duration(seconds: 1));
        expect(events(app), hasLength(1));
        expect(app.data.saved[UserStore.eventsPart], isNot(contains('left_tab')));
        expect(find.text('Pick one', findRichText: true), findsOneWidget);
      });
    }

    testWidgets('are sent from the home screen when the exam ended meanwhile', (tester) async {
      final (app, server) = _make(tester, started: true);
      await _resume(tester, app);
      app.api.offline = true;
      await leave(tester, const Duration(seconds: 9));
      await tester.pumpWidget(const SizedBox());
      server.status = 'submitted';
      app.api
        ..offline = false
        ..on['POST /attempts/21/integrity-events'] = (_) => (200, {'accepted': 1});
      await app.start(tester);
      expect(events(app), hasLength(1));
    });
  });

  group('result (US-78)', () {
    const released = {
      'attempt_id': 21,
      'exam_id': 1,
      'exam_title': 'Unit test',
      'attempt_no': 1,
      'total_marks': 4,
      'awarded_marks': 1.5,
      'questions': [
        {
          'version_id': 101,
          'type': 'single_mcq',
          'text': 'Pick one',
          'options': [
            {'id': 1010, 'text': 'Red', 'selected': true},
            {'id': 1011, 'text': 'Blue', 'selected': false},
          ],
          'your_answer': null,
          'answered': true,
          'marks': 2,
          'awarded': 0,
          'correct': false,
        },
        {
          'version_id': 103,
          'type': 'numerical',
          'text': 'Half of minus one',
          'options': <Object>[],
          'your_answer': '-0.5',
          'answered': true,
          'marks': 1,
          'awarded': 1,
          'correct': true,
        },
        {
          'version_id': 104,
          'type': 'numerical',
          'text': 'Skipped',
          'options': <Object>[],
          'your_answer': null,
          'answered': false,
          'marks': 1,
          'awarded': 0,
          'correct': false,
        },
      ],
    };

    Future<void> open(WidgetTester tester, TestApp app) async {
      await app.start(tester);
      ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)))
          .read(routerProvider)
          .go('/student/results/21');
      await tester.pumpAndSettle();
    }

    testWidgets('marks, own answers and what was skipped, but never the key', (tester) async {
      final semantics = tester.ensureSemantics();
      final (app, _) = _make(tester);
      app.api.on['GET /attempts/21/result'] = (_) => (200, released);
      app.api.on['GET /student/exams'] = (_) => (
        200,
        [
          {
            ...ExamServer(app)._row(),
            'status': 'published',
            'results_published': true,
            'can_start': false,
            'attempts': [
              {'id': 21, 'attempt_no': 1, 'status': 'submitted', 'awarded_marks': 1.5, 'total_marks': 4},
            ],
          },
        ],
      );
      await app.start(tester);
      await tester.tap(find.text('View result'));
      await tester.pumpAndSettle();
      expect(find.text('1.5 / 4 marks'), findsOneWidget);
      expect(find.text('Your answer'), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Red\nYour answer')), findsOneWidget);
      expect(find.textContaining('-0.5'), findsOneWidget);
      expect(find.text('Not answered'), findsOneWidget);
      expect(find.text('Incorrect'), findsNWidgets(2));
      expect(app.data.saved.values.join(), isNot(contains('Pick one'))); // not kept
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      semantics.dispose();
    });

    testWidgets('US-12: the question and option images with their alt text', (tester) async {
      final semantics = tester.ensureSemantics();
      final (app, _) = _make(tester);
      final questions = [...(released['questions']! as List<Object?>).cast<Map<String, Object?>>()];
      questions[0] = {
        ...questions[0],
        'image': {'id': 7, 'url': '/question-images/7', 'alt': 'Velocity-time graph'},
        'options': [
          {
            'id': 1010,
            'text': 'Red',
            'selected': true,
            'image': {'id': 8, 'url': '/question-images/8', 'alt': 'Flat line'},
          },
          {'id': 1011, 'text': 'Blue', 'selected': false},
        ],
      };
      app.api.on['GET /attempts/21/result'] = (_) => (200, {...released, 'questions': questions});
      app.api.on['GET /question-images/7'] = (_) => (200, onePixelPng);
      app.api.on['GET /question-images/8'] = (_) => (200, onePixelPng);
      await open(tester, app);
      expect(find.bySemanticsLabel('Velocity-time graph'), findsWidgets);
      expect(find.bySemanticsLabel(RegExp('Flat line')), findsOneWidget);
      expect(find.bySemanticsLabel(RegExp('Red\nYour answer')), findsOneWidget);
      expect(find.byTooltip('Zoom the image'), findsOneWidget);
      expect(app.api.to('GET /question-images/8'), hasLength(1));
      semantics.dispose();
    });

    testWidgets('not released: says so and shows no zero', (tester) async {
      final (app, _) = _make(tester);
      app.api.on['GET /attempts/21/result'] = (_) => (403, {'detail': 'Results are not released yet'});
      await open(tester, app);
      expect(find.text('Results are not released yet'), findsOneWidget);
      expect(find.byKey(const Key('total')), findsNothing);
    });

    testWidgets('not scored: the server\'s message; corrected marks after a retry', (tester) async {
      final (app, _) = _make(tester);
      app.api.on['GET /attempts/21/result'] = (_) => (404, {'detail': 'No score available'});
      await open(tester, app);
      expect(find.text('No score available'), findsOneWidget);
      app.api.on['GET /attempts/21/result'] = (_) => (200, {...released, 'awarded_marks': 3});
      await tester.tap(find.text('Try again'));
      await tester.pumpAndSettle();
      expect(find.text('3 / 4 marks'), findsOneWidget);
    });
  });

  group('version too old (US-103)', () {
    TestApp old(WidgetTester tester, {required bool started}) {
      final (app, _) = _make(tester, started: started);
      app.api.on['GET /public/app'] = (_) => (
        200,
        {
          'min_version': '99.0.0',
          'android_url': 'https://store.example/android',
          'ios_url': 'https://store.example/ios',
        },
      );
      return app;
    }

    testWidgets('asks to update and starts nothing', (tester) async {
      final app = old(tester, started: false);
      await app.start(tester);
      expect(find.text(tr('app.tooOld')), findsOneWidget);
      expect(find.text('Start'), findsNothing);
      await tester.tap(find.text(tr('app.update')));
      await tester.pump();
      expect(app.opened, [Uri.parse('https://store.example/android')]);
    });

    testWidgets('never stops an exam that is in progress', (tester) async {
      final app = old(tester, started: true);
      await _resume(tester, app);
      expect(find.text('Pick one', findRichText: true), findsOneWidget);
      expect(find.text(tr('app.tooOld')), findsNothing);
    });

    test('versions are compared by their numbers', () {
      expect(isOlder('1.9.2', '1.10.0'), isTrue);
      expect(isOlder('1.10.0', '1.9.2'), isFalse);
      expect(isOlder('1.0.0', '1.0.0'), isFalse);
      expect(isOlder('1.0.0', 'soon'), isFalse);
    });
  });

  testWidgets('a 100-question exam builds only the question on screen (US-103)', (tester) async {
    final (app, server) = _make(tester, started: true);
    app.api.on['GET /attempts/21'] = (_) => (
      200,
      {
        ...server._view(),
        'questions': [
          for (var i = 0; i < 100; i++)
            server._question(1000 + i, 'single_mcq', 'Text \$x_{\$i}\$', ['A', 'B', 'C', 'D']),
        ],
      },
    );
    await _resume(tester, app);
    final requests = _asked(app);
    for (var i = 0; i < 20; i++) {
      await _next(tester);
      expect(find.byType(MathText), findsNWidgets(5));
    }
    expect(_asked(app), requests); // moving about asks nothing
  });

  group('formulas', () {
    test('are found as on the website', () {
      expect(splitMath(r'Costs $5 and $6'), [(math: false, text: r'Costs $5 and $6', display: false)]);
      expect(splitMath(r'If $x^2$ then \[y\]'), [
        (math: false, text: 'If ', display: false),
        (math: true, text: 'x^2', display: false),
        (math: false, text: ' then ', display: false),
        (math: true, text: 'y', display: true),
      ]);
      expect(splitMath(r'is \frac{47}{30} m')[1], (math: true, text: r'\frac{47}{30}', display: false));
      expect(splitMath(r'C:\temp\new'), [(math: false, text: r'C:\temp\new', display: false)]);
    });

    testWidgets('fit a narrow screen and have words for a screen reader', (tester) async {
      final semantics = tester.ensureSemantics();
      final wide = List.filled(40, r'\frac{x_1}{y_2}').join('+');
      await tester.pumpWidget(
        MaterialApp(
          home: Scaffold(
            body: SizedBox(
              width: 320,
              child: SingleChildScrollView(
                child: MathText(
                  'Solve \$x^2=4\$ and \$\$$wide\$\$ or \$$wide\$ \\href{https://x.example}{a}',
                ),
              ),
            ),
          ),
        ),
      );
      expect(tester.takeException(), isNull);
      expect(find.bySemanticsLabel(RegExp('x.*squared|x.*2')), findsWidgets);
      semantics.dispose();
    });
  });

  for (final language in ['en', 'ur']) {
    testWidgets('largest text on a 360 dp phone ($language)', (tester) async {
      tester.view
        ..physicalSize = const Size(360, 740)
        ..devicePixelRatio = 1;
      tester.platformDispatcher.textScaleFactorTestValue = 2;
      addTearDown(tester.view.reset);
      addTearDown(tester.platformDispatcher.clearAllTestValues);
      final semantics = tester.ensureSemantics();
      final (app, _) = _make(tester, started: true);
      app.api.on['GET /public/colleges/ABC'] = (_) => (
        200,
        {
          ...FakeApi.abc,
          'default_language': language,
          'enabled_languages': ['en', 'ur'],
        },
      );
      await app.start(tester);
      ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)))
          .read(routerProvider)
          .go('/student/attempts/21');
      await _wait(tester);
      app.api.offline = true;
      await _tap(tester, find.text('Red', findRichText: true));
      // The save note is at its longest and must not cover the time.
      final time = tester.renderObject<RenderParagraph>(
        find.descendant(of: find.byKey(const Key('time-left')), matching: find.byType(RichText)),
      );
      expect(time.size.width, greaterThanOrEqualTo(time.getMaxIntrinsicWidth(double.infinity)));
      await expectLater(tester, meetsGuideline(textContrastGuideline));
      await expectLater(tester, meetsGuideline(androidTapTargetGuideline));
      await expectLater(tester, meetsGuideline(labeledTapTargetGuideline));
      await _next(tester);
      await _next(tester);
      expect(find.byKey(const Key('submit')), findsOneWidget);
      semantics.dispose();
    });
  }
}
