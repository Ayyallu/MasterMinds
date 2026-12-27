// US-94: the academic structure.
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _batch = {
  'id': 6,
  'programme_id': 4,
  'programme_name': 'B.Sc Physics',
  'programme_code': 'BSC',
  'programme_semesters': 6,
  'is_legacy': false,
  'name': '2026-29',
  'start_year': 2026,
  'end_year': 2029,
  'current_semester': 3,
  'student_count': 60,
  'sections': [
    {'id': 61, 'name': 'A', 'student_count': 60},
  ],
};

const _programme = {
  'id': 4,
  'department_id': 2,
  'department_name': 'Physics',
  'name': 'B.Sc Physics',
  'code': 'BSC',
  'level': 'ug',
  'semesters': 2,
  'regulation': 'R2023',
  'is_legacy': false,
  'batch_count': 1,
};

void main() {
  late FakeApi api;

  Future<void> open(WidgetTester tester, String tab) async {
    final app = staffApp('institution_admin');
    api = app.api;
    for (final MapEntry(:key, :value) in {
      'academic-years': [
        {
          'id': 1,
          'name': '2026-27',
          'is_current': true,
          'start_date': '2026-06-01',
          'end_date': '2027-05-31',
        },
      ],
      'terms': [
        {
          'id': 5,
          'name': 'Odd 2026',
          'academic_year_id': 1,
          'sequence': 1,
          'start_date': null,
          'end_date': null,
        },
      ],
      'departments': [
        {'id': 2, 'name': 'Physics', 'code': 'PHY', 'hod_user_id': null},
      ],
      'courses': [
        {
          'id': 9,
          'code': 'PH101',
          'name': 'Optics',
          'credits': '4.0',
          'course_type': 'theory',
          'regulation': 'R2023',
          'department_id': 2,
        },
        {
          'id': 10,
          'code': 'PH102',
          'name': 'Waves',
          'credits': null,
          'course_type': null,
          'regulation': null,
          'department_id': null,
        },
      ],
      'programmes': [
        _programme,
        {..._programme, 'id': 40, 'name': 'Old records', 'code': '_LEGACY', 'is_legacy': true},
      ],
      'batches': [
        _batch,
        {..._batch, 'id': 60, 'name': 'Year 1', 'programme_name': 'Old records', 'is_legacy': true},
      ],
      'members': [
        {'user_id': 7, 'full_name': 'Test Teacher'},
      ],
    }.entries) {
      api.on['GET $base/$key'] = (_) => (200, value);
    }
    await app.start(tester);
    await app.go(tester, '/staff/academic');
    await tapOn(tester, find.widgetWithText(Tab, tab));
  }

  Finder inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));
  Future<void> more(WidgetTester tester, String item, {String button = 'More actions'}) async {
    await tapOn(tester, find.byTooltip(button).first);
    await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
  }

  testWidgets('a year is changed without losing its dates', (tester) async {
    await open(tester, 'Academic years');
    api.on['PUT $base/academic-years/1'] = (_) => (200, <String, Object?>{});
    expect(find.text('Current'), findsOneWidget);
    await more(tester, 'Edit');
    await type(tester, 'Name', ' ');
    await tapOn(tester, inDialog('Save'));
    expect(find.text('Fill in: Name'), findsOneWidget);
    await type(tester, 'Name', '2026-2027');
    await tapOn(tester, inDialog('Save'));
    expect(api.bodyOf('PUT $base/academic-years/1'), {
      'name': '2026-2027',
      'is_current': true,
      'start_date': '2026-06-01',
      'end_date': '2027-05-31',
    });
    expect(find.text('Saved'), findsOneWidget);
  });

  testWidgets('a term is added to a year', (tester) async {
    await open(tester, 'Terms');
    api.on['POST $base/terms'] = (_) => (201, {'id': 8});
    expect(find.text('2026-27 · Sequence 1'), findsOneWidget);
    await tapOn(tester, find.text('Add: Term'));
    await choose(tester, 'Academic year', '2026-27');
    await type(tester, 'Term name', 'Even 2027');
    await type(tester, 'Sequence', '2');
    await tapOn(tester, inDialog('Add'));
    expect(api.bodyOf('POST $base/terms'), {'academic_year_id': 1, 'name': 'Even 2027', 'sequence': 2});
  });

  testWidgets('a department gets a head, and stays when it is used', (tester) async {
    await open(tester, 'Departments');
    api.on['PUT $base/departments/2/hod'] = (_) => (200, <String, Object?>{});
    const used = 'Cannot delete: still used by courses. Remove or reassign those first.';
    api.on['DELETE $base/departments/2'] = (_) => (409, {'detail': used});
    expect(find.text('Head of department: No head'), findsOneWidget);
    await more(tester, 'Head of department');
    await tapOn(tester, find.text('Test Teacher'));
    expect(api.bodyOf('PUT $base/departments/2/hod'), {'user_id': 7});
    expect(find.text('Head of Physics updated.'), findsOneWidget);
    await more(tester, 'Delete');
    expect(api.to('DELETE $base/departments/2'), isEmpty);
    await tapOn(tester, inDialog('Delete'));
    expect(find.text(used), findsOneWidget);
    expect(find.text('Physics'), findsOneWidget);
  });

  testWidgets('course credits are whole or half', (tester) async {
    await open(tester, 'Courses');
    api.on['POST $base/courses'] = (_) => (201, {'id': 11});
    expect(find.text('Credits 4 · Theory · Physics'), findsOneWidget);
    await tapOn(tester, find.text('Add: Course'));
    await type(tester, 'Course code', 'PH103');
    await type(tester, 'Course title', 'Heat');
    await type(tester, 'Credits (optional)', '3.3');
    await tapOn(tester, inDialog('Add'));
    expect(find.text('Credits: enter a whole or half number from 0 to 40'), findsOneWidget);
    await type(tester, 'Credits (optional)', '3.5');
    await choose(tester, 'Type (optional)', 'Lab');
    await tapOn(tester, inDialog('Add'));
    expect(api.bodyOf('POST $base/courses'), {
      'code': 'PH103',
      'name': 'Heat',
      'credits': 3.5,
      'course_type': 'lab',
      'regulation': null,
      'department_id': null,
    });
  });

  testWidgets('a programme code that exists keeps the entries', (tester) async {
    await open(tester, 'Programmes');
    const taken = 'A programme with this code already exists';
    api.on['POST $base/programmes'] = (_) => (409, {'detail': taken});
    // The migrated one is read only.
    await scrollTo(tester, find.text('Holds migrated data'));
    expect(find.byTooltip('More actions'), findsOneWidget);
    expect(find.text('Courses by semester'), findsOneWidget);
    await tapOn(tester, find.text('Add: Programme'));
    await choose(tester, 'Department', 'Physics (PHY)');
    await type(tester, 'Name', 'Another one');
    await type(tester, 'Code', 'bsc');
    await tapOn(tester, inDialog('Add'));
    expect(find.text(taken), findsOneWidget);
    expect(find.text('Another one'), findsOneWidget);
    expect(api.bodyOf('POST $base/programmes'), {
      'department_id': 2,
      'name': 'Another one',
      'code': 'bsc',
      'level': 'ug',
      'semesters': 8,
      'regulation': null,
    });
  });

  testWidgets('courses of a programme by semester', (tester) async {
    await open(tester, 'Programmes');
    const courses = '$base/programmes/4/courses';
    api
      ..on['GET $courses'] = ((_) => (
        200,
        [
          {'id': 1, 'semester': 1, 'course_id': 9, 'code': 'PH101', 'name': 'Optics', 'credits': '4.0'},
        ],
      ))
      ..on['POST $courses'] = ((_) => (201, <String, Object?>{}))
      ..on['PUT $courses/1'] = ((_) => (200, <String, Object?>{}))
      ..on['DELETE $courses/1'] = ((_) => (204, null));
    await tapOn(tester, find.text('Courses by semester'));
    expect(find.text('PH101 Optics'), findsOneWidget);
    expect(find.text('No courses in this semester yet'), findsOneWidget);
    await more(tester, 'Link an existing course', button: 'Add to semester 2');
    // One that is in the programme already is not offered.
    expect(find.descendant(of: find.byType(Dialog), matching: find.textContaining('Optics')), findsNothing);
    await tapOn(tester, find.text('PH102 Waves'));
    expect(api.bodyOf('POST $courses'), {'semester': 2, 'course_id': 10});
    await more(tester, 'Create a new course', button: 'Add to semester 1');
    await type(tester, 'Course code', 'PH104');
    await type(tester, 'Course title', 'Sound');
    await tapOn(tester, inDialog('Add to semester'));
    expect(api.bodyOf('POST $courses'), {
      'semester': 1,
      'new_course': {
        'code': 'PH104',
        'name': 'Sound',
        'credits': null,
        'course_type': null,
        'regulation': null,
      },
    });
    await more(tester, 'Move to another semester');
    await tapOn(tester, find.descendant(of: find.byType(Dialog), matching: find.text('Semester 2')));
    expect(api.bodyOf('PUT $courses/1'), {'semester': 2});
    await more(tester, 'Remove');
    expect(find.text('Remove PH101 from semester 1? The course stays in the catalogue.'), findsOneWidget);
    await tapOn(tester, inDialog('Remove'));
    expect(api.to('DELETE $courses/1'), hasLength(1));
  });

  testWidgets('a batch is added with its sections and promoted', (tester) async {
    await open(tester, 'Batches');
    api
      ..on['POST $base/batches'] = ((_) => (201, <String, Object?>{}))
      ..on['POST $base/batches/6/sections'] = ((_) => (201, <String, Object?>{}))
      ..on['POST $base/batches/6/promote'] = ((_) =>
          (200, {'batch_id': 6, 'from_semester': 3, 'to_semester': 4, 'promoted': 58, 'not_moved': 2}));
    await tapOn(tester, find.text('Promote'));
    expect(find.textContaining('Move 2026-29 from semester 3 to semester 4?'), findsOneWidget);
    await tapOn(tester, inDialog('Promote'));
    expect(api.bodyOf('POST $base/batches/6/promote'), {'from_semester': 3});
    expect(find.textContaining('Students moved: 58. Kept their semester: 2.'), findsOneWidget);
    // A second tap with an old list is refused and says so.
    api.on['POST $base/batches/6/promote'] = (_) => (409, {'detail': 'This batch is now in semester 4'});
    await tapOn(tester, find.text('Promote'));
    await tapOn(tester, inDialog('Promote'));
    expect(find.text('This batch is now in semester 4'), findsOneWidget);

    await more(tester, 'Add section');
    await type(tester, 'Name', 'B');
    await tapOn(tester, inDialog('Add'));
    expect(api.bodyOf('POST $base/batches/6/sections'), {'name': 'B'});

    await tester.drag(find.byType(ListView).last, const Offset(0, 900));
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Add: Batch'));
    await tapOn(tester, find.widgetWithText(PickField, 'Programme'));
    expect(find.textContaining('Old records ('), findsNothing);
    await tapOn(tester, find.text('B.Sc Physics (BSC)'));
    await type(tester, 'Batch name', '2027-30');
    await type(tester, 'Start year', '2030');
    await type(tester, 'End year', '2027');
    await type(tester, 'Sections', 'A, B,');
    await tapOn(tester, inDialog('Add'));
    expect(find.text('The end year cannot be before the start year'), findsOneWidget);
    await type(tester, 'Start year', '2027');
    await type(tester, 'End year', '2030');
    await tapOn(tester, inDialog('Add'));
    expect(api.bodyOf('POST $base/batches'), {
      'programme_id': 4,
      'name': '2027-30',
      'start_year': 2027,
      'end_year': 2030,
      'current_semester': 1,
      'sections': ['A', 'B'],
    });
  });

  testWidgets('a batch of the old records is read only', (tester) async {
    await open(tester, 'Batches');
    await scrollTo(tester, find.text('Year 1'));
    // Its own menu and section menu are missing: only those of the other batch.
    expect(find.text('Migrated'), findsOneWidget);
    expect(find.text('Promote'), findsOneWidget);
  });

  testWidgets('students are checked first, then imported from a file (US-95)', (tester) async {
    const path = '$base/students/import';
    final app = staffApp('institution_admin');
    Map<String, Object?> answer(bool committed) => {
      'import_id': 3,
      'committed': committed,
      'total_rows': 3,
      'valid_rows': 2,
      'error_rows': 1,
      'created': 1,
      'updated': 1,
      'errors': [
        {'row': 3, 'message': 'Unknown batch 2020-23'},
      ],
    };
    app.api.on['POST $path'] = (r) =>
        (200, answer((jsonDecode(r.body) as Map<String, Object?>)['commit']! as bool));
    await app.start(tester);
    await app.go(tester, '/staff/people/import');
    expect(find.text('Check file'), findsNothing);

    app.files.chosen = (name: 'big.csv', bytes: null);
    await tapOn(tester, find.text('Choose a file'));
    expect(find.text('The file is larger than 2 MB'), findsOneWidget);
    app.files.chosen = (name: 'excel.csv', bytes: Uint8List.fromList([0x4a, 0xe9, 0x2c]));
    await tapOn(tester, find.text('Choose a file'));
    expect(find.textContaining('CSV UTF-8'), findsOneWidget);
    expect(app.api.to('POST $path'), isEmpty);

    app.files.chosen = (name: 'students.csv', bytes: utf8.encode('roll_number,full_name\n1,Ana'));
    await tapOn(tester, find.text('Choose a file'));
    await tapOn(tester, find.text('Check file'));
    expect(app.api.bodyOf('POST $path'), {'csv_text': 'roll_number,full_name\n1,Ana', 'commit': false});
    expect(find.text('Checked. Nothing is saved yet.'), findsOneWidget);
    await tapOn(tester, find.text('Import 2 valid row(s)'));
    expect(app.api.bodyOf('POST $path')['commit'], true);
    expect(find.text('Imported: 1 new, 1 updated, 1 with errors.'), findsOneWidget);
    await scrollTo(tester, find.text('Row 3: Unknown batch 2020-23'));
    // The content is gone; the same file must be chosen again.
    expect(find.text('Import 2 valid row(s)'), findsNothing);
    expect(find.text('Check file'), findsNothing);
  });
}
