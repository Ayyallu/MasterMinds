// US-90 to US-92: analysis, files, courses and reported answers.
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:masterminds_app/features/auth/session.dart';
import 'package:masterminds_app/features/staff/courses.dart';
import 'package:masterminds_app/features/staff/exports.dart';
import 'package:masterminds_app/features/staff/mark_sheet.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _exam = '$base/exams/3';
const _offering = '$base/offerings/5';
const _syllabus = '$base/courses/1/syllabus';

// A picture of one pixel, for the college's logo.
final _logo = base64.decode(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=',
);

final _csv = Uint8List.fromList(utf8.encode('roll_number,full_name\n21CS001,Asha Test\n'));

Map<String, Object?> _marks() => {
  'internal_max': '20.00',
  'exams': [
    {'exam_id': 3, 'title': 'Memory', 'exam_type': 'CIA-1', 'weightage': '20', 'out_of': 50},
  ],
  'not_counted': [
    {'exam_id': 4, 'title': 'Quiz one', 'exam_type': null, 'status': 'draft', 'reason': 'Not held yet'},
  ],
  'rows': [
    {
      'student_user_id': 1,
      'roll_number': '21CS001',
      'full_name': 'Asha Test',
      'exams': [
        {'exam_id': 3, 'state': 'scored', 'marks': 40, 'weighted': '16.00'},
      ],
      'internal_total': '16.00',
      'complete': true,
    },
    {
      'student_user_id': 2,
      'roll_number': '21CS002',
      'full_name': 'Bala Test',
      'exams': [
        {'exam_id': 3, 'state': 'absent', 'marks': null, 'weighted': '0.00'},
      ],
      'internal_total': '0.00',
      'complete': false,
    },
  ],
};

Map<String, Object?> _analysis({int students = 12}) => {
  'students': students,
  'target_percent': 60,
  'average_percent': 55.5,
  'discrimination_available': true,
  'min_students_for_discrimination': 10,
  'items': [
    {
      'no': 1,
      'version_id': 9,
      'text': 'What is a page fault?',
      'co_code': 'CO1',
      'bloom_level': 'apply',
      'students': 12,
      'answered': 11,
      'correct': 3,
      'omitted': 1,
      'facility': 0.25,
      'discrimination': -0.1,
      'flags': ['too_hard', 'negative_discrimination'],
      'options': [
        {'option_id': 1, 'text': 'A trap', 'is_correct': true, 'chosen': 3, 'percent': 25},
        {'option_id': 2, 'text': 'A bug', 'is_correct': false, 'chosen': 8, 'percent': 66.7},
      ],
    },
  ],
  'by_co': [
    {
      'co_id': 1,
      'code': 'CO1',
      'description': 'Explain memory',
      'questions': 1,
      'marks': 2,
      'students': 12,
      'average_percent': 40,
      'students_at_target': 3,
      'attainment_percent': 25,
    },
  ],
  'by_bloom': [
    {
      'level': 'apply',
      'label': 'Apply',
      'questions': 1,
      'marks': 2,
      'students': 12,
      'average_percent': 40,
      'students_at_target': 3,
      'attainment_percent': 25,
    },
  ],
  'by_topic': [
    {
      'topic': 'deadlock',
      'questions': 1,
      'marks': 2,
      'students': 12,
      'average_percent': 40,
      'students_at_target': 3,
      'attainment_percent': 25,
    },
  ],
};

Map<String, Object?> _report(int students) => {
  'exam_id': 3,
  'exam_title': 'CIA-1: Memory',
  'exam_status': 'closed',
  'results_published': false,
  'completed': 1,
  'held': true,
  'expected': 2,
  'rows': <Object>[],
  'absentees': <Object>[],
  'marksheet': {
    'college_name': 'ABC College',
    'course_code': 'CS301',
    'course_name': 'Operating Systems',
    'offering_name': 'CS301 A',
    'exam_type': 'CIA-1',
    'start_at': '2026-12-01T04:30:00Z',
    'time_zone': 'Asia/Kolkata',
    'total_marks': 20,
    'rows': [
      for (var i = 1; i <= students; i++)
        {
          'student_user_id': i,
          'student_name': 'Student $i',
          'register_number': '21CS$i',
          'awarded_marks': i.isOdd ? 12 : null,
          'status': i.isOdd ? 'present' : 'absent',
        },
    ],
  },
};

