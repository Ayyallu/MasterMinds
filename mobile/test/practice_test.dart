// US-106: practice tests for students, and the Practice type and flag for staff.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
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
  'duration_minutes': 20,
  'attempt_limit': 1,
  'results_published': false,
  'can_start': true,
  'attempts': <Object>[],
  ...more,
};

Map<String, Object?> _practice(List<Object> attempts) => _exam(9, 'Unit 1 practice', {
  'exam_type': 'Practice',
  'practice': true,
  'end_at': '2027-01-30T10:30:00Z',
  'attempts': attempts,
});

Map<String, Object?> _attempt(int id, int no, num marks) => {
  'id': id,
  'attempt_no': no,
  'status': 'submitted',
  'started_at': '2026-12-27T04:31:00Z',
  'submitted_at': '2026-12-27T04:50:00Z',
  'awarded_marks': marks,
  'total_marks': 4,
};

const _result = {
  'attempt_id': 92,
  'exam_id': 9,
  'exam_title': 'Unit 1 practice',
  'practice': true,
  'attempt_no': 2,
  'total_marks': 4,
  'awarded_marks': 2,
  'questions': [
    {
      'version_id': 1,
      'type': 'single_mcq',
      'text': 'Which scheduler is preemptive?',
      'options': [
        {'id': 11, 'text': 'Round robin', 'selected': false, 'is_correct': true},
        {'id': 12, 'text': 'FCFS', 'selected': true, 'is_correct': false},
      ],
      'your_answer': null,
      'answered': true,
      'marks': 2,
      'awarded': 0,
      'correct': false,
      'correct_answer': null,
      'tolerance': null,
      'explanation': 'Round robin interrupts on each time slice.',
    },
    {
      'version_id': 2,
      'type': 'numerical',
      'text': 'Pi to two places',
      'options': <Object>[],
      'your_answer': '3.14',
      'answered': true,
      'marks': 2,
      'awarded': 2,
      'correct': true,
      'correct_answer': '3.14',
      'tolerance': '0.01',
      'explanation': null,
    },
  ],
};

TestApp _student(List<Object?> exams) {
  final app = TestApp(settings: MemorySettings(lastCollege: abcCollege))
    ..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api.on['GET /student/exams'] = (_) => (200, exams);
  return app;
}

