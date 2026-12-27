// US-86: finding and reviewing questions.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _search = 'POST $base/questions/search';

Map<String, Object?> _question(int id, String text, {Map<String, Object?> more = const {}}) => {
  'question_id': id,
  'version_id': id * 10,
  'version_no': 1,
  'type': 'single_mcq',
  'text': text,
  'explanation': 'Because it picks.',
  'difficulty': 'easy',
  'marks': 1,
  'status': 'in_review',
  'bloom_level': 'apply',
  'co_id': 7,
  'co_code': 'CO1',
  'course_id': 3,
  'subject': 'operating systems',
  'topics': ['scheduling'],
  'ai_generated': false,
  'can_review': true,
  'retired': false,
  'options': [
    {'id': 1, 'text': 'Dispatcher', 'is_correct': true},
    {'id': 2, 'text': 'Pager', 'is_correct': false},
  ],
  ...more,
};

Future<TestApp> _open(
  WidgetTester tester,
  List<Map<String, Object?>> rows, {
  String role = 'institution_admin',
}) async {
  final app = staffApp(role);
  app.api.on[_search] = (_) => (200, rows);
  app.api.on['GET $base/offerings'] = (_) => (
    200,
    [
      for (final id in [1, 2])
        {'id': id, 'course_id': 3, 'course_code': 'CS301', 'course_name': 'Operating Systems'},
    ],
  );
  app.api.on['GET $base/courses/3/outcomes'] = (_) => (
    200,
    {
      'outcomes': [
        {'id': 7, 'code': 'CO1', 'description': 'Schedule processes'},
        {'id': 8, 'code': 'CO2', 'description': 'Manage memory'},
      ],
    },
  );
  await app.start(tester);
  await app.go(tester, '/staff/questions');
  return app;
}

Finder _inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));

Future<void> _more(WidgetTester tester, String item) async {
  await tapOn(tester, find.byTooltip('More actions').first);
  await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
}

Future<void> _choose(WidgetTester tester, String field, String value) async {
  await tapOn(tester, find.widgetWithText(PickField, field));
  await tapOn(tester, find.widgetWithText(ListTile, value));
}

