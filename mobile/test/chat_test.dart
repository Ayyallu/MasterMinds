// US-80 and US-81: the student chatbot.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:masterminds_app/core/widgets.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

const _ask = 'POST /student/chat/ask';

Map<String, Object?> _course(int id, String code, {bool locked = false, String? until}) => {
  'id': id,
  'code': code,
  'name': 'Course $id',
  'locked': locked,
  'locked_until': until,
};

Map<String, Object?> _info([Map<String, Object?> more = const {}]) => {
  'enabled': true,
  'courses': [_course(5, 'CS301')],
  'college': {'locked': false, 'locked_until': null},
  'daily_limit': 20,
  'questions_left': 20,
  'resets_at': '2026-12-28T18:30:00+00:00',
  'provider': 'Anthropic',
  'contact': {'name': 'ABC College', 'phone': '+91 20 1234 5678', 'email': 'office@abc.example'},
  ...more,
};

Map<String, Object?> _reply(http.Request r, String status, [Map<String, Object?> more = const {}]) {
  final sent = jsonDecode(r.body) as Map<String, Object?>;
  return {
    'id': 1,
    'thread_id': sent['thread_id'] ?? 40,
    'client_id': sent['client_id'],
    'question': sent['question'],
    'status': status,
    'answer': status == 'answered' ? 'A circular wait.' : '',
    'sources': status == 'answered'
        ? [
            {'title': 'OS syllabus', 'label': 'Page 3'},
          ]
        : <Object>[],
    'report': null,
    ...more,
  };
}

TestApp _app({Map<String, Object?>? info, bool available = true, bool agreed = true}) {
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api
    ..student(
      me: {
        'colleges': [
          {'id': 1, 'code': 'ABC', 'name': 'ABC College', 'chat_available': available},
        ],
      },
    )
    ..on['GET /student/chat'] = ((_) => (200, info ?? _info()))
    ..on['GET /student/chat/threads'] = ((_) => (200, <Object>[]))
    ..on[_ask] = (r) => (200, _reply(r, 'answered'));
  if (agreed) app.settings.chatConsent = '7|Anthropic';
  return app;
}

Future<void> _open(WidgetTester tester, TestApp app) async {
  await app.start(tester);
  await tester.tap(find.text('Open the chatbot'));
  await tester.pumpAndSettle();
}

Finder get _box => find.byType(TextField);

Future<void> _send(WidgetTester tester, String text) async {
  await tester.enterText(_box, text);
  await tester.pump();
  await tester.tap(find.byTooltip('Ask'));
  await tester.pumpAndSettle();
}

Map<String, Object?> _body(http.Request r) => jsonDecode(r.body) as Map<String, Object?>;

void _resume(WidgetTester tester) {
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
}

