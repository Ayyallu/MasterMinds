// US-11: short-answer and essay questions in the app.
import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/exam/attempt.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

Map<String, Object?> _exam() => {
  'id': 1,
  'institution_id': 1,
  'title': 'Written test',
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
  'can_start': false,
  'attempts': [
    {'id': 21, 'attempt_no': 1, 'status': 'in_progress', 'awarded_marks': null, 'total_marks': null},
  ],
};

Map<String, Object?> _attempt(Map<String, Object?>? saved, {Map<String, Object?>? image}) => {
  'id': 21,
  'exam_id': 1,
  'status': 'in_progress',
  'attempt_no': 1,
  'started_at': '2026-12-27T04:31:00Z',
  'deadline_at': '2026-12-27T05:31:00Z',
  'submitted_at': null,
  'seconds_remaining': 3600,
  'questions': [
    {
      'question_version_id': 105,
      'type': 'short_answer',
      'text': 'Define a process',
      'marks': 5,
      'options': <Object>[],
      'answer': saved,
      'image': ?image,
    },
  ],
};

Future<void> _wait(WidgetTester tester, [int ms = 700]) async {
  await tester.pump();
  await tester.pump(Duration(milliseconds: ms));
  await tester.pump(const Duration(milliseconds: 300));
}

void main() {
  test('a written answer is kept as typed and compared like the others', () {
    const answer = Answer.text('A running program');
    expect(answer.toJson(), {'text': 'A running program'});
    expect(Answer.fromJson({'text': 'A running program'}), answer);
    expect(const Answer.text('  ').isEmpty, isTrue);
    expect(answer.isComplete, isTrue);
    final q = Question.fromJson(
      (_attempt(null)['questions']! as List<Object?>).first! as Map<String, Object?>,
    );
    expect(q.textLimit, 1000);
    expect(textLimits['essay'], 10000);
  });

  testWidgets('a short answer is typed, counted and saved like other answers', (tester) async {
    final saved = <Map<String, Object?>>[];
    final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
      ..tokens.value = const Tokens(access: 'a', refresh: 'r');
    app.api
      ..student()
      ..on['GET /student/exams'] = ((_) => (200, [_exam()]))
      ..on['GET /attempts/21'] = ((_) => (200, _attempt(saved.isEmpty ? null : saved.last)))
      ..on['PUT /attempts/21/answers/105'] = (r) {
        saved.add(jsonDecode(r.body) as Map<String, Object?>);
        return (200, {'question_version_id': 105, 'answer_version': saved.length, 'saved': true});
      };
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    await app.start(tester);
    await tester.tap(find.text('Resume'));
    await _wait(tester);
    expect(find.text(tr('exam.writtenLabel')), findsOneWidget);
    expect(find.text('0 of 1000 characters'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('written')), 'A running program');
    await _wait(tester);
    expect(find.text('17 of 1000 characters'), findsOneWidget);
    expect(saved.last, {'text': 'A running program'});
    // The server counts code points: Hindi letters with marks count as more.
    await tester.enterText(find.byKey(const Key('written')), 'कि' * 600);
    await _wait(tester);
    expect((saved.last['text']! as String).runes.length, 1000);
    expect(find.text('1000 of 1000 characters'), findsOneWidget);
  });

  testWidgets('the result shows the answer, the marks and the comment', (tester) async {
    final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
      ..tokens.value = const Tokens(access: 'a', refresh: 'r');
    app.api.on['GET /attempts/21/result'] = (_) => (
      200,
      {
        'attempt_id': 21,
        'exam_id': 1,
        'exam_title': 'Written test',
        'attempt_no': 1,
        'total_marks': 5,
        'awarded_marks': 4,
        'questions': [
          {
            'version_id': 105,
            'type': 'short_answer',
            'text': 'Define a process',
            'options': <Object>[],
            'your_answer': 'A running program',
            'answered': true,
            'marks': 5,
            'awarded': 4,
            'correct': false,
            'comment': 'Mention the address space',
          },
        ],
      },
    );
    await app.start(tester);
    ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)))
        .read(routerProvider)
        .go('/student/results/21');
    await tester.pumpAndSettle();
    expect(find.text('4 / 5 marks'), findsOneWidget);
    expect(find.text('A running program'), findsOneWidget);
    expect(find.text('Marked'), findsOneWidget);
    expect(find.text('Incorrect'), findsNothing);
    expect(find.text('Comment: Mention the address space'), findsOneWidget);
  });

  testWidgets('staff results show what needs marking and send marking to the website', (tester) async {
    final app = staffApp('teacher');
    app.api.on['GET $base/exams/3/report'] = (_) => (
      200,
      {
        'exam_id': 3,
        'exam_title': 'CIA-2',
        'exam_status': 'closed',
        'results_published': false,
        'participants': 1,
        'completed': 1,
        'held': true,
        'expected': 1,
        'needs_marking': 2,
        'has_descriptive': true,
        'rows': [
          {
            'student_user_id': 1,
            'student_name': 'Asha Test',
            'register_number': '21CS001',
            'attempt_id': 10,
            'attempt_no': 1,
            'status': 'submitted',
            'awarded_marks': 2,
            'total_marks': 17,
            'corrected': false,
            'needs_marking': 2,
          },
        ],
        'absentees': <Object>[],
      },
    );
    await app.start(tester);
    await app.go(tester, '/staff/exams/3/results');
    expect(find.textContaining('2 answers still need marking'), findsOneWidget);
    expect(find.textContaining('2 to mark'), findsOneWidget);
    await tapOn(tester, find.text('Mark answers'));
    expect('${app.opened.single}', 'https://mm.example/admin/results/marking?exam=3');
  });

  testWidgets('an essay question is written without options and with a model answer', (tester) async {
    final app = staffApp('teacher');
    app.api.on['POST $base/questions/search'] = (_) => (200, <Object>[]);
    app.api.on['GET $base/offerings'] = (_) => (200, [offeringRow(1, 'CS301')]);
    app.api.on['POST $base/questions'] = (_) =>
        (201, {'question_id': 5, 'version_id': 50, 'status': 'draft'});
    await app.start(tester);
    await app.go(tester, '/staff/questions');
    await tapOn(tester, find.text('New question'));
    await choose(tester, 'Type', 'Essay');
    expect(find.textContaining('Option 1'), findsNothing);
    await type(tester, 'Question text', 'Discuss scheduling');
    await type(tester, 'Model answer (optional)', 'Round robin, priorities');
    await tapOn(tester, find.text('Create question'));
    final body = jsonDecode(app.api.to('POST $base/questions').single.body) as Map<String, Object?>;
    expect(body['type'], 'essay');
    expect(body['options'], isEmpty);
    expect(body['model_answer'], 'Round robin, priorities');
  });
  testWidgets('US-12: a written question shows its image above the answer field', (tester) async {
    final semantics = tester.ensureSemantics();
    const image = {'id': 7, 'url': '/question-images/7', 'alt': 'Process state diagram'};
    final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
      ..tokens.value = const Tokens(access: 'a', refresh: 'r');
    app.api
      ..student()
      ..on['GET /student/exams'] = ((_) => (200, [_exam()]))
      ..on['GET /attempts/21'] = ((_) => (200, _attempt(null, image: image)))
      ..on['GET /question-images/7'] = ((_) => (200, onePixelPng));
    addTearDown(() => tester.pumpWidget(const SizedBox()));
    await app.start(tester);
    await tester.tap(find.text('Resume'));
    await _wait(tester);
    expect(find.bySemanticsLabel('Process state diagram'), findsWidgets);
    expect(app.api.to('GET /question-images/7'), hasLength(1));
    expect(find.byKey(const Key('written')), findsOneWidget);
    expect(find.text('0 of 1000 characters'), findsOneWidget);
    semantics.dispose();
  });

  testWidgets('US-12: the result of a written question shows its image', (tester) async {
    final semantics = tester.ensureSemantics();
    final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
      ..tokens.value = const Tokens(access: 'a', refresh: 'r');
    app.api
      ..on['GET /question-images/7'] = ((_) => (200, onePixelPng))
      ..on['GET /attempts/21/result'] = (_) => (
        200,
        {
          'attempt_id': 21,
          'exam_id': 1,
          'exam_title': 'Written test',
          'attempt_no': 1,
          'total_marks': 5,
          'awarded_marks': 4,
          'questions': [
            {
              'version_id': 105,
              'type': 'essay',
              'text': 'Explain the diagram',
              'options': <Object>[],
              'image': {'id': 7, 'url': '/question-images/7', 'alt': 'Process state diagram'},
              'your_answer': 'Ready, running, waiting',
              'answered': true,
              'marks': 5,
              'awarded': 4,
              'correct': false,
              'comment': null,
            },
          ],
        },
      );
    await app.start(tester);
    ProviderScope.containerOf(tester.element(find.byType(MasterMindsApp)))
        .read(routerProvider)
        .go('/student/results/21');
    await tester.pumpAndSettle();
    expect(find.bySemanticsLabel('Process state diagram'), findsWidgets);
    expect(find.text('Ready, running, waiting'), findsOneWidget);
    expect(find.text('Marked'), findsOneWidget);
    semantics.dispose();
  });
}