Map<String, Object?> _detail({String mode = 'section', bool old = false}) => {
  ...offeringRow(1, 'CS301'),
  'id': 5,
  'registration_mode': mode,
  'is_legacy': old,
  'sections': [
    {'id': 2, 'label': 'BSC 2026 A'},
  ],
  'faculty': [
    {'id': 7, 'full_name': 'Test Teacher'},
  ],
  'students': [
    {'student_user_id': 1, 'roll_number': '21CS001', 'full_name': 'Asha Test', 'section': 'A'},
  ],
};

Map<String, Object?> _document({bool shared = false, bool readable = true, bool open = false}) => {
  'id': 8,
  'title': 'Unit 3 notes',
  'filename': 'unit3.pdf',
  'content_type': 'application/pdf',
  'size_bytes': 2048,
  'text_status': readable ? 'ready' : 'no_text',
  'questions': 4,
  'shared_with_students': shared,
  'readable_by_students': open,
  'total_chars': readable ? 900 : 0,
  'sections': [
    if (readable) {'id': 81, 'label': 'Page 1', 'char_count': 900, 'preview': 'Paging'},
  ],
};

Map<String, Object?> _documents(List<Object?> documents, {bool canManage = true}) => {
  'can_manage': canManage,
  'max_chars': 12000,
  'max_bytes': 10 * 1024 * 1024,
  'documents': documents,
};

const _withChat = {
  'colleges': [
    {'id': 1, 'code': 'ABC', 'name': 'ABC College', 'chat_available': true},
  ],
};