void _tall(WidgetTester tester) {
  tester.view.physicalSize = const Size(400, 6000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

Finder _in(String title, Finder what) => find.descendant(
  of: find.ancestor(of: find.text(title), matching: find.byType(Card)),
  matching: what,
);

void main() {
  testWidgets('practice tests have their own section and can be taken again', (tester) async {
    _tall(tester);
    final app = _student([
      _exam(1, 'CIA one'),
      _practice([_attempt(91, 1, 3), _attempt(92, 2, 2)]),
    ]);
    await app.start(tester);
    final practice = tester.getTopLeft(find.text('Practice')).dy;
    expect(tester.getTopLeft(find.text('Unit 1 practice')).dy, greaterThan(practice));
    expect(tester.getTopLeft(find.text('CIA one')).dy, lessThan(practice));
    expect(_in('Unit 1 practice', find.text('CS301 Operating Systems · 2 tries')), findsOneWidget);
    expect(_in('Unit 1 practice', find.text('2 out of 4')), findsOneWidget);
    expect(_in('Unit 1 practice', find.text('Practice again')), findsOneWidget);
    expect(_in('CIA one', find.text('Start')), findsOneWidget);
    // Practice tries are not "released results".
    expect(find.text('No results have been released yet.'), findsOneWidget);

    // No attempt limit is shown when starting again.
    await tapOn(tester, _in('Unit 1 practice', find.text('Practice again')));
    expect(find.textContaining('Attempt 3 of'), findsNothing);
    await tapOn(tester, find.text('Cancel'));

    app.api.on['GET /attempts/92/result'] = (_) => (200, _result);
    await tapOn(tester, _in('Unit 1 practice', find.text('View result')));
    expect(find.text('2 / 4 marks'), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('Round robin\nCorrect answer')), findsOneWidget);
    expect(find.bySemanticsLabel(RegExp('FCFS\nYour answer')), findsOneWidget);
    expect(find.text('Round robin interrupts on each time slice.'), findsOneWidget);
    expect(find.text('Correct answer: \u20683.14 \u00b1 0.01\u2069'), findsOneWidget);
    expect(find.textContaining('This is a practice test'), findsOneWidget);
    expect(find.textContaining('Correct answers and explanations are not shown'), findsNothing);
  });

  testWidgets('a first practice says Start practice', (tester) async {
    _tall(tester);
    await _student([_practice([])]).start(tester);
    expect(_in('Unit 1 practice', find.text('Start practice')), findsOneWidget);
    expect(find.text('View result'), findsNothing);
  });

  testWidgets('staff: a practice exam has weightage 0 and no attempt limit', (tester) async {
    final app = staffApp('teacher');
    app.api.on['GET $base/offerings'] = (_) => (200, [offeringRow(1, 'CS301')]);
    app.api.on['GET $base/courses/1/outcomes'] = (_) => (200, outcomeList({11: 'CO1'}));
    await app.start(tester);
    await app.go(tester, '/staff/exams/new');
    await type(tester, 'Exam title', 'Unit 1 practice');
    await tapOn(tester, find.widgetWithText(PickField, 'Course offering'));
    await tapOn(tester, find.textContaining('CS301 A'));
    await choose(tester, 'Exam type', 'Practice');
    expect(find.text('Weightage (%)'), findsNothing);
    expect(find.text('Attempt limit'), findsNothing);
    expect(find.text('Practice tests never count, so the weightage is 0.'), findsOneWidget);
    app.api.on['POST $base/exams'] = (_) => (201, {'id': 9, 'title': 'Unit 1 practice', 'status': 'draft'});
    await tapOn(tester, find.widgetWithText(FilledButton, 'Create draft'));
    final body = app.api.bodyOf('POST $base/exams');
    expect(body['exam_type'], 'Practice');
    expect(body['weightage'], 0);
  });

  testWidgets('staff: allow a question in practice tests', (tester) async {
    final app = staffApp('teacher');
    final row = {
      'question_id': 1,
      'version_id': 10,
      'version_no': 1,
      'type': 'single_mcq',
      'text': 'Who picks?',
      'explanation': null,
      'difficulty': 'easy',
      'marks': 1,
      'status': 'approved',
      'can_review': false,
      'retired': false,
      'allowed_in_practice': false,
      'options': [
        {'id': 1, 'text': 'Dispatcher', 'is_correct': true},
      ],
    };
    app.api.on['POST $base/questions/search'] = (_) => (200, [row]);
    app.api.on['GET $base/offerings'] = (_) => (200, <Object>[]);
    app.api.on['PUT $base/questions/1/practice'] = (_) =>
        (200, {'question_id': 1, 'allowed_in_practice': true, 'changed': true});
    await app.start(tester);
    await app.go(tester, '/staff/questions');
    expect(find.text('Allowed in practice'), findsNothing);
    app.api.on['POST $base/questions/search'] = (_) => (
      200,
      [
        {...row, 'allowed_in_practice': true},
      ],
    );
    await tapOn(tester, find.byTooltip('More actions').first);
    await tapOn(
      tester,
      find.widgetWithText(PopupMenuItem<Future<void> Function()>, 'Allow in practice tests'),
    );
    expect(app.api.bodyOf('PUT $base/questions/1/practice'), {'allowed': true});
    expect(find.text('Question allowed in practice tests'), findsOneWidget);
    expect(find.text('Allowed in practice'), findsOneWidget);
  });

  testWidgets('staff: a practice exam offers only the objective types', (tester) async {
    final app = staffApp('teacher');
    app.api.on['GET $base/offerings'] = (_) => (200, [offeringRow(1, 'CS301')]);
    app.api.on['GET $base/courses/1/outcomes'] = (_) => (200, outcomeList({11: 'CO1'}));
    await app.start(tester);
    await app.go(tester, '/staff/exams/new');
    await type(tester, 'Exam title', 'Unit 1 practice');
    await tapOn(tester, find.widgetWithText(PickField, 'Course offering'));
    await tapOn(tester, find.textContaining('CS301 A'));
    await choose(tester, 'Exam type', 'Quiz');
    await choose(tester, 'Type', 'Essay');
    expect(find.widgetWithText(PickField, 'Essay'), findsOneWidget);
    // Switching to Practice clears the essay rule and hides the written types.
    await choose(tester, 'Exam type', 'Practice');
    expect(find.widgetWithText(PickField, 'Essay'), findsNothing);
    await tapOn(tester, find.widgetWithText(PickField, 'Type'));
    final dialog = find.byType(Dialog);
    expect(find.descendant(of: dialog, matching: find.text('Essay')), findsNothing);
    expect(find.descendant(of: dialog, matching: find.text('Short answer')), findsNothing);
    await tapOn(tester, find.descendant(of: dialog, matching: find.text('Numerical')));
    app.api.on['POST $base/exams'] = (_) => (201, {'id': 9, 'title': 'Unit 1 practice', 'status': 'draft'});
    await tapOn(tester, find.widgetWithText(FilledButton, 'Create draft'));
    final rules = app.api.bodyOf('POST $base/exams')['distribution']! as List<Object?>;
    expect((rules.single! as Map<String, Object?>)['type'], 'numerical');
  });

  testWidgets('staff: an essay question cannot be allowed in practice tests', (tester) async {
    final app = staffApp('teacher');
    final row = {
      'question_id': 1,
      'version_id': 10,
      'version_no': 1,
      'type': 'essay',
      'text': 'Discuss scheduling',
      'explanation': null,
      'difficulty': 'easy',
      'marks': 10,
      'status': 'approved',
      'can_review': false,
      'retired': false,
      'allowed_in_practice': false,
      'options': <Object>[],
    };
    app.api.on['POST $base/questions/search'] = (_) => (200, [row]);
    app.api.on['GET $base/offerings'] = (_) => (200, <Object>[]);
    await app.start(tester);
    await app.go(tester, '/staff/questions');
    await tapOn(tester, find.byTooltip('More actions').first);
    expect(find.text('Allow in practice tests'), findsNothing);
    expect(find.text('Edit'), findsOneWidget);
  });
}
