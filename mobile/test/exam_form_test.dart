// US-84: write an exam and send it for approval.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/auth/session.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const path = '$base/exams';

Map<String, Object?> exam({String status = 'draft', String? reason, String title = 'CIA one'}) => {
  'id': 9,
  'title': title,
  'status': status,
  'course_offering_id': 1,
  'offering_name': 'CS301 A',
  'department_id': 3,
  'exam_type': 'CIA-1',
  'weightage': 20.0,
  'num_questions': 10,
  'duration_minutes': 60,
  'attempt_limit': 1,
  'late_entry_minutes': 0,
  'randomize': true,
  'negative_marking': false,
  'result_release_rule': 'manual',
  'timezone': 'Asia/Kolkata',
  'rejection_reason': reason,
  'distribution': [
    {'count': 10, 'type': 'single_mcq', 'co_id': 11, 'co_code': 'CO1', 'topic_id': 5},
  ],
};

void main() {
  late TestApp app;

  Future<void> open(
    WidgetTester tester,
    String page, {
    String role = 'teacher',
    Map<String, String>? kept,
  }) async {
    app = staffApp(role);
    app.data.saved.addAll(kept ?? {});
    final api = app.api;
    api.on['GET $base/offerings'] = (_) =>
        (200, [offeringRow(1, 'CS301'), offeringRow(2, 'CS302', name: 'Networks')]);
    api.on['GET $base/courses/1/outcomes'] = (_) => (200, outcomeList({11: 'CO1', 12: 'CO2'}));
    api.on['GET $base/courses/2/outcomes'] = (_) => (200, outcomeList({21: 'CO7'}));
    api.on['GET $path/topics'] = (r) => (
      200,
      r.url.queryParameters['course_offering_id'] == '1'
          ? [
              {'name': 'deadlock', 'questions': 4},
              {'name': 'paging', 'questions': 1},
            ]
          : <Object>[],
    );
    api.on['GET $path/9'] = (_) => (200, exam());
    api.on['GET $path/9/preview'] = (_) => (200, <Object>[]);
    api.on['GET $path/9/coverage'] = (_) =>
        (200, {'total_marks': 0, 'by_co': <Object>[], 'by_bloom': <Object>[]});
    await app.start(tester);
    await app.go(tester, page);
  }

  final create = find.widgetWithText(FilledButton, 'Create draft');

  testWidgets('a new exam: what is missing is said first, then all entries are sent', (tester) async {
    await open(tester, '/staff/exams');
    await tapOn(tester, find.text('Create exam'));
    app.api.on['POST $path'] = (_) => (201, exam());

    await tapOn(tester, create);
    expect(find.text('Enter a title'), findsOneWidget);
    await type(tester, 'Exam title', ' CIA one ');
    await tapOn(tester, create);
    expect(find.text('Select a course offering before saving the exam.'), findsOneWidget);

    // Only the offerings the server gives this person.
    await tapOn(tester, find.widgetWithText(PickField, 'Course offering'));
    expect(find.textContaining('Odd 2026'), findsNWidgets(2));
    await tapOn(tester, find.textContaining('CS301 A'));
    await tapOn(tester, create);
    expect(find.text('Choose an exam type'), findsOneWidget);
    await choose(tester, 'Exam type', 'CIA-1');
    for (final wrong in ['', '120', '10.555', 'x']) {
      await type(tester, 'Weightage (%)', wrong);
      await tapOn(tester, create);
      expect(find.text('Enter a weightage between 0 and 100'), findsOneWidget);
    }
    await type(tester, 'Weightage (%)', '12,5');
    await type(tester, 'Duration (min)', '0');
    await tapOn(tester, create);
    expect(find.text('Duration (min): enter a whole number, 1 or more'), findsOneWidget);
    await type(tester, 'Duration (min)', '45');
    await type(tester, 'Late entry (min)', '2000');
    await tapOn(tester, create);
    expect(find.text('Late entry (min): enter a whole number from 0 to 1440'), findsOneWidget);
    await type(tester, 'Late entry (min)', '15');
    expect(find.text('Students cannot start more than 15 min after the start.'), findsOneWidget);
    await choose(tester, 'Result release', 'Automatic, after close');
    await tapOn(tester, find.text('Negative marking'));

    await choose(tester, 'Type', 'Numerical');
    await choose(tester, 'Difficulty', 'Hard');
    await choose(tester, "Bloom's level", 'Apply');
    await tapOn(tester, find.widgetWithText(PickField, 'Course outcome'));
    expect(find.textContaining('CO7'), findsNothing);
    await tapOn(tester, find.textContaining('CO2'));
    await choose(tester, 'Topic', 'deadlock (4)');
    await tapOn(tester, find.text('Add rule'));
    await type(tester, 'Number of questions', '3', at: 1);
    expect(find.text('Blueprint: 13 questions'), findsOneWidget);
    expect(app.api.to('POST $path'), isEmpty);

    await tapOn(tester, create);
    expect(app.api.bodyOf('POST $path'), {
      'title': 'CIA one',
      'course_offering_id': 1,
      'exam_type': 'CIA-1',
      'weightage': 12.5,
      'duration_minutes': 45,
      'attempt_limit': 1,
      'late_entry_minutes': 15,
      'randomize': true,
      'negative_marking': true,
      'result_release_rule': 'after_close',
      'distribution': [
        {
          'count': 10,
          'type': 'numerical',
          'difficulty': 'hard',
          'topic': 'deadlock',
          'bloom_level': 'apply',
          'co_id': 12,
        },
        {'count': 3},
      ],
    });
    // The new exam is open, and back leads to the list.
    expect(find.text('Submit for approval'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('Create exam'), findsOneWidget);
    // Nothing is left on the phone.
    await app.go(tester, '/staff/exams/new');
    expect(find.text(tr('app.entriesBack')), findsNothing);
  });

  testWidgets('outcomes go when the course changes', (tester) async {
    await open(tester, '/staff/exams/new');
    await choose(tester, 'Course offering', 'CS301');
    await choose(tester, 'Course outcome', 'CO1');
    expect(find.textContaining('CO1'), findsOneWidget);
    await choose(tester, 'Course offering', 'CS302');
    expect(find.textContaining('CO1'), findsNothing);
    await tapOn(tester, find.widgetWithText(PickField, 'Course outcome'));
    expect(find.textContaining('CO7'), findsOneWidget);
  });

  testWidgets('the entries are still there after the phone closed the app', (tester) async {
    await open(tester, '/staff/exams/new');
    await type(tester, 'Exam title', 'Half an exam');
    await choose(tester, 'Course offering', 'CS301');
    await tapOn(tester, find.text('Add rule'));
    final kept = {...app.data.saved};

    await tester.pumpWidget(const SizedBox());
    await open(tester, '/staff/exams/new', kept: kept);
    expect(find.text(tr('app.entriesBack')), findsOneWidget);
    expect(find.text('Half an exam'), findsOneWidget);
    expect(find.textContaining('CS301 A'), findsOneWidget);
    expect(find.text('Rule 2'), findsOneWidget);
    // Not in another college's form, nor in that of an exam.
    await app.go(tester, '/staff/exams/9/edit');
    expect(find.text(tr('app.entriesBack')), findsNothing);
    await app.go(tester, '/staff/exams/new');
    await tapOn(tester, find.text('Start again'));
    expect(find.text('Half an exam'), findsNothing);
    expect(find.text('Rule 2'), findsNothing);
    expect(app.data.saved.values.join(), isNot(contains('Half an exam')));
  });

  testWidgets('nothing stays on the phone after signing out', (tester) async {
    await open(tester, '/staff/exams/new');
    await type(tester, 'Exam title', 'Half an exam');
    expect(app.data.saved.values.join(), contains('Half an exam'));
    await app.container(tester).read(sessionProvider.notifier).signOut();
    await tester.pumpAndSettle();
    expect(app.data.saved.values.join(), isNot(contains('Half an exam')));
  });

  testWidgets('an exam that was sent back is changed and submitted again', (tester) async {
    await open(tester, '/staff/exams');
    app.api.on['GET $path/9'] = (_) => (200, exam(reason: 'Too short'));
    await app.go(tester, '/staff/exams/9');
    expect(find.textContaining('Too short'), findsOneWidget);
    await tapOn(tester, find.text('Edit'));
    expect(find.textContaining('Too short'), findsOneWidget);
    await type(tester, 'Exam title', 'CIA one, longer');
    app.api.offline = true;
    await tapOn(tester, find.text('Save changes'));
    expect(find.text(tr('app.network')), findsOneWidget);
    expect(find.text('CIA one, longer'), findsOneWidget);
    app.api.offline = false;
    app.api.on['PUT $path/9'] = (_) {
      app.api.on['GET $path/9'] = (_) => (200, exam(title: 'CIA one, longer'));
      return (200, exam(title: 'CIA one, longer'));
    };
    await tapOn(tester, find.text('Save changes'));
    final body = app.api.bodyOf('PUT $path/9');
    expect(body['weightage'], 20);
    expect(body['timezone'], 'Asia/Kolkata');
    // Values that the app has no field for are kept.
    expect(body['distribution'], [
      {'count': 10, 'type': 'single_mcq', 'topic_id': 5, 'co_id': 11},
    ]);
    expect(find.text('CIA one, longer'), findsOneWidget);

    app.api.on['POST $path/9/submit'] = (_) {
      app.api.on['GET $path/9'] = (_) => (200, exam(status: 'awaiting_approval'));
      return (200, exam(status: 'awaiting_approval'));
    };
    await tapOn(tester, find.text('Submit for approval'));
    expect(find.text('Submitted for approval.'), findsOneWidget);
    expect(find.text('Awaiting approval'), findsOneWidget);
    expect(find.text('Approve'), findsNothing);
    expect(find.text('Edit'), findsNothing);
  });

  testWidgets('questions chosen on the website stay, unless the course changes', (tester) async {
    await open(tester, '/staff/exams');
    app.api.on['GET $path/9'] = (_) => (
      200,
      {
        ...exam(),
        'distribution': <Object>[],
        'chosen_question_ids': [4, 6],
      },
    );
    app.api.on['PUT $path/9'] = (_) => (200, exam());
    await app.go(tester, '/staff/exams/9/edit');
    await scrollTo(tester, find.text('2 questions chosen by hand'));
    // No rule is needed, and the choice is not sent, so the server keeps it.
    await tapOn(tester, find.widgetWithText(FilledButton, 'Save changes'));
    final sent = app.api.bodyOf('PUT $path/9');
    expect(sent['distribution'], isEmpty);
    expect(sent.containsKey('chosen_question_ids'), isFalse);

    await app.go(tester, '/staff/exams/9/edit');
    await tapOn(tester, find.widgetWithText(PickField, 'Course offering'));
    await tapOn(tester, find.textContaining('CS302'));
    expect(find.text('2 questions chosen by hand'), findsNothing);
    await tapOn(tester, find.widgetWithText(FilledButton, 'Save changes'));
    expect(find.text('Choose questions or add a rule.'), findsOneWidget);
    expect(app.api.to('PUT $path/9'), hasLength(1));
  });

  testWidgets('entries of an exam that somebody else changed are not used', (tester) async {
    await open(tester, '/staff/exams/9/edit');
    await type(tester, 'Exam title', 'Mine');
    final kept = {...app.data.saved};
    await tester.pumpWidget(const SizedBox());
    await open(tester, '/staff', kept: kept);
    app.api.on['GET $path/9'] = (_) => (200, exam(title: 'Theirs'));
    await app.go(tester, '/staff/exams/9/edit');
    expect(find.text('Theirs'), findsOneWidget);
    expect(find.text('Mine'), findsNothing);
  });

  testWidgets('no course to teach, and a refusal of the server', (tester) async {
    await open(tester, '/staff/exams/9/edit');
    app.api.on['PUT $path/9'] = (_) => (409, {'detail': 'Only draft exams can be edited; reopen to change'});
    await tapOn(tester, find.text('Save changes'));
    expect(find.text('Only draft exams can be edited; reopen to change'), findsOneWidget);
    app.api.on['GET $base/offerings'] = (_) => (200, <Object>[]);
    await app.go(tester, '/staff');
    await app.go(tester, '/staff/exams/new');
    expect(find.textContaining('No course offerings are available'), findsOneWidget);
  });
}
