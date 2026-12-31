// US-122: a student's own internal marks, and the college's switch for them.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _path = 'GET /student/internal-marks';

Map<String, Object?> _me({bool marks = true}) => {
  'colleges': [
    {'id': 1, 'code': 'ABC', 'name': 'ABC College', 'internal_marks': marks},
  ],
};

Map<String, Object?> _exam(int id, String state, {num? marks, String? weighted, Object? supplementary}) => {
  'exam_id': id,
  'title': 'Unit $id',
  'exam_type': 'CIA-$id',
  'weightage': '20.00',
  'out_of': 50,
  'state': state,
  'marks': marks,
  'weighted': weighted,
  'supplementary': ?supplementary,
};

final _marks = {
  'enabled': true,
  'courses': [
    {
      'offering_id': 3,
      'offering_name': 'CS301 Odd 2026',
      'course_code': 'CS301',
      'course_name': 'Operating Systems',
      'term_name': 'Odd 2026',
      'total': '29.50',
      'maximum': '60.00',
      'exams': [
        _exam(1, 'scored', marks: 40, weighted: '16.00'),
        _exam(
          2,
          'scored',
          marks: 27,
          weighted: '13.50',
          supplementary: {'exam_id': 9, 'title': 'Second chance', 'out_of': 40},
        ),
        _exam(3, 'absent', weighted: '0.00'),
        _exam(4, 'not_published'),
      ],
    },
  ],
};

void main() {
  Future<TestApp> open(WidgetTester tester, Object answer, {bool marks = true}) async {
    final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
    app.api.student(me: _me(marks: marks));
    app.api.on[_path] = (_) => (200, answer);
    await app.start(tester);
    return app;
  }

  testWidgets('shows the marks of each course and the total', (tester) async {
    final app = await open(tester, _marks);
    await tapOn(tester, find.text('Open internal marks'));
    expect(app.api.to(_path).single.url.queryParameters, {'institution_id': '1'});
    expect(find.text('CS301 Operating Systems'), findsOneWidget);
    expect(find.textContaining('40 of 50 marks'), findsOneWidget);
    expect(find.text('16 of 20'), findsOneWidget);
    expect(find.textContaining('27 of 40 marks'), findsOneWidget);
    expect(find.text('Result of the supplementary exam Second chance'), findsOneWidget);
    expect(find.text('Absent'), findsOneWidget);
    expect(find.text('Not published yet'), findsOneWidget);
    expect(find.text('29.5 of 60'), findsOneWidget);
  });

  testWidgets('says when there are no marks yet', (tester) async {
    final app = await open(tester, {'enabled': true, 'courses': <Object>[]});
    await app.go(tester, '/student/marks');
    expect(find.text('No marks yet'), findsOneWidget);
  });

  testWidgets('is hidden when the college does not show them', (tester) async {
    final app = await open(tester, {'enabled': false, 'courses': <Object>[]}, marks: false);
    expect(find.text('Open internal marks'), findsNothing);
    await app.go(tester, '/student/marks');
    expect(find.textContaining('Your college does not show internal marks'), findsOneWidget);
  });

  testWidgets('a College Admin can hide them', (tester) async {
    final app = staffApp('institution_admin');
    var shown = true;
    app.api.on['GET $base/student-settings'] = (_) => (200, {'internal_marks': shown});
    app.api.on['PUT $base/student-settings'] = (_) {
      shown = false;
      return (200, {'internal_marks': false});
    };
    await app.start(tester);
    await app.go(tester, '/staff/college');
    await tapOn(tester, find.text('Marks for students'));
    await tapOn(tester, find.byType(SwitchListTile));
    expect(app.api.bodyOf('PUT $base/student-settings'), {'internal_marks': false});
    expect(tester.widget<SwitchListTile>(find.byType(SwitchListTile)).value, isFalse);
    expect(find.text('Internal marks are hidden from students'), findsOneWidget);
  });
}