void main() {
  Future<TestApp> open(
    WidgetTester tester,
    String page, {
    String role = 'teacher',
    Map<String, Object?> me = const {},
    void Function(FakeApi)? set,
  }) async {
    final app = staffApp(role, me: me);
    set?.call(app.api);
    await app.start(tester);
    await app.go(tester, page);
    return app;
  }

  Future<void> more(WidgetTester tester, String item) async {
    await tapOn(tester, find.byTooltip('More actions').last);
    await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
  }

  Finder inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));

  testWidgets('question analysis: difficulty, options, attainment and the target', (tester) async {
    final app = await open(
      tester,
      '/staff/exams/3/analysis',
      set: (api) => api
        ..on['GET $_exam/analysis'] = ((_) => (200, _analysis()))
        ..on['GET $_exam/analysis.csv'] = ((_) => (200, _csv)),
    );
    expect(find.text('Attainment by course outcome (target 60%)'), findsOneWidget);
    expect(find.text('25%'), findsNWidgets(2));
    await scrollTo(tester, find.text('Very hard'));
    expect(find.text('Check this question'), findsOneWidget);
    expect(find.text('Score by topic, weakest first', skipOffstage: false), findsOneWidget);
    expect(find.text('deadlock', skipOffstage: false), findsOneWidget);
    await tapOn(tester, find.text('Show options'));
    await scrollTo(tester, find.text('chosen by 8 (66.7%)'));
    expect(find.bySemanticsLabel(RegExp('Correct answer')), findsWidgets);

    await tester.drag(find.byType(ListView), const Offset(0, 2000));
    await tester.pumpAndSettle();
    await type(tester, 'Target score (%)', '0');
    await tapOn(tester, find.text('Recalculate'));
    expect(find.text('Enter a target between 1 and 100'), findsOneWidget);
    expect(app.api.to('GET $_exam/analysis'), hasLength(1));
    await type(tester, 'Target score (%)', '75');
    await tapOn(tester, find.text('Recalculate'));
    expect(app.api.to('GET $_exam/analysis').last.url.query, 'target=75');

    await more(tester, 'Export CSV');
    expect(app.files.shared.single.name, 'exam-3-item-analysis.csv');
    expect(app.files.shared.single.bytes, _csv);
  });

  testWidgets('question analysis before the exam has closed', (tester) async {
    const message = 'Item analysis is available once the exam has closed';
    await open(
      tester,
      '/staff/exams/3/analysis',
      set: (api) => api.on['GET $_exam/analysis'] = (_) => (409, {'detail': message}),
    );
    expect(find.text(message), findsOneWidget);
  });

  testWidgets('results as a CSV and as a printed mark sheet', (tester) async {
    final app = await open(
      tester,
      '/staff/exams/3/results',
      set: (api) => api
        ..on['GET $_exam/report'] = ((_) => (200, _report(80)))
        ..on['GET $_exam/report.csv'] = ((_) => (200, _csv)),
    );
    await more(tester, 'Export CSV');
    expect(app.files.shared.single.name, 'cia-1-memory-report.csv');
    expect(app.files.shared.single.type, 'text/csv');
    // Drawing pictures needs real time.
    await tester.runAsync(() async {
      await tester.tap(find.text('Mark sheet'));
      for (var i = 0; i < 100 && app.files.printed.isEmpty; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
    });
    final sheet = app.files.printed.single;
    expect(sheet.name, 'cia-1-memory-mark-sheet');
    expect(latin1.decode(sheet.pdf.sublist(0, 5)), '%PDF-');
    // 80 students need more than one page.
    expect(RegExp(r'/Type\s*/Page\b').allMatches(latin1.decode(sheet.pdf)).length, greaterThan(1));
  });

  testWidgets('a CSV that cannot be loaded says why, and copies go at sign-out', (tester) async {
    final app = await open(
      tester,
      '/staff/exams/3/results',
      set: (api) => api
        ..on['GET $_exam/report'] = ((_) => (200, _report(1)))
        ..on['GET $_exam/report.csv'] = ((_) => (404, {'detail': 'Exam not found'})),
    );
    await more(tester, 'Export CSV');
    expect(find.text('Exam not found'), findsOneWidget);
    expect(app.files.shared, isEmpty);
    final before = app.files.cleaned;
    await app.container(tester).read(sessionProvider.notifier).signOut();
    await tester.pumpAndSettle();
    expect(app.files.cleaned, before + 1);
  });

  test('file names', () {
    expect(fileName('CIA-1: Memory!', '-report.csv'), 'cia-1-memory-report.csv');
    expect(fileName('../../x', '.csv'), 'x.csv');
    expect(fileName('परीक्षा', '.csv'), 'exam.csv');
  });

  testWidgets('faculty see how much the students practise (US-124)', (tester) async {
    await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_offering/practice'] = ((_) => (
          200,
          {
            'available': 6,
            'students': 3,
            'answered': 20,
            'right': 15,
            'most_wrong': [
              {'question_id': 1, 'text': 'What is a page fault?', 'answered': 4, 'wrong': 3},
            ],
          },
        )),
    );
    await tapOn(tester, find.text('Practice by students'));
    expect(find.text('75%'), findsOneWidget);
    expect(find.text('3 of 4 wrong'), findsOneWidget);
    expect(find.textContaining('never who practised'), findsOneWidget);
  });

  testWidgets('faculty see their courses, students and internal marks', (tester) async {
    final app = await open(
      tester,
      '/staff',
      set: (api) => api
        ..on['GET $base/offerings'] = ((_) => (
          200,
          [
            {...offeringRow(1, 'CS301'), 'id': 5},
          ],
        ))
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_offering/internal-marks.csv'] = ((_) => (200, _csv))
        ..on['GET $_offering/internal-marks'] = ((_) => (200, _marks())),
    );
    await tapOn(tester, find.byIcon(Icons.menu));
    await tapOn(tester, find.widgetWithText(ListTile, 'Courses'));
    expect(find.text('Offer a course'), findsNothing);
    expect(find.text('Enrollment census'), findsNothing);
    await tapOn(tester, find.textContaining('CS301'));
    expect(find.text('Registered students (1)'), findsOneWidget);
    expect(find.text('Asha Test'), findsOneWidget);
    expect(find.byTooltip('More actions'), findsNothing);
    await tapOn(tester, find.text('Internal marks'));
    expect(find.text('Not counted yet: Quiz one (Not held yet).'), findsOneWidget);
    expect(find.text('16.00 / 20.00'), findsOneWidget);
    await scrollTo(tester, find.text('0.00 / 20.00'));
    expect(find.text('Incomplete'), findsOneWidget);
    await tapOn(tester, find.text('Export CSV'));
    expect(app.files.shared.single.name, endsWith('-internal-marks.csv'));
  });

  testWidgets('internal marks as a printed mark sheet', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_offering/internal-marks'] = ((_) => (200, _marks()))
        ..on['GET $_offering/internal-marks/sheet'] = ((_) => (
          200,
          {
            ..._marks(),
            'offering_name': 'CS301 Operating Systems (Odd 2026)',
            'course_code': 'CS301',
            'course_name': 'Operating Systems',
            'college_name': 'ABC College',
            'has_logo': true,
            'term_name': 'Odd 2026 2026-27',
            'sections': ['BTCSE 2023-27 A'],
            'department_name': 'CSE',
            'faculty': ['Dr. Rao'],
            'printed_at': '2026-12-29T10:15:00+05:30',
            'time_zone': 'Asia/Kolkata',
            'provisional': true,
          },
        ))
        ..on['GET $base/logo'] = ((_) => (200, _logo)),
    );
    await tapOn(tester, find.text('Internal marks'));
    // Drawing pictures needs real time.
    await tester.runAsync(() async {
      await tester.tap(find.text('Mark sheet'));
      for (var i = 0; i < 100 && app.files.printed.isEmpty; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
    });
    final sheet = app.files.printed.single;
    expect(sheet.name, endsWith('-internal-mark-sheet'));
    expect(latin1.decode(sheet.pdf.sublist(0, 5)), '%PDF-');
    expect(app.api.to('GET $base/logo'), hasLength(1));
    expect(app.api.to('GET $_offering/internal-marks/sheet'), hasLength(1));
  });

  testWidgets('a supplementary result on the printed internal marks sheet', (tester) async {
    // US-108: Bala was absent from CIA-1 and sat its supplementary exam.
    final marks = _marks();
    ((marks['rows']! as List<Object?>)[1]! as Map<String, Object?>)
      ..['exams'] = [
        {
          'exam_id': 3,
          'state': 'scored',
          'marks': 14,
          'weighted': '11.20',
          'supplementary': {'exam_id': 9, 'title': 'Memory supplementary', 'out_of': 25},
        },
      ]
      ..['internal_total'] = '11.20'
      ..['complete'] = true;
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_offering/internal-marks'] = ((_) => (200, marks))
        ..on['GET $_offering/internal-marks/sheet'] = ((_) => (
          200,
          {
            ...marks,
            'offering_name': 'CS301 Operating Systems (Odd 2026)',
            'college_name': 'ABC College',
            'has_logo': false,
            'printed_at': '2026-12-29T10:15:00+05:30',
            'time_zone': 'Asia/Kolkata',
            'provisional': false,
          },
        )),
    );
    await tapOn(tester, find.text('Internal marks'));
    await tester.runAsync(() async {
      await tester.tap(find.text('Mark sheet'));
      for (var i = 0; i < 100 && app.files.printed.isEmpty; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
    });
    expect(latin1.decode(app.files.printed.single.pdf.sublist(0, 5)), '%PDF-');
    expect(app.api.to('GET $base/logo'), isEmpty);
  });

  test('the printed internal marks sheet marks a supplementary result like the CSV', () {
    const MarkCell supplementary = (
      state: 'scored',
      marks: 14,
      weighted: '11.20',
      supplementary: (title: 'Memory supplementary', outOf: 25),
    );
    const MarkCell plain = (state: 'scored', marks: 9, weighted: '9.00', supplementary: null);
    const MarkCell absent = (state: 'absent', marks: null, weighted: '0.00', supplementary: null);
    // The number is the weighted contribution, the same as in the CSV.
    expect(internalSheetCell(supplementary), '11.20 Supp.');
    expect(internalSheetCell(plain), '9.00');
    expect(internalSheetCell(absent), 'AB');
    InternalMarks sheet(List<MarkCell> cells) => (
      max: '20.00',
      exams: [(type: 'CIA-1', title: 'Memory', outOf: 20, weightage: '20.00')],
      notCounted: const [],
      rows: [
        for (final c in cells)
          (name: 'Asha Test', rollNumber: null, exams: [c], total: c.weighted, complete: true),
      ],
    );
    expect(
      internalSheetSupplementaryNote(sheet([supplementary, plain, supplementary])),
      'Supp.: the student\'s better supplementary result counts in the original exam\'s place, '
      'as marks ÷ supplementary exam total × the original exam\'s weightage (Memory supplementary).',
    );
    expect(internalSheetSupplementaryNote(sheet([plain, absent])), isNull);
  });

  testWidgets('a College Admin offers a course to a section', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/new',
      role: 'institution_admin',
      set: (api) {
        api.on['GET $base/courses'] = (_) => (
          200,
          [
            {'id': 1, 'code': 'CS301', 'name': 'Operating Systems'},
          ],
        );
        api.on['GET $base/terms'] = (_) => (
          200,
          [
            {'id': 4, 'name': 'Odd 2026'},
          ],
        );
        api.on['GET $base/batches'] = (_) => (
          200,
          [
            {
              'id': 1,
              'name': '2026',
              'programme_code': 'BSC',
              'is_legacy': false,
              'sections': [
                {'id': 2, 'name': 'A'},
              ],
            },
            {
              'id': 9,
              'name': 'Old',
              'programme_code': '_LEGACY',
              'is_legacy': true,
              'sections': [
                {'id': 90, 'name': 'Z'},
              ],
            },
          ],
        );
        api.on['GET $base/members'] = (_) => (
          200,
          [
            {
              'user_id': 7,
              'full_name': 'Test Teacher',
              'email': 't@example.test',
              'roles': ['teacher'],
              'status': 'active',
            },
            {
              'user_id': 8,
              'full_name': 'Test Student',
              'email': null,
              'roles': ['student'],
              'status': 'active',
            },
          ],
        );
        api.on['POST $base/offerings'] = (_) => (201, {..._detail(), 'registered_count': 60});
        api.on['GET $_offering'] = (_) => (200, _detail());
      },
    );
    await tapOn(tester, find.widgetWithText(FilledButton, 'Create offering'));
    expect(find.text('Course: choose one'), findsOneWidget);
    await choose(tester, 'Course', 'CS301 Operating Systems');
    await choose(tester, 'Term', 'Odd 2026');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Create offering'));
    expect(find.text('Choose at least one section.'), findsOneWidget);
    await tapOn(tester, find.widgetWithText(PickField, 'Sections (all their students are registered)'));
    expect(find.textContaining('Old'), findsNothing);
    await tapOn(tester, find.text('BSC 2026 A'));
    await tapOn(tester, find.text('Done (1)'));
    await tapOn(tester, find.widgetWithText(PickField, 'Faculty'));
    expect(find.text('Test Student'), findsNothing);
    await tapOn(tester, find.text('Test Teacher'));
    await tapOn(tester, find.text('Done (1)'));
    await tapOn(tester, find.widgetWithText(FilledButton, 'Create offering'));
    expect(app.api.bodyOf('POST $base/offerings'), {
      'course_id': 1,
      'term_id': 4,
      'name': null,
      'registration_mode': 'section',
      'section_ids': [2],
      'faculty_user_ids': [7],
    });
    expect(find.text('Registered students (1)'), findsOneWidget);
  });

  testWidgets('chosen students are registered and dropped', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/5',
      role: 'institution_admin',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail(mode: 'selected')))
        ..on['GET $_offering/eligible-students'] = ((_) => (
          200,
          [
            {'student_user_id': 2, 'roll_number': '21CS002', 'full_name': 'Bala Test', 'section': 'A'},
            {'student_user_id': 3, 'roll_number': '21CS003', 'full_name': 'Chitra Test', 'section': 'A'},
          ],
        ))
        ..on['POST $_offering/registrations'] = ((_) => (200, {'registered': 1, 'already_registered': 0}))
        ..on['DELETE $_offering/registrations/1'] = ((_) => (204, null)),
    );
    await tapOn(tester, find.text('Register students'));
    await tapOn(tester, find.text('Chitra Test'));
    await tapOn(tester, find.text('Register (1)'));
    expect(app.api.bodyOf('POST $_offering/registrations'), {
      'student_user_ids': [3],
    });
    expect(find.text('1 new student(s) registered.'), findsOneWidget);
    await more(tester, 'Drop');
    expect(find.text('Drop Asha Test from this course? Earlier exam results are kept.'), findsOneWidget);
    await tapOn(tester, inDialog('Drop'));
    expect(app.api.to('DELETE $_offering/registrations/1'), hasLength(1));
    expect(find.text('Asha Test dropped from the course'), findsOneWidget);
  });

  testWidgets('an offering from the old records is read only', (tester) async {
    await open(
      tester,
      '/staff/courses/5',
      role: 'institution_admin',
      set: (api) => api.on['GET $_offering'] = (_) => (200, _detail(old: true)),
    );
    expect(find.textContaining('it is read-only for now'), findsOneWidget);
    expect(find.text('Register new section students'), findsNothing);
    expect(find.byTooltip('More actions'), findsNothing);
  });

  testWidgets('enrolment on a date', (tester) async {
    final app = await open(
      tester,
      '/staff/courses',
      role: 'institution_admin',
      set: (api) => api
        ..on['GET $base/offerings'] = ((_) => (200, <Object>[]))
        ..on['GET $base/reports/enrollment'] = ((_) => (200, {'active_enrollments': 412})),
    );
    await tapOn(tester, find.text('Enrollment census'));
    await tapOn(tester, find.widgetWithText(PickField, 'Census date'));
    await tapOn(tester, find.text('OK'));
    expect(find.text('412'), findsOneWidget);
    expect(
      app.api.to('GET $base/reports/enrollment').single.url.queryParameters['census_date'],
      matches(RegExp(r'^\d{4}-\d\d-\d\d$')),
    );
  });

  testWidgets('course outcomes', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $base/courses/1/outcomes'] = ((_) => (200, outcomeList({11: 'CO1'}, canManage: true)))
        ..on['POST $base/courses/1/outcomes'] = ((_) => (409, {'detail': 'This course already has CO1'}))
        ..on['DELETE $base/courses/1/outcomes/11'] = ((_) => (409, {'detail': 'Still used by 2 questions'})),
    );
    await tapOn(tester, find.widgetWithText(Tab, 'Course outcomes'));
    await tapOn(tester, find.text('Add outcome'));
    await tapOn(tester, inDialog('Save'));
    expect(find.text('Enter a code and a description'), findsOneWidget);
    await type(tester, 'Code', 'CO1');
    await type(tester, 'Description', 'Explain memory');
    await tapOn(tester, inDialog('Save'));
    expect(find.text('This course already has CO1'), findsOneWidget);
    app.api.on['POST $base/courses/1/outcomes'] = (_) => (201, {'id': 12, 'code': 'CO2'});
    await type(tester, 'Code', 'CO2');
    await tapOn(tester, inDialog('Save'));
    expect(app.api.bodyOf('POST $base/courses/1/outcomes'), {'code': 'CO2', 'description': 'Explain memory'});
    expect(find.byType(AlertDialog), findsNothing);
    await more(tester, 'Delete');
    await tapOn(tester, inDialog('Delete'));
    expect(find.text('Still used by 2 questions'), findsOneWidget);
  });

  testWidgets('a syllabus is uploaded, and a scan is explained', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_syllabus'] = ((_) => (200, _documents([])))
        ..on['POST $_syllabus'] = ((_) => (409, {'detail': 'This file is already in the syllabus'})),
    );
    await tapOn(tester, find.widgetWithText(Tab, 'Syllabus'));
    await tapOn(tester, find.text('Upload syllabus'));
    await tapOn(tester, inDialog('Upload'));
    expect(find.text('Choose a file first'), findsOneWidget);
    app.files.chosen = (name: 'big.pdf', bytes: null);
    await tapOn(tester, inDialog('Choose a file'));
    expect(find.text('The file is larger than 10 MB'), findsWidgets);
    app.files.chosen = (name: 'unit3.pdf', bytes: Uint8List.fromList(utf8.encode('%PDF-test')));
    await tapOn(tester, inDialog('Choose a file'));
    expect(find.text('unit3.pdf'), findsOneWidget);
    await type(tester, 'Title (optional)', 'Unit 3 notes');
    await tapOn(tester, inDialog('Upload'));
    expect(find.text('This file is already in the syllabus'), findsOneWidget);
    app.api.on['POST $_syllabus'] = (_) => (201, _document(readable: false));
    app.api.on['GET $_syllabus'] = (_) => (200, _documents([_document(readable: false)]));
    await tapOn(tester, inDialog('Upload'));
    final request = app.api.to('POST $_syllabus').last;
    expect(request.headers['content-type'], startsWith('multipart/form-data; boundary='));
    expect(request.headers['authorization'], 'Bearer a');
    expect(
      utf8.decode(request.bodyBytes),
      allOf(contains('filename="unit3.pdf"'), contains('%PDF-test'), contains('Unit 3 notes')),
    );
    expect(inDialog(tr('app.scanHint')), findsOneWidget);
    await tapOn(tester, inDialog('Done'));
    expect(find.text('No text found'), findsOneWidget);
    expect(find.text('Try the chatbot'), findsNothing);
  });

  testWidgets('US-134: a chapter of the textbook is added and its file replaced', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_syllabus'] = ((_) => (200, _documents([_document()])))
        ..on['POST $_syllabus'] = ((_) => (201, _document())),
    );
    Finder dialogButton(String text) => inDialog(text).last;
    await tapOn(tester, find.widgetWithText(Tab, 'Syllabus'));
    await more(tester, 'Download'); // a file that is no chapter cannot be replaced
    expect(find.text('Replace file'), findsNothing);
    await tapOn(tester, find.text('Add a chapter'));
    app.files.chosen = (name: 'big.pdf', bytes: null);
    await tapOn(tester, inDialog('Choose a file'));
    expect(find.textContaining('or split the chapter'), findsWidgets);
    app.files.chosen = (name: 'ch1.pdf', bytes: Uint8List.fromList(utf8.encode('%PDF-scan')));
    await tapOn(tester, inDialog('Choose a file'));
    await tapOn(tester, dialogButton('Upload'));
    expect(find.text(tr('app.confirmFirst')), findsOneWidget);
    await tapOn(tester, inDialog(tr('chapters.rights')));
    await type(tester, 'Chapter number', '101');
    await tapOn(tester, dialogButton('Upload'));
    expect(find.text(tr('chapters.numberProblem')), findsOneWidget);
    await type(tester, 'Chapter number', '1');
    final chapter = {..._document(), 'title': 'Chapter 1', 'chapter_no': 1};
    app.api.on['POST $_syllabus'] = (_) => (201, chapter);
    app.api.on['GET $_syllabus'] = (_) => (200, _documents([chapter]));
    await tapOn(tester, dialogButton('Upload'));
    final sent = utf8.decode(app.api.to('POST $_syllabus').single.bodyBytes);
    expect(sent, allOf(contains('name="chapter_no"'), contains('name="rights_confirmed"'), contains('true')));

    app.api.on['PUT $_syllabus/8/file'] = (_) => (200, chapter);
    await more(tester, 'Replace file');
    expect(find.text('Chapter number'), findsNothing);
    await tapOn(tester, inDialog('Choose a file'));
    await tapOn(tester, inDialog(tr('chapters.rights')));
    await tapOn(tester, dialogButton('Upload'));
    expect(app.api.to('PUT $_syllabus/8/file'), hasLength(1));
  });

  testWidgets('US-135: scanned pages are read, and those left are read again', (tester) async {
    final chapter = {..._document(readable: false), 'title': 'Chapter 1', 'chapter_no': 1};
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_syllabus'] = ((_) => (
          200,
          _documents([
            {...chapter, 'text_status': 'reading'},
          ]),
        ))
        ..on['POST $_syllabus/8/scan'] = ((_) => (403, {'detail': 'The AI budget is used up'})),
    );
    await tapOn(tester, find.widgetWithText(Tab, 'Syllabus'));
    expect(find.text('Reading'), findsOneWidget);
    app.api.on['GET $_syllabus'] = (_) => (
      200,
      _documents([
        {
          ..._document(),
          'title': 'Chapter 1',
          'unread_pages': [2, 3, 4, 7],
          'scan_error': 'These pages could not be read.',
        },
      ]),
    );
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.text('Reading'), findsNothing);
    expect(find.text('Pages without text: 2-4, 7'), findsOneWidget);
    expect(find.text('These pages could not be read.'), findsOneWidget);
    await more(tester, 'Read scanned pages');
    await tapOn(tester, inDialog(tr('scans.rights')));
    await tapOn(tester, inDialog('Read scanned pages').last);
    expect(find.text('The AI budget is used up'), findsOneWidget);
    app.api.on['POST $_syllabus/8/scan'] = (_) => (202, {'pages': 4});
    app.api.on['GET $_syllabus'] = (_) => (200, _documents([_document()]));
    await more(tester, 'Read scanned pages');
    await tapOn(tester, inDialog(tr('scans.rights')));
    await tapOn(tester, inDialog('Read scanned pages').last);
    expect(app.api.bodyOf('POST $_syllabus/8/scan'), {'rights_confirmed': true});
    expect(find.textContaining('Pages without text'), findsNothing);
  });

  testWidgets('sharing needs a confirmation, then the chatbot can be tried', (tester) async {
    final app = await open(
      tester,
      '/staff/courses/5',
      me: _withChat,
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_syllabus'] = ((_) => (200, _documents([_document()])))
        ..on['GET $_syllabus/8/download'] = ((_) => (200, Uint8List.fromList([1, 2, 3])))
        ..on['GET $_syllabus/8/sections/81'] = ((_) =>
            (200, {'id': 81, 'label': 'Page 1', 'text': 'Paging is ...'}))
        ..on['PUT $_syllabus/8/sharing'] = ((_) {
          api.on['GET $_syllabus'] = (_) => (200, _documents([_document(shared: true)]));
          return (200, {'id': 8, 'shared_with_students': true});
        })
        ..on['POST $base/courses/1/chat/try'] = ((_) => (
          200,
          {
            'status': 'answered',
            'answer': 'A page fault is a trap.',
            'sources': [
              {'title': 'Unit 3 notes', 'label': 'Page 1'},
            ],
          },
        )),
    );
    await tapOn(tester, find.widgetWithText(Tab, 'Syllabus'));
    await more(tester, 'Check text');
    await tapOn(tester, find.text('Page 1'));
    expect(find.text('Paging is ...'), findsOneWidget);
    await tapOn(tester, inDialog('Close'));
    await tapOn(tester, find.byType(BackButton));
    await more(tester, 'Download');
    expect(app.files.shared.single.name, 'unit3.pdf');
    expect(app.files.shared.single.type, 'application/pdf');

    await more(tester, 'Share with chatbot');
    await tapOn(tester, inDialog('Share with chatbot'));
    expect(find.text(tr('app.confirmFirst')), findsOneWidget);
    expect(app.api.to('PUT $_syllabus/8/sharing'), isEmpty);
    await tapOn(tester, find.text('This file has no exam questions or answers'));
    await tapOn(tester, inDialog('Share with chatbot'));
    expect(app.api.bodyOf('PUT $_syllabus/8/sharing'), {'shared': true, 'no_exam_questions': true});
    expect(find.text('Students can ask about this'), findsOneWidget);

    await type(tester, 'Your test question', 'What is a page fault?');
    await tapOn(tester, find.widgetWithText(SubmitButton, 'Ask'));
    await scrollTo(tester, find.text('From: Unit 3 notes, Page 1'));
    expect(app.api.bodyOf('POST $base/courses/1/chat/try'), {'question': 'What is a page fault?'});
  });

  testWidgets('students may read a file, also a scan and without the chatbot (US-126)', (tester) async {
    var isOpen = false;
    final app = await open(
      tester,
      '/staff/courses/5',
      set: (api) => api
        ..on['GET $_offering'] = ((_) => (200, _detail()))
        ..on['GET $_syllabus'] = ((_) => (200, _documents([_document(readable: false, open: isOpen)])))
        ..on['PUT $_syllabus/8/reading'] = ((_) {
          isOpen = !isOpen;
          return (200, _document(readable: false, open: isOpen));
        }),
    );
    await tapOn(tester, find.widgetWithText(Tab, 'Syllabus'));
    await more(tester, 'Let students read');
    expect(find.textContaining('cannot be taken back'), findsOneWidget);
    await tapOn(tester, inDialog('Let students read'));
    expect(app.api.to('PUT $_syllabus/8/reading'), isEmpty);
    await tapOn(tester, find.text('This file has no exam questions or answers'));
    await tapOn(tester, inDialog('Let students read'));
    expect(app.api.bodyOf('PUT $_syllabus/8/reading'), {'readable': true, 'no_exam_questions': true});
    expect(find.text('Students can read this file'), findsOneWidget);
    await more(tester, 'Stop reading');
    expect(app.api.bodyOf('PUT $_syllabus/8/reading')['readable'], false);
    expect(find.text('Students can read this file'), findsNothing);
  });

  Map<String, Object?> doubt({String? correction, bool added = false}) => {
    'id': 6,
    'course_id': 1,
    'course_code': 'CS301',
    'course_name': 'Operating Systems',
    'question': 'What is a page fault?',
    'answer': 'A broken page.',
    'sources': [
      {'title': 'Unit 3 notes', 'label': 'Page 1'},
    ],
    'reason': 'The book says otherwise',
    'created_at': '2026-12-20T10:00:00Z',
    'correction': correction,
    'in_course_material': added,
  };

  testWidgets('a reported answer is corrected and added for everyone', (tester) async {
    final app = await open(
      tester,
      '/staff',
      me: _withChat,
      set: (api) => api
        ..on['GET $base/chat/reports'] = ((r) => (
          200,
          {
            'waiting': 1,
            'reports': [
              if (r.url.queryParameters['corrected'] == 'true')
                doubt(correction: 'It is a trap.', added: true)
              else
                doubt(),
            ],
          },
        ))
        ..on['POST $base/chat/reports/6/correct'] = ((_) => (200, doubt(correction: 'It is a trap.')))
        ..on['POST $base/chat/reports/6/course-material'] = ((_) =>
            (200, doubt(correction: 'It is a trap.', added: true))),
    );
    await tapOn(tester, find.byIcon(Icons.menu));
    await tapOn(tester, find.widgetWithText(ListTile, 'Reported answers'));
    expect(find.text('The book says otherwise'), findsOneWidget);
    await tapOn(tester, find.text('Write correction'));
    await tapOn(tester, inDialog('Save correction'));
    expect(find.text('Write a correction of at least 3 characters'), findsOneWidget);
    await type(tester, 'Correction', 'It is a trap.');
    await tapOn(tester, inDialog('Save correction'));
    expect(app.api.bodyOf('POST $base/chat/reports/6/correct'), {'correction': 'It is a trap.'});
    expect(find.text('Use this correction for every student?'), findsOneWidget);
    await tapOn(tester, find.text('This has no exam questions or answers'));
    await tapOn(tester, inDialog('Add to course material'));
    expect(app.api.bodyOf('POST $base/chat/reports/6/course-material'), {
      'question': 'What is a page fault?',
      'no_exam_questions': true,
    });
    await tapOn(tester, find.text('Corrected'));
    expect(find.text('In the course material'), findsOneWidget);
    await scrollTo(tester, find.text('To change it, delete the document first.'));
    expect(find.text('Change correction'), findsNothing);
  });

  testWidgets('no reported answers in the menu without the chatbot', (tester) async {
    await open(tester, '/staff');
    await tapOn(tester, find.byIcon(Icons.menu));
    expect(find.widgetWithText(ListTile, 'Reported answers'), findsNothing);
  });
}