void main() {
  group('no entry', () {
    testWidgets('when the Super Admin has it off: the server is not even asked', (tester) async {
      final app = _app(available: false);
      await app.start(tester);
      expect(find.text('Open the chatbot'), findsNothing);
      expect(app.api.to('GET /student/chat'), isEmpty);
    });

    testWidgets('when the college has it off', (tester) async {
      await _app(info: {'enabled': false, 'courses': <Object>[], 'college': null}).start(tester);
      expect(find.text('Open the chatbot'), findsNothing);
    });

    testWidgets('when it cannot be loaded; the exams still work', (tester) async {
      final app = _app();
      app.api.on['GET /student/chat'] = (_) => (500, {'detail': 'x'});
      await app.start(tester);
      expect(find.text('Open the chatbot'), findsNothing);
      expect(find.text('Live and upcoming exams'), findsOneWidget);
    });
  });

  testWidgets('nothing can be sent before agreeing, and the company is named', (tester) async {
    final app = _app(agreed: false);
    await _open(tester, app);
    expect(find.textContaining('are sent to Anthropic'), findsOneWidget);
    expect(_box, findsNothing);
    await tester.ensureVisible(find.text('I agree'));
    await tester.tap(find.text('I agree'));
    await tester.pumpAndSettle();
    expect(_box, findsOneWidget);
    expect(app.settings.chatConsent, '7|Anthropic');
    expect(app.api.to(_ask), isEmpty);
  });

  testWidgets('another company, or another person, is asked about again', (tester) async {
    final app = _app(info: _info({'provider': 'OpenAI'}));
    await _open(tester, app);
    expect(find.textContaining('are sent to OpenAI'), findsOneWidget);
  });

  testWidgets('an answer shows its page, and a follow-up stays in the chat', (tester) async {
    final app = _app();
    await _open(tester, app);
    expect(find.textContaining('written by AI and can be wrong'), findsOneWidget);
    await _send(tester, '  What is a deadlock?  ');
    expect(find.text('What is a deadlock?'), findsOneWidget);
    expect(find.text('A circular wait.'), findsOneWidget);
    expect(find.text('OS syllabus, Page 3'), findsOneWidget);
    await _send(tester, 'An example?');
    final [first, second] = app.api.to(_ask).map(_body).toList();
    expect(first, {
      'institution_id': 1,
      'course_id': 5,
      'thread_id': null,
      'client_id': matches(RegExp(r'^[0-9a-f]{32}$')),
      'question': 'What is a deadlock?',
    });
    expect(second['thread_id'], 40);
    expect(second['client_id'], isNot(first['client_id']));
  });

  testWidgets('about the college: the source says when it was published', (tester) async {
    final app = _app(info: _info({'courses': <Object>[]}));
    app.api.on[_ask] = (r) => (
      200,
      _reply(r, 'answered', {
        'sources': [
          {'title': 'Fee rules', 'label': 'Part 1', 'published': '2026-12-20T06:00:00+00:00'},
        ],
      }),
    );
    await _open(tester, app);
    await _send(tester, 'When are fees due?');
    expect(_body(app.api.to(_ask).single)['course_id'], isNull);
    expect(find.text('Fee rules, Part 1, published Dec 20, 2026'), findsOneWidget);
  });

  testWidgets('a lost reply is tried again with the same id', (tester) async {
    final app = _app();
    await _open(tester, app);
    app.api.offline = true;
    await _send(tester, 'What is a deadlock?');
    expect(find.text('Try again'), findsOneWidget);
    app.api.offline = false;
    await tester.tap(find.text('Try again'));
    await tester.pumpAndSettle();
    expect(find.text('A circular wait.'), findsOneWidget);
    expect(find.text('What is a deadlock?'), findsOneWidget);
    expect(app.api.to(_ask).map((r) => _body(r)['client_id']).toSet(), hasLength(1));
  });

  testWidgets('a refusal gives the text back', (tester) async {
    final app = _app();
    await _open(tester, app);
    app.api.on[_ask] = (_) => (429, {'detail': 'You have asked 20 questions today'});
    await _send(tester, 'One more?');
    expect(find.text('You have asked 20 questions today'), findsOneWidget);
    expect(tester.widget<TextField>(_box).controller!.text, 'One more?');
    expect(find.text('Try again'), findsNothing);
  });

  testWidgets('no questions left: says when, and Ask is off', (tester) async {
    final app = _app(info: _info({'questions_left': 0}));
    await _open(tester, app);
    expect(find.textContaining('No questions left today'), findsOneWidget);
    await tester.enterText(_box, 'More?');
    await tester.pump();
    await tester.tap(find.byTooltip('Ask'));
    expect(app.api.to(_ask), isEmpty);
  });

  for (final (status, text, hasContact) in [
    ('not_found', 'I could not find this', false),
    ('declined', 'cannot answer this question', false),
    ('distress', 'You do not have to face it alone', true),
    ('personal', 'I cannot see your personal records', false),
  ]) {
    testWidgets('the fixed text for "$status"', (tester) async {
      final app = _app();
      app.api.on[_ask] = (r) => (200, _reply(r, status));
      await _open(tester, app);
      await _send(tester, 'Question');
      expect(find.textContaining(text), findsOneWidget);
      expect(find.text('+91 20 1234 5678'), hasContact ? findsOneWidget : findsNothing);
      if (hasContact) {
        await tester.ensureVisible(find.text('+91 20 1234 5678'));
        await tester.pumpAndSettle();
        await tester.tap(find.text('+91 20 1234 5678'));
        expect('${app.opened.single}', 'tel:+912012345678');
      }
    });
  }

  testWidgets('not found about the college shows its contact details', (tester) async {
    final app = _app(info: _info({'courses': <Object>[]}));
    app.api.on[_ask] = (r) => (200, _reply(r, 'not_found'));
    await _open(tester, app);
    await _send(tester, 'Hostel?');
    expect(find.text('office@abc.example'), findsOneWidget);
  });

  testWidgets('an earlier chat opens, and a waiting question gets its answer later', (tester) async {
    final app = _app();
    var status = 'pending';
    app.api.on['GET /student/chat/threads'] = (_) => (
      200,
      [
        {
          'id': 40,
          'course_id': 5,
          'course_code': 'CS301',
          'title': 'What is a semaphore?',
          'last_activity_at': '2026-12-27T06:00:00+00:00',
        },
      ],
    );
    app.api.on['GET /student/chat/threads/40'] = (_) => (
      200,
      {
        'id': 40,
        'course_id': 5,
        'turns': [
          {
            'id': 1,
            'thread_id': 40,
            'client_id': 'c' * 32,
            'question': 'What is a semaphore?',
            'status': status,
            'answer': 'A counter.',
            'sources': <Object>[],
          },
        ],
      },
    );
    await _open(tester, app);
    await tester.tap(find.byTooltip('Previous chats'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('What is a semaphore?'));
    await tester.pump();
    await tester.pump(const Duration(seconds: 1));
    expect(find.textContaining('Reading the course material'), findsOneWidget);

    status = 'answered';
    _resume(tester);
    await tester.pumpAndSettle();
    expect(find.text('A counter.'), findsOneWidget);
    expect(app.api.to(_ask), isEmpty);
  });

  testWidgets('an exam that starts takes the answers off the screen', (tester) async {
    final app = _app();
    await _open(tester, app);
    await _send(tester, 'What is a deadlock?');
    app.api.on['GET /student/chat'] = (_) => (
      200,
      _info({
        'courses': [_course(5, 'CS301', locked: true, until: '2026-12-27T10:30:00+00:00')],
      }),
    );
    await tester.pump(const Duration(minutes: 1));
    await tester.pumpAndSettle();
    expect(find.text('A circular wait.'), findsNothing);
    expect(find.textContaining('closed until'), findsOneWidget);
    expect(_box, findsNothing);
  });

  testWidgets('no chat text is stored on the phone', (tester) async {
    final app = _app();
    await _open(tester, app);
    await _send(tester, 'What is a deadlock?');
    expect(app.data.saved.values.join(), isNot(contains('deadlock')));
    expect(app.data.saved.values.join(), isNot(contains('circular')));
  });

  group('report', () {
    const report = 'POST /student/chat/turns/1/report';

    Future<TestApp> asked(WidgetTester tester, {Map<String, Object?>? info}) async {
      final app = _app(info: info);
      late http.Request question;
      app.api.on[_ask] = (r) => (200, _reply(question = r, 'answered'));
      app.api.on[report] = (_) => (
        200,
        _reply(question, 'answered', {
          'report': {'correction': null, 'corrected_at': null},
        }),
      );
      await _open(tester, app);
      await _send(tester, 'What is a deadlock?');
      await tester.tap(find.text('Report this answer'));
      await tester.pumpAndSettle();
      return app;
    }

    Finder inDialog(Finder f) => find.descendant(of: find.byType(AlertDialog), matching: f);
    Future<void> reason(WidgetTester tester, String text) async {
      await tester.enterText(inDialog(find.byType(TextField)), text);
      await tester.pump();
      await tester.tap(find.text('Send report'));
      await tester.pumpAndSettle();
    }

    testWidgets('shows what is sent, needs a reason, and then says so', (tester) async {
      final app = await asked(tester);
      for (final text in ['What is a deadlock?', 'A circular wait.', 'OS syllabus, Page 3']) {
        expect(inDialog(find.text(text)), findsOneWidget);
      }
      expect(inDialog(find.textContaining('Your name is not sent')), findsOneWidget);
      expect(inDialog(find.textContaining('faculty')), findsOneWidget);
      await reason(tester, ' x ');
      expect(app.api.to(report), isEmpty);
      await reason(tester, '  The book says four  ');
      expect(find.byType(AlertDialog), findsNothing);
      expect(_body(app.api.to(report).single), {'reason': 'The book says four'});
      expect(find.textContaining('A correction will appear here'), findsOneWidget);
      expect(find.text('Report this answer'), findsNothing);
    });

    testWidgets('an answer about the college goes to the college', (tester) async {
      await asked(tester, info: _info({'courses': <Object>[]}));
      expect(inDialog(find.textContaining("your college's administrators")), findsOneWidget);
    });

    testWidgets('no connection: the reason stays and can be sent again', (tester) async {
      final app = await asked(tester);
      app.api.offline = true;
      await reason(tester, 'The book says four');
      expect(inDialog(find.byType(Notice)), findsOneWidget);
      app.api.offline = false;
      await tester.tap(find.text('Send report'));
      await tester.pumpAndSettle();
      expect(find.byType(AlertDialog), findsNothing);
    });

    testWidgets('an exam that starts closes it', (tester) async {
      final app = await asked(tester);
      app.api.on['GET /student/chat'] = (_) => (
        200,
        _info({
          'courses': [_course(5, 'CS301', locked: true)],
        }),
      );
      app.api.on[report] = (_) => (409, {'detail': 'Closed during your exam'});
      await reason(tester, 'The book says four');
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.text('A circular wait.'), findsNothing);
    });
  });

  group('an earlier chat', () {
    TestApp withThread() {
      final app = _app();
      var deleted = false;
      app.api.on['GET /student/chat/threads'] = (_) => (
        200,
        [
          if (!deleted)
            {
              'id': 40,
              'course_id': 5,
              'course_code': 'CS301',
              'title': 'What is a semaphore?',
              'last_activity_at': '2026-12-27T06:00:00+00:00',
              'corrected': true,
            },
        ],
      );
      app.api.on['GET /student/chat/threads/40'] = (_) => (
        200,
        {
          'id': 40,
          'course_id': 5,
          'turns': [
            {
              'id': 1,
              'thread_id': 40,
              'client_id': 'c' * 32,
              'question': 'What is a semaphore?',
              'status': 'answered',
              'answer': 'A lock.',
              'sources': <Object>[],
              'report': {'correction': 'A counter.', 'corrected_at': '2026-12-27T06:00:00+00:00'},
            },
          ],
        },
      );
      app.api.on['DELETE /student/chat/threads/40'] = (_) {
        deleted = true;
        return (204, null);
      };
      return app;
    }

    Future<void> showThreads(WidgetTester tester) async {
      await tester.tap(find.byTooltip('Previous chats'));
      await tester.pumpAndSettle();
    }

    testWidgets('shows the correction under the answer', (tester) async {
      await _open(tester, withThread());
      await showThreads(tester);
      expect(find.textContaining('Corrected'), findsOneWidget);
      await tester.tap(find.text('What is a semaphore?'));
      await tester.pumpAndSettle();
      expect(find.text('Correction from the faculty'), findsOneWidget);
      expect(find.text('A counter.'), findsOneWidget);
      expect(find.text('Report this answer'), findsNothing);
    });

    testWidgets('is deleted only after a yes, and leaves the screen', (tester) async {
      final app = withThread();
      const delete = 'DELETE /student/chat/threads/40';
      await _open(tester, app);
      await showThreads(tester);
      await tester.tap(find.text('What is a semaphore?'));
      await tester.pumpAndSettle();
      for (final button in ['Cancel', 'Delete chat']) {
        await showThreads(tester);
        await tester.tap(find.byIcon(Icons.delete_outline));
        await tester.pumpAndSettle();
        expect(app.api.to(delete), isEmpty);
        await tester.tap(find.descendant(of: find.byType(AlertDialog), matching: find.text(button)));
        await tester.pumpAndSettle();
      }
      expect(app.api.to(delete), hasLength(1));
      expect(find.text('A lock.'), findsNothing);
      expect(find.text('Questions left today: 20'), findsOneWidget);
      await showThreads(tester);
      expect(find.text('What is a semaphore?'), findsNothing);
    });
  });

  testWidgets('fits a small phone with large text', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    final app = _app();
    app.settings.language = 'ur';
    await app.start(tester);
    final button = find.byIcon(Icons.auto_awesome_outlined);
    await tester.scrollUntilVisible(button, 200, scrollable: find.byType(Scrollable).first);
    await tester.ensureVisible(button);
    await tester.pumpAndSettle();
    await tester.tap(button);
    await tester.pumpAndSettle();
    await tester.enterText(_box, 'Question');
    await tester.pump();
    await tester.tap(find.byIcon(Icons.arrow_upward));
    await tester.pumpAndSettle();
    expect(app.api.to(_ask), hasLength(1));
    final report = find.byIcon(Icons.flag_outlined);
    await tester.scrollUntilVisible(
      report,
      -100,
      scrollable: find.descendant(of: find.byType(ListView), matching: find.byType(Scrollable)).first,
    );
    await tester.ensureVisible(report);
    await tester.pumpAndSettle();
    await tester.tap(report);
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
