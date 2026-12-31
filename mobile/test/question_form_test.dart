// US-87: writing questions and new versions of them.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/features/exam/math_text.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _create = 'POST $base/questions';

Map<String, Object?> question({Map<String, Object?> more = const {}}) => {
  'question_id': 4,
  'version_id': 40,
  'version_no': 2,
  'type': 'multi_mcq',
  'text': 'Pick two',
  'explanation': null,
  'difficulty': 'hard',
  'marks': 2,
  'status': 'draft',
  'bloom_level': 'apply',
  'co_id': 11,
  'co_code': 'CO1',
  'course_id': 1,
  'subject': 'operating systems',
  'grade': 'semester 3',
  'topics': ['scheduling', 'memory'],
  'options': [
    {'id': 1, 'text': 'A', 'is_correct': true},
    {'id': 2, 'text': 'B', 'is_correct': true},
    {'id': 3, 'text': 'C', 'is_correct': false},
  ],
  ...more,
};

void main() {
  late TestApp app;

  Future<void> open(WidgetTester tester, {List<Object> rows = const [], String role = 'teacher'}) async {
    app = staffApp(role);
    app.api.on['POST $base/questions/search'] = (_) => (200, rows);
    app.api.on['GET $base/offerings'] = (_) => (200, [offeringRow(1, 'CS301')]);
    app.api.on['GET $base/courses/1/outcomes'] = (_) => (200, outcomeList({11: 'CO1', 12: 'CO2'}));
    app.api.on[_create] = (_) => (201, question());
    app.api.on['$_create/4/versions'] = (_) => (201, question());
    await app.start(tester);
    await app.go(tester, '/staff/questions');
  }

  Future<void> write(WidgetTester tester) => tapOn(tester, find.text('New question'));
  Future<void> save(WidgetTester tester) => tapOn(tester, find.text('Create question'));
  Finder mark(int n) => find.byTooltip('Mark option $n correct');

  testWidgets('a single choice question: what is wrong is said before anything is sent', (tester) async {
    await open(tester);
    await write(tester);
    await save(tester);
    expect(find.text('Enter the question text'), findsOneWidget);
    await type(tester, 'Question text', ' What is a process? ');
    await save(tester);
    expect(find.text(tr('app.optionsNeeded')), findsOneWidget);
    await type(tester, 'Option 1', 'A program');
    await type(tester, 'Option 2', 'a program ');
    await save(tester);
    expect(find.text('Two options are the same'), findsOneWidget);
    await type(tester, 'Option 2', 'A file');
    await save(tester);
    expect(find.text('Mark exactly one correct answer.'), findsNWidgets(2));

    // Two are correct in a multi select; that is wrong for a single choice.
    await choose(tester, 'Type', 'Multi select');
    await tapOn(tester, mark(1));
    await tapOn(tester, mark(2));
    await choose(tester, 'Type', 'Single choice');
    await save(tester);
    expect(find.text('Mark exactly one correct answer.'), findsNWidgets(2));
    expect(app.api.to(_create), isEmpty);
    await tapOn(tester, mark(1));

    await tapOn(tester, find.text('Add option'));
    await type(tester, 'Option 3', 'A disk');
    await tapOn(tester, find.byTooltip('Remove option').at(1));
    await choose(tester, 'Course', 'CS301');
    await choose(tester, 'Course outcome', 'CO2');
    await choose(tester, "Bloom's level", 'Remember');
    await type(tester, 'Topic (optional)', 'processes, , scheduling');
    await save(tester);
    expect(app.api.bodyOf(_create), {
      'type': 'single_mcq',
      'text': 'What is a process?',
      'explanation': null,
      'difficulty': 'medium',
      'marks': 1,
      'course_id': 1,
      'co_id': 12,
      'bloom_level': 'remember',
      'image': null,
      'topics': ['processes', 'scheduling'],
      'options': [
        {'text': 'A program', 'is_correct': true, 'image': null},
        {'text': 'A disk', 'is_correct': false, 'image': null},
      ],
    });
    // The drafts are shown, where the new one is.
    expect(find.text('Question created as draft.'), findsOneWidget);
    expect(app.api.bodyOf('POST $base/questions/search')['status'], 'draft');
    // The answer is nowhere on the phone.
    expect(app.data.saved.values.join(), isNot(contains('A program')));
  });

  testWidgets('true or false, and a number', (tester) async {
    await open(tester);
    await write(tester);
    await type(tester, 'Question text', 'A thread is a process');
    await choose(tester, 'Type', 'True / False');
    await save(tester);
    expect(find.text('Choose the correct answer'), findsOneWidget);
    await choose(tester, 'Correct answer', 'False');
    await save(tester);
    expect(app.api.bodyOf(_create)['options'], [
      {'text': 'True', 'is_correct': false},
      {'text': 'False', 'is_correct': true},
    ]);

    await write(tester);
    await type(tester, 'Question text', 'How many?');
    await choose(tester, 'Type', 'Numerical');
    for (final wrong in ['', 'ten', '1,5', '1e99']) {
      await type(tester, 'Correct value', wrong);
      await save(tester);
      expect(find.text('Correct value: enter a number, such as 42 or 0.5'), findsOneWidget);
    }
    await type(tester, 'Correct value', '-1.5');
    await type(tester, 'Tolerance (±)', '-1');
    await save(tester);
    expect(find.textContaining('Tolerance: enter a number'), findsOneWidget);
    await type(tester, 'Tolerance (±)', '0.1');
    await save(tester);
    final body = app.api.bodyOf(_create);
    expect(body['options'], isEmpty);
    expect(body['numerical_answer'], '-1.5');
    expect(body['numerical_tolerance'], '0.1');
  });

  testWidgets('US-132: a new question can be kept for practice, unless it is hard', (tester) async {
    await open(tester);
    await write(tester);
    await choose(tester, 'Type', 'True / False');
    await type(tester, 'Question text', 'A semaphore is a counter.');
    await choose(tester, 'Correct answer', 'True');
    await choose(tester, 'Difficulty', 'Hard');
    expect(find.text('For practice only'), findsNothing);
    await choose(tester, 'Difficulty', 'Easy');
    await tapOn(tester, find.text('For practice only'));
    await save(tester);
    expect(app.api.bodyOf(_create)['for_practice'], true);
  });

  testWidgets('a formula is shown as it will look', (tester) async {
    await open(tester);
    await write(tester);
    await type(tester, 'Question text', 'It costs 5');
    expect(find.text('Preview'), findsNothing);
    await type(tester, 'Question text', r'Find $x^2$ now');
    expect(find.text('Preview'), findsOneWidget);
    expect(find.byType(MathText), findsOneWidget);
    await type(tester, 'Option 1', r'\frac{1}{2}');
    expect(find.text('Preview'), findsNWidgets(2));
  });

  testWidgets('a change makes a new version with what was there', (tester) async {
    await open(tester, rows: [question()]);
    await tapOn(tester, find.byTooltip('More actions'));
    await tapOn(tester, find.text('Edit'));
    expect(find.text('Edit question (saves a new version)'), findsOneWidget);
    await type(tester, 'Question text', 'Pick the two');
    app.api.offline = true;
    await tapOn(tester, find.text('Save version'));
    expect(find.text(tr('app.network')), findsOneWidget);
    app.api.offline = false;
    await tapOn(tester, find.text('Save version'));
    expect(app.api.bodyOf('$_create/4/versions'), {
      'type': 'multi_mcq',
      'text': 'Pick the two',
      'explanation': null,
      'difficulty': 'hard',
      'marks': 2,
      'subject': 'operating systems',
      'grade': 'semester 3',
      'course_id': 1,
      'co_id': 11,
      'bloom_level': 'apply',
      'image': null,
      'topics': ['scheduling', 'memory'],
      'options': [
        {'text': 'A', 'is_correct': true, 'image': null},
        {'text': 'B', 'is_correct': true, 'image': null},
        {'text': 'C', 'is_correct': false, 'image': null},
      ],
    });
    expect(find.textContaining('Saved as a new draft version.'), findsOneWidget);
  });

  testWidgets('US-12: an image with alt text for the question and an option; kept, replaced, removed', (
    tester,
  ) async {
    await open(tester);
    app.api.on['POST $base/question-images'] = (_) => (201, {'id': 5, 'url': '/question-images/5'});
    app.api.on['GET /question-images/5'] = (_) => (200, onePixelPng);
    await write(tester);
    await type(tester, 'Question text', 'Which bulb lights?');
    await type(tester, 'Option 1', 'A');
    await type(tester, 'Option 2', 'B');
    await tapOn(tester, mark(1));
    // Too large: refused on the phone, nothing is sent.
    app.files.chosen = (name: 'big.png', bytes: null);
    await tapOn(tester, find.text('Add image: Question image'));
    expect(find.text('Use a PNG, JPEG or WebP image up to 2 MB'), findsOneWidget);
    expect(app.api.to('POST $base/question-images'), isEmpty);
    app.files.chosen = (name: 'circuit.png', bytes: onePixelPng);
    await tapOn(tester, find.text('Add image: Question image'));
    expect(app.api.to('POST $base/question-images'), hasLength(1));
    await save(tester);
    expect(find.text('Describe the image for screen-reader users'), findsWidgets);
    expect(app.api.to(_create), isEmpty);
    await type(tester, 'Question image: alt text', ' Two bulbs in series ');
    await tapOn(tester, find.text('Add image: Image for option 2'));
    await type(tester, 'Image for option 2: alt text', 'Bulb B');
    await save(tester);
    final body = app.api.bodyOf(_create);
    expect(body['image'], {'id': 5, 'alt': 'Two bulbs in series'});
    expect(
      [for (final o in body['options']! as List<Object?>) (o! as Map)['image']],
      [
        null,
        {'id': 5, 'alt': 'Bulb B'},
      ],
    );
  });

  testWidgets('US-12: editing keeps the images unless one is removed', (tester) async {
    final image = {'id': 6, 'url': '/question-images/6', 'alt': 'Graph'};
    await open(
      tester,
      rows: [
        question(
          more: {
            'image': image,
            'options': [
              {'id': 1, 'text': 'A', 'is_correct': true, 'image': image},
              {'id': 2, 'text': 'B', 'is_correct': true},
              {'id': 3, 'text': 'C', 'is_correct': false},
            ],
          },
        ),
      ],
    );
    app.api.on['GET /question-images/6'] = (_) => (200, onePixelPng);
    expect(find.bySemanticsLabel(RegExp('Graph')), findsWidgets); // on the card
    await tapOn(tester, find.byTooltip('More actions'));
    await tapOn(tester, find.text('Edit'));
    await tapOn(tester, find.text('Remove image').first);
    await tapOn(tester, find.text('Save version'));
    final body = app.api.bodyOf('$_create/4/versions');
    expect(body['image'], isNull);
    expect((body['options']! as List<Object?>).first, {
      'text': 'A',
      'is_correct': true,
      'image': {'id': 6, 'alt': 'Graph'},
    });
  });

  testWidgets('going back asks when something was entered', (tester) async {
    await open(tester);
    await write(tester);
    await tester.pageBack();
    await tester.pumpAndSettle();
    expect(find.text('Question bank'), findsOneWidget);
    await write(tester);
    await type(tester, 'Question text', 'Half');
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Cancel'));
    expect(find.text('Half'), findsOneWidget);
    await tester.pageBack();
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Leave'));
    expect(find.text('Question bank'), findsOneWidget);
  });

  testWidgets('a draft is submitted for review', (tester) async {
    await open(tester, rows: [question()]);
    app.api.on['POST $base/versions/40/submit'] = (_) => (200, question());
    await tapOn(tester, find.text('Submit for review'));
    expect(find.text('Submitted for review.'), findsOneWidget);
    expect(app.api.to('POST $base/versions/40/submit'), hasLength(1));
  });

  testWidgets('a retired question has to be restored first', (tester) async {
    await open(
      tester,
      rows: [
        question(more: {'retired': true}),
      ],
    );
    expect(find.text('Submit for review'), findsNothing);
    await tapOn(tester, find.byTooltip('More actions'));
    await tapOn(tester, find.text('Edit'));
    expect(find.text(tr('app.restoreFirst')), findsOneWidget);
    expect(find.text('Save version'), findsNothing);
  });

  testWidgets('fits a small phone with large text', (tester) async {
    tester.view.physicalSize = const Size(360, 640);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await open(tester, rows: [question()]);
    await tapOn(tester, find.byTooltip('More actions'));
    await tapOn(tester, find.text('Edit'));
    await tapOn(tester, find.text('Add option'));
    expect(tester.takeException(), isNull);
  });
}
