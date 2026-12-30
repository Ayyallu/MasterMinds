// US-108: supplementary exams in the staff exam form, exam page and internal marks.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:material_ui/material_ui.dart';

import 'exam_form_test.dart' show exam, path;
import 'staff_support.dart';
import 'support.dart';

const _offering = '$base/offerings/5';

Map<String, Object?> _row(
  int id,
  String title,
  String status, {
  int offering = 1,
  String type = 'CIA-1',
  int? original,
}) => {
  ...examRow(id, title, status),
  'exam_type': type,
  'course_offering_id': offering,
  'original_exam_id': original,
  'total_marks': 20,
};

void main() {
  late TestApp app;

  Future<void> open(WidgetTester tester, String page) async {
    app = staffApp('teacher');
    final api = app.api;
    api.on['GET $base/offerings'] = (_) => (
      200,
      [
        offeringRow(1, 'CS301'),
        offeringRow(2, 'CS302', name: 'Networks'),
        {...offeringRow(1, 'CS301'), 'id': 5},
      ],
    );
    api.on['GET $base/courses/1/outcomes'] = (_) => (200, outcomeList({}));
    api.on['GET $base/courses/2/outcomes'] = (_) => (200, outcomeList({}));
    api.on['GET $base/exams'] = (_) => (
      200,
      [
        _row(1, 'Unit 1', 'published'),
        _row(2, 'Unit 2', 'scheduled'), // not held yet
        _row(3, 'Unit 1 again', 'closed', type: 'Supplementary', original: 1), // not a regular exam
        _row(4, 'Networks unit 1', 'published', offering: 2), // another offering
        _row(5, 'Practice round', 'published', type: 'Practice'), // US-106: never an original
      ],
    );
    await app.start(tester);
    await app.go(tester, page);
  }

  final create = find.widgetWithText(FilledButton, 'Create draft');

  testWidgets('a supplementary exam names a held exam of its offering and a pass mark', (tester) async {
    await open(tester, '/staff/exams/new');
    app.api.on['POST $path'] = (_) => (201, exam());
    await type(tester, 'Exam title', 'Unit 1 supplementary');
    await choose(tester, 'Course offering', 'CS301');
    await choose(tester, 'Exam type', 'Supplementary');
    expect(find.widgetWithText(TextField, 'Weightage (%)'), findsNothing);
    expect(find.textContaining('Only students absent from it or below the pass mark'), findsOneWidget);

    await tapOn(tester, create);
    expect(find.text('Choose the original exam'), findsOneWidget);
    await tapOn(tester, find.widgetWithText(PickField, 'Original exam'));
    final dialog = find.byType(Dialog);
    expect(find.descendant(of: dialog, matching: find.textContaining('Unit 1')), findsOneWidget);
    expect(find.descendant(of: dialog, matching: find.textContaining('Unit 2')), findsNothing);
    expect(find.descendant(of: dialog, matching: find.textContaining('Networks')), findsNothing);
    expect(find.descendant(of: dialog, matching: find.textContaining('Practice round')), findsNothing);
    await tapOn(tester, find.descendant(of: dialog, matching: find.textContaining('Unit 1')));
    expect(find.text('In marks of the original exam (out of 20).'), findsOneWidget);

    for (final wrong in ['', '21', 'x']) {
      await type(tester, 'Pass mark', wrong);
      await tapOn(tester, create);
      expect(find.text('Enter a pass mark between 0 and 20'), findsOneWidget);
    }
    await type(tester, 'Pass mark', '10');
    await tapOn(tester, create);
    final body = app.api.bodyOf('POST $path');
    expect(body['exam_type'], 'Supplementary');
    expect(body['weightage'], isNull);
    expect(body['original_exam_id'], 1);
    expect(body['pass_mark'], 10);
  });

  testWidgets('a regular exam sends no original or pass mark', (tester) async {
    await open(tester, '/staff/exams/new');
    app.api.on['POST $path'] = (_) => (201, exam());
    await type(tester, 'Exam title', 'CIA one');
    await choose(tester, 'Course offering', 'CS301');
    await choose(tester, 'Exam type', 'CIA-1');
    await type(tester, 'Weightage (%)', '20');
    await tapOn(tester, create);
    final body = app.api.bodyOf('POST $path');
    expect(body.containsKey('original_exam_id'), isFalse);
    expect(body.containsKey('pass_mark'), isFalse);
    expect(body['weightage'], 20);
  });

  testWidgets('US-106: switching to Practice sends weightage 0 and no original or pass mark', (tester) async {
    await open(tester, '/staff/exams/new');
    app.api.on['POST $path'] = (_) => (201, exam());
    await type(tester, 'Exam title', 'Unit 1 practice');
    await choose(tester, 'Course offering', 'CS301');
    await choose(tester, 'Exam type', 'Supplementary');
    await tapOn(tester, find.widgetWithText(PickField, 'Original exam'));
    await tapOn(tester, find.descendant(of: find.byType(Dialog), matching: find.textContaining('Unit 1')));
    await type(tester, 'Pass mark', '10');
    await choose(tester, 'Exam type', 'Practice');
    expect(find.widgetWithText(PickField, 'Original exam'), findsNothing);
    expect(find.widgetWithText(TextField, 'Pass mark'), findsNothing);
    await tapOn(tester, create);
    final body = app.api.bodyOf('POST $path');
    expect(body['exam_type'], 'Practice');
    expect(body['weightage'], 0);
    expect(body.containsKey('original_exam_id'), isFalse);
    expect(body.containsKey('pass_mark'), isFalse);
  });

  testWidgets('the exam page says which exam it supplements and whom it reaches', (tester) async {
    await open(tester, '/staff');
    app.api.on['GET $path/9'] = (_) => (
      200,
      {
        ...exam(),
        'exam_type': 'Supplementary',
        'weightage': null,
        'original_exam_id': 1,
        'original_exam_title': 'Unit 1',
        'pass_mark': 10.0,
        'audience_count': 4,
      },
    );
    app.api.on['GET $path/9/preview'] = (_) => (200, <Object>[]);
    app.api.on['GET $path/9/coverage'] = (_) =>
        (200, {'total_marks': 0, 'by_co': <Object>[], 'by_bloom': <Object>[]});
    await app.go(tester, '/staff/exams/9');
    expect(find.text('Supplements'), findsOneWidget);
    expect(find.text('Unit 1'), findsOneWidget);
    expect(find.text('Pass mark'), findsOneWidget);
    expect(find.text('4 students'), findsOneWidget);
    expect(find.text('Weightage'), findsNothing);
  });

  testWidgets('internal marks show where a supplementary result counts', (tester) async {
    await open(tester, '/staff');
    app.api
      ..on['GET $_offering'] = ((_) => (
        200,
        {
          ...offeringRow(1, 'CS301'),
          'id': 5,
          'sections': <Object>[],
          'faculty': <Object>[],
          'students': [
            {'student_user_id': 1, 'roll_number': '21CS001', 'full_name': 'Asha Test', 'section': 'A'},
          ],
        },
      ))
      ..on['GET $_offering/internal-marks'] = ((_) => (
        200,
        {
          'internal_max': '20.00',
          'exams': [
            {'exam_id': 1, 'title': 'Unit 1', 'exam_type': 'CIA-1', 'weightage': '20.00', 'out_of': 20},
          ],
          'not_counted': <Object>[],
          'rows': [
            {
              'student_user_id': 1,
              'roll_number': '21CS001',
              'full_name': 'Asha Test',
              'exams': [
                {
                  'exam_id': 1,
                  'state': 'scored',
                  'marks': 14,
                  'weighted': '11.20',
                  'supplementary': {'exam_id': 3, 'title': 'Unit 1 again', 'out_of': 25},
                },
              ],
              'internal_total': '11.20',
              'complete': true,
            },
          ],
        },
      ));
    await app.go(tester, '/staff/courses/5');
    await tapOn(tester, find.text('Internal marks'));
    expect(find.textContaining('Where marked Supplementary'), findsOneWidget);
    expect(find.textContaining('14 / 25 (Supplementary)'), findsOneWidget);
  });
}