void main() {
  testWidgets('shows the answer to staff, and filters', (tester) async {
    final app = await _open(tester, [_question(1, 'Who picks the next process?')]);
    expect(app.api.bodyOf(_search), {'status': 'in_review'});
    expect(find.bySemanticsLabel(RegExp('Correct answer')), findsOneWidget);
    expect(
      find.text('Single choice · Easy · Marks: 1 · CO1 · Apply · operating systems · scheduling · v1'),
      findsOneWidget,
    );

    await tapOn(tester, find.text('Approved'));
    expect(app.api.bodyOf(_search), {'status': 'approved'});

    await tapOn(tester, find.text('Filters'));
    await _choose(tester, 'Course', 'CS301 Operating Systems');
    await _choose(tester, 'Course outcome', 'CO2: Manage memory');
    await _choose(tester, "Bloom's level", 'Apply');
    await _choose(tester, 'Type', 'Numerical');
    await _choose(tester, 'Difficulty', 'Hard');
    await tester.enterText(find.byType(TextField), ' Paging ');
    await tapOn(tester, find.text('Only my questions'));
    await tapOn(tester, _inDialog('Search'));
    expect(app.api.bodyOf(_search), {
      'status': 'approved',
      'course_id': 3,
      'co_id': 8,
      'bloom_level': 'apply',
      'type': 'numerical',
      'difficulty': 'hard',
      'topic': 'Paging',
      'mine': true,
    });
    await tapOn(tester, find.text('Filters (7)'));
    await tapOn(tester, _inDialog('Clear'));
    expect(find.text('Filters'), findsOneWidget);
  });

  testWidgets('approves', (tester) async {
    final app = await _open(tester, [_question(1, 'Who picks?')]);
    app.api.on['POST $base/versions/10/review'] = (_) {
      app.api.on[_search] = (_) => (200, <Object>[]);
      return (200, {'version_id': 10, 'status': 'approved'});
    };
    await tapOn(tester, find.widgetWithText(SubmitButton, 'Approve'));
    expect(app.api.to('POST $base/versions/10/review').single.url.queryParameters, {'approve': 'true'});
    expect(find.text('Version approved.'), findsOneWidget);
    expect(find.text('No questions match'), findsOneWidget);
  });

  testWidgets('sends back with a reason', (tester) async {
    final app = await _open(tester, [_question(1, 'Who picks?')]);
    app.api.on['POST $base/versions/10/review'] = (_) => (200, {'version_id': 10, 'status': 'rejected'});
    await tapOn(tester, find.text('Send back'));
    await tapOn(tester, _inDialog('Send back'));
    expect(find.text('A reason is required'), findsOneWidget);
    await tester.enterText(find.byType(TextField), 'Two options are correct');
    await tapOn(tester, _inDialog('Send back'));
    final request = app.api.to('POST $base/versions/10/review').single;
    expect(request.url.queryParameters, {'approve': 'false'});
    expect(jsonDecode(request.body), {'reason': 'Two options are correct'});
  });

  testWidgets('no review buttons for another department, and own ones first', (tester) async {
    await _open(tester, role: 'teacher', [
      _question(1, 'Not mine', more: {'can_review': false}),
      _question(2, 'Mine'),
    ]);
    expect(find.text('Approve'), findsOneWidget);
    expect(
      tester.getTopLeft(find.textContaining('Mine', findRichText: true)).dy,
      lessThan(tester.getTopLeft(find.textContaining('Not mine', findRichText: true)).dy),
    );
    // Faculty cannot retire, share or tag what is in review.
    await tapOn(tester, find.byTooltip('More actions').first);
    expect(find.text('Edit'), findsOneWidget);
    expect(find.text('Retire'), findsNothing);
    await tester.tapAt(Offset.zero);
    await tester.pumpAndSettle();
  });

  testWidgets('changes tags, or says why not', (tester) async {
    final app = await _open(tester, [_question(1, 'Who picks?')]);
    app.api.on['PUT $base/versions/10/tags'] = (_) => (200, _question(1, 'Who picks?'));
    await _more(tester, 'Tags');
    await _choose(tester, 'Course outcome', 'CO2: Manage memory');
    await _choose(tester, "Bloom's level", 'Not tagged');
    await tapOn(tester, _inDialog('Save tags'));
    expect(app.api.bodyOf('PUT $base/versions/10/tags'), {'bloom_level': null, 'co_id': 8});
    expect(find.text('Tags saved.'), findsOneWidget);

    const why = 'This question is in an approved exam; edit it to save a new version instead';
    app.api.on['PUT $base/versions/10/tags'] = (_) => (409, {'detail': why});
    await _more(tester, 'Tags');
    await tapOn(tester, _inDialog('Save tags'));
    expect(find.text(why), findsOneWidget);
  });

  testWidgets('retires after a yes, and restores', (tester) async {
    final app = await _open(tester, [_question(1, 'Who picks?')]);
    app.api.on['POST $base/questions/1/retire'] = (_) =>
        (200, {'question_id': 1, 'retired': true, 'changed': true});
    app.api.on['POST $base/questions/1/restore'] = (_) =>
        (200, {'question_id': 1, 'retired': false, 'changed': true});
    await _more(tester, 'Retire');
    expect(app.api.to('POST $base/questions/1/retire'), isEmpty);
    await tapOn(tester, _inDialog('Retire'));
    expect(find.text('Question retired'), findsOneWidget);

    app.api.on[_search] = (_) => (
      200,
      [
        _question(1, 'Who picks?', more: {'retired': true}),
      ],
    );
    await tapOn(tester, find.text('Filters'));
    await tapOn(tester, find.text('Retired questions'));
    await tapOn(tester, _inDialog('Search'));
    expect(app.api.bodyOf(_search), {'status': 'in_review', 'retired': true});
    expect(find.text('Approve'), findsNothing);
    await _more(tester, 'Restore');
    expect(find.text('Question restored'), findsOneWidget);
  });

  testWidgets('shares an approved AI question', (tester) async {
    final app = await _open(tester, [
      _question(1, 'Who picks?', more: {'status': 'approved', 'ai_generated': true, 'subject': null}),
    ]);
    app.api.on['POST $base/versions/10/share-global'] = (_) =>
        (201, {'global_version_id': 5, 'status': 'in_review'});
    await _more(tester, 'Share to global library');
    await tapOn(tester, _inDialog('Share'));
    expect(find.text('Enter a subject.'), findsOneWidget);
    await tester.enterText(find.byType(TextField).first, 'Operating systems');
    await tapOn(tester, _inDialog('Share'));
    expect(app.api.bodyOf('POST $base/versions/10/share-global'), {
      'subject': 'Operating systems',
      'grade': null,
      'topics': ['scheduling'],
    });
    expect(find.textContaining('after central review'), findsOneWidget);
  });

  testWidgets('written by hand: cannot be shared', (tester) async {
    await _open(tester, [
      _question(1, 'Who picks?', more: {'status': 'approved'}),
    ]);
    await tapOn(tester, find.byTooltip('More actions'));
    expect(find.text('Retire'), findsOneWidget);
    expect(find.text('Share to global library'), findsNothing);
  });

  testWidgets('fits a small phone with large text in Urdu', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    final app = staffApp('institution_admin', me: {'language': 'ur'});
    app.api.on['GET $base/offerings'] = (_) => (200, <Object>[]);
    await app.start(tester);
    await app.go(tester, '/staff/questions');
    await scrollTo(tester, find.text(translate('ur', 'reviewReason.sendBack')));
    await tester.drag(find.byType(ListView).last, const Offset(0, 4000));
    await tester.pumpAndSettle();
    await tapOn(tester, find.text(translate('ur', 'app.filters')));
    expect(tester.takeException(), isNull);
  });
}
