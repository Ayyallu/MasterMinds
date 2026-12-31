// US-123 to US-125: progress, practising by yourself, and mistakes; US-124
// for faculty.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _session = '/student/practice/sessions';
const _locked = {
  'detail': 'Practice is closed while you have an exam',
  'locked': true,
  'locked_until': '2030-01-01T10:00:00Z',
};

Map<String, Object?> _line(int id, String title, num percent) => {
  'exam_id': id,
  'attempt_id': 100 + id,
  'title': title,
  'exam_type': 'CIA-1',
  'date': '2026-0$id-10T04:30:00Z',
  'time_zone': 'Asia/Kolkata',
  'marks': percent / 2,
  'out_of': 50,
  'percent': percent,
};

final _progress = {
  'min_questions': 3,
  'weak_below': 50,
  'strong_from': 75,
  'courses': [
    {
      'course_id': 5,
      'course_code': 'CS301',
      'course_name': 'Operating Systems',
      'exams': [_line(1, 'Unit 1', 40), _line(2, 'Unit 2', 64)],
      'practice_tests': [_line(4, 'Try it', 90)],
      'practice': {'answered': 10, 'right': 7},
      'topics': [
        {
          'name': 'paging',
          'marks': 5,
          'out_of': 25,
          'percent': 20,
          'questions': 3,
          'level': 'weak',
          'practice': 6,
        },
        {
          'name': 'threads',
          'marks': 0,
          'out_of': 1,
          'percent': 0,
          'questions': 1,
          'level': null,
          'practice': 0,
        },
      ],
      'outcomes': <Object>[],
    },
  ],
};

/// The server of one practice with two questions.
class _Server {
  _Server(this.app) {
    app.api.on['GET /student/progress'] = (_) => (200, _progress);
    app.api.on['GET /student/practice'] = (_) => (200, _overview);
    app.api.on['GET /student/practice/mistakes'] = (_) => (
      200,
      {
        'questions': [
          {
            'question_id': 1,
            'text': 'What maps pages?',
            'added_at': '2026-12-01T00:00:00Z',
            'right_once': true,
          },
        ],
      },
    );
    app.api.on['POST $_session'] = (_) => (200, _view);
    app.api.on['GET $_session/31'] = (_) => locked ? (409, _locked) : (200, _view);
    app.api.on['POST $_session/31/answers'] = (_) {
      answers.add(app.api.bodyOf('POST $_session/31/answers'));
      return (200, {'checked': _checked(answers.length - 1), ..._state});
    };
  }

  final TestApp app;
  final answers = <Map<String, Object?>>[];
  bool locked = false;

  Map<String, Object?> get _overview => {
    'left_today': 200,
    'courses': [
      {
        'id': 5,
        'code': 'CS301',
        'name': 'Operating Systems',
        'available': 6,
        'topics': [
          {'name': 'paging', 'count': 6},
        ],
        'outcomes': <Object>[],
        'mistakes': 12,
        'locked': locked,
        'locked_until': locked ? _locked['locked_until'] : null,
      },
    ],
    'sessions': [if (answers.isNotEmpty) _view],
  };

  bool _right(int i) =>
      i == 0 ? '${answers[0]['selected_option_ids']}' == '[1]' : answers[1]['numerical_value'] == '12';

  Map<String, Object?> _checked(int i) => {
    'item_id': 51 + i,
    'number': i + 1,
    'version_id': 70 + i,
    'type': i == 0 ? 'single_mcq' : 'numerical',
    'text': i == 0 ? 'What maps pages?' : 'Bits for 4 KB?',
    'options': [
      if (i == 0) ...[
        {'id': 1, 'text': 'Page table', 'selected': _right(0), 'is_correct': true},
        {'id': 2, 'text': 'Inode', 'selected': !_right(0), 'is_correct': false},
      ],
    ],
    'your_answer': i == 0 ? null : answers[1]['numerical_value'],
    'answered': true,
    'marks': 1,
    'awarded': _right(i) ? 1 : 0,
    'correct': _right(i),
    'correct_answer': i == 0 ? null : '12',
    'tolerance': i == 0 ? null : '0',
    'explanation': i == 0 ? 'The page table does.' : null,
  };

  Map<String, Object?> get _state => {
    'total': 2,
    'answered': answers.length,
    'right': [for (var i = 0; i < answers.length; i++) _right(i)].where((r) => r).length,
    'finished': answers.length == 2,
    'question': switch (answers.length) {
      0 => {
        'item_id': 51,
        'number': 1,
        'type': 'single_mcq',
        'text': 'What maps pages?',
        'options': [
          {'id': 1, 'text': 'Page table'},
          {'id': 2, 'text': 'Inode'},
        ],
      },
      1 => {'item_id': 52, 'number': 2, 'type': 'numerical', 'text': 'Bits for 4 KB?', 'options': <Object>[]},
      _ => null,
    },
  };

  Map<String, Object?> get _view => {
    'id': 31,
    'course_id': 5,
    'course_code': 'CS301',
    'course_name': 'Operating Systems',
    'mistakes': false,
    'topic': 'paging',
    'co_code': null,
    'created_at': '2026-12-31T05:00:00Z',
    ..._state,
    'questions': [
      if (answers.length == 2) ...[_checked(0), _checked(1)],
    ],
  };
}

Future<_Server> _open(WidgetTester tester) async {
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api.student();
  final server = _Server(app);
  await app.start(tester);
  return server;
}

void main() {
  testWidgets('shows results over time, and a weak topic leads to practice', (tester) async {
    await _open(tester);
    await scrollTo(tester, find.text('My progress'));
    await tapOn(tester, find.text('My progress'));
    expect(find.byKey(const Key('progress-chart')), findsOneWidget);
    expect(find.text('1. Unit 1'), findsOneWidget);
    expect(find.textContaining('32 of 50 marks'), findsOneWidget);
    await tester.scrollUntilVisible(find.text('Weak'), 200, scrollable: find.byType(Scrollable).last);
    expect(find.text('Not enough questions yet', skipOffstage: false), findsOneWidget);
    await tapOn(tester, find.text('Practise this'));
    expect(find.text('Paging (6)'), findsOneWidget);
    expect(find.textContaining('Only 6 questions fit'), findsOneWidget);
  });

  testWidgets('a practice from start to finish', (tester) async {
    final server = await _open(tester);
    final api = server.app.api;
    await server.app.go(tester, '/student/practice?course=5&topic=paging');
    // A lost connection: Start again sends the same request.
    final working = api.on['POST $_session']!;
    api.on['POST $_session'] = (_) => (503, {'detail': 'Try again'});
    await tapOn(tester, find.text('Start'));
    final first = api.bodyOf('POST $_session');
    api.on['POST $_session'] = working;
    await tapOn(tester, find.text('Start'));
    expect(api.bodyOf('POST $_session'), first);
    expect((first['topic'], first['count'], first['mistakes']), ('paging', 10, false));

    expect(tester.widget<FilledButton>(find.widgetWithText(FilledButton, 'Check')).onPressed, isNull);
    await tapOn(tester, find.text('Inode'));
    await tapOn(tester, find.text('Check'));
    expect(find.text('That is not right'), findsOneWidget);
    expect(find.text('The page table does.'), findsOneWidget);
    expect(find.text('Correct answer'), findsOneWidget);
    await tapOn(tester, find.text('Next question'));
    await tester.enterText(find.byKey(const Key('number')), '12');
    await tester.pump();
    await tapOn(tester, find.text('Check'));
    expect(find.text('That is right'), findsOneWidget);
    await tapOn(tester, find.text('Finish'));
    expect(find.text('1 of 2 right'), findsOneWidget);
    expect(find.text('Questions you got wrong'), findsOneWidget);
    expect(server.answers.last, {'item_id': 52, 'numerical_value': '12'});
  });

  testWidgets('an exam takes the answer off the screen', (tester) async {
    final server = await _open(tester);
    await server.app.go(tester, '/student/practice/31');
    await tapOn(tester, find.text('Page table'));
    await tapOn(tester, find.text('Check'));
    expect(find.text('The page table does.'), findsOneWidget);
    server.locked = true;
    await tester.pump(const Duration(minutes: 1));
    await tester.pumpAndSettle();
    expect(find.text('The page table does.'), findsNothing);
    expect(find.textContaining('is closed while you have an exam, until'), findsOneWidget);
    server.locked = false;
    await tester.pump(const Duration(minutes: 1));
    await tester.pumpAndSettle();
    expect(find.text('Bits for 4 KB?'), findsOneWidget);
  });

  testWidgets('my mistakes are listed and practised', (tester) async {
    final server = await _open(tester);
    await scrollTo(tester, find.text('Practise'));
    await tapOn(tester, find.text('Practise'));
    expect(find.textContaining('12 questions to try again'), findsOneWidget);
    await tapOn(tester, find.text('Show the questions'));
    expect(find.text('Right once'), findsOneWidget);
    await tapOn(tester, find.text('Close'));
    await tapOn(tester, find.text('Practise my mistakes'));
    expect(server.app.api.bodyOf('POST $_session')['mistakes'], isTrue);
    expect(find.text('What maps pages?'), findsOneWidget);
  });

  testWidgets('practice is closed during an exam', (tester) async {
    final server = await _open(tester);
    server.locked = true;
    await server.app.go(tester, '/student/practice');
    expect(find.textContaining('is closed while you have an exam, until'), findsOneWidget);
    expect(find.text('Start'), findsNothing);
    expect(find.text('Practise my mistakes'), findsNothing);
  });
}
