// US-89: reading, correcting and publishing results.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/widgets.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _path = '$base/exams/3';

Map<String, Object?> _row(int id, String name, {int? marks, Map<String, Object?> more = const {}}) => {
  'student_user_id': id,
  'student_name': name,
  'register_number': '21CS00$id',
  'attempt_id': id * 10,
  'attempt_no': 1,
  'status': 'submitted',
  'awarded_marks': marks,
  'total_marks': marks == null ? null : 20,
  'corrected': false,
  ...more,
};

Map<String, Object?> _report({String status = 'closed', bool admin = true, List<Object?>? rows}) => {
  'exam_id': 3,
  'exam_title': 'CIA-1',
  'exam_status': status,
  'results_published': status == 'published',
  'participants': 2,
  'completed': 2,
  'held': status != 'live',
  'expected': 3,
  if (admin) 'integrity_visible': true,
  'rows':
      rows ??
      [
        _row(1, 'Asha Test', marks: 15, more: {if (admin) 'integrity_events': 2}),
        _row(2, 'Bala Test', marks: 5, more: {'status': 'expired', 'corrected': true}),
      ],
  'absentees': [
    {'student_user_id': 9, 'student_name': 'Chitra Test', 'register_number': '21CS009'},
  ],
};

Future<TestApp> _open(
  WidgetTester tester,
  Map<String, Object?> report, {
  String role = 'institution_admin',
}) async {
  final app = staffApp(role);
  app.api.on['GET $_path/report'] = (_) => (200, report);
  await app.start(tester);
  await app.go(tester, '/staff/exams/3/results');
  return app;
}

Finder _inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));

Future<void> _more(WidgetTester tester, String item) async {
  await tapOn(tester, find.byTooltip('More actions').first);
  await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
}

void main() {
  testWidgets('shows marks, status and the absent students', (tester) async {
    await _open(tester, _report());
    expect(find.text('1 of 3 students'), findsOneWidget);
    expect(find.text('50%'), findsOneWidget);
    expect(find.text('15 / 20 (75%)'), findsOneWidget);
    expect(find.text('Left the exam: 2'), findsOneWidget);
    await scrollTo(tester, find.text('Submitted when time ran out · Corrected'));
    await scrollTo(tester, find.text('Chitra Test'));
    expect(find.text('Absent students'), findsOneWidget);
  });

  testWidgets('publishes after a yes', (tester) async {
    final app = await _open(tester, _report());
    app.api.on['POST $_path/publish-results'] = (_) {
      app.api.on['GET $_path/report'] = (_) => (200, _report(status: 'published'));
      return (200, {'exam_id': 3, 'results_published': true});
    };
    await tapOn(tester, find.text('Publish results'));
    await tapOn(tester, _inDialog('Cancel'));
    expect(app.api.to('POST $_path/publish-results'), isEmpty);
    await tapOn(tester, find.text('Publish results'));
    await tapOn(tester, _inDialog('Publish results'));
    expect(find.text('Results published.'), findsOneWidget);
    expect(find.text('Results published'), findsOneWidget);
    expect(find.text('Score attempts'), findsNothing);
  });

  testWidgets('someone is still writing: says so and stays as it is', (tester) async {
    final app = await _open(tester, _report());
    const message = 'Some students are still writing with extra time.';
    app.api.on['POST $_path/publish-results'] = (_) => (409, {'detail': message});
    await tapOn(tester, find.text('Publish results'));
    await tapOn(tester, _inDialog('Publish results'));
    expect(find.text(message), findsOneWidget);
    expect(find.widgetWithText(SubmitButton, 'Publish results'), findsOneWidget);
  });

  testWidgets('scores again and says how many corrections were kept', (tester) async {
    final app = await _open(tester, _report());
    app.api.on['POST $_path/score'] = (_) => (200, {'scored': 1, 'kept_corrections': 1});
    await tapOn(tester, find.text('Score attempts'));
    expect(find.text('Attempts scored. 1 manually corrected score was kept.'), findsOneWidget);
  });

  testWidgets('corrects a score and shows its history', (tester) async {
    final app = await _open(tester, _report());
    app.api.on['POST $base/attempts/10/correct'] = (_) => (200, {'attempt_id': 10, 'awarded_marks': 17});
    await _more(tester, 'Correct score');
    final marks = find.byType(TextField).first;
    await tester.enterText(marks, '21');
    await tapOn(tester, _inDialog('Save correction'));
    expect(find.text('Enter a whole number from 0 to 20.'), findsOneWidget);
    await tester.enterText(marks, '17');
    await tapOn(tester, _inDialog('Save correction'));
    expect(find.text('A reason is required'), findsOneWidget);
    await tester.enterText(find.byType(TextField).last, 'Q3 key was wrong');
    await tapOn(tester, _inDialog('Save correction'));
    expect(app.api.bodyOf('POST $base/attempts/10/correct'), {
      'awarded_marks': 17,
      'reason': 'Q3 key was wrong',
    });
    expect(find.text('Score corrected to 17 / 20.'), findsOneWidget);

    app.api.on['GET $base/attempts/10/score-history'] = (_) => (
      200,
      {
        'time_zone': 'Asia/Kolkata',
        'entries': [
          {
            'kind': 'automatic',
            'previous_marks': null,
            'awarded_marks': 15,
            'total_marks': 20,
            'at': '2026-12-27T04:30:00Z',
          },
          {
            'kind': 'correction',
            'previous_marks': 15,
            'awarded_marks': 17,
            'total_marks': 20,
            'reason': 'Q3 key was wrong',
            'by_name': 'Rao Kumar',
            'at': '2026-12-27T05:30:00Z',
          },
        ],
      },
    );
    await _more(tester, 'History');
    expect(_inDialog('15 → 17 / 20'), findsOneWidget);
    expect(_inDialog('Correction · Rao Kumar'), findsOneWidget);
    expect(_inDialog('Automatic · System'), findsOneWidget);
    expect(find.textContaining(RegExp(r'11:00\sAM\nAsia/Kolkata')), findsOneWidget);
  });

  testWidgets('the timeline of a student, and a retry when it cannot be loaded', (tester) async {
    final app = await _open(tester, _report());
    app.api.on['GET $base/attempts/10/integrity'] = (_) => (503, {'detail': 'Busy'});
    await _more(tester, 'Integrity');
    app.api.on['GET $base/attempts/10/integrity'] = (_) => (
      200,
      {
        'started_at': '2026-12-27T04:30:00Z',
        'submitted_at': '2026-12-27T05:00:00Z',
        'left_tab_count': 2,
        'left_tab_seconds': 75,
        'devices': 1,
        'events': [
          {
            'kind': 'device',
            'at': '2026-12-27T04:30:00Z',
            'ip': '203.0.113.5',
            'user_agent': 'MasterMinds app',
          },
          {'kind': 'left_tab', 'at': '2026-12-27T04:40:00Z', 'duration_seconds': 70},
          {'kind': 'left_tab', 'at': '2026-12-27T04:45:00Z', 'duration_seconds': 5},
        ],
      },
    );
    await tapOn(tester, find.text('Try again'));
    expect(_inDialog('Left the exam tab 2 time(s), 1 min 15 s in total. Devices used: 1.'), findsOneWidget);
    expect(_inDialog('203.0.113.5 · MasterMinds app'), findsOneWidget);
    expect(_inDialog('Left the exam tab: 1 min 10 s'), findsOneWidget);
    expect(_inDialog('Submitted'), findsOneWidget);
  });

  testWidgets('faculty only read', (tester) async {
    await _open(tester, _report(admin: false), role: 'teacher');
    expect(find.text('Publish results'), findsNothing);
    expect(find.text('Score attempts'), findsNothing);
    expect(find.textContaining('Left the exam'), findsNothing);
    await tapOn(tester, find.byTooltip('More actions').first);
    expect(find.text('History'), findsOneWidget);
    expect(find.text('Correct score'), findsNothing);
    expect(find.text('Integrity'), findsNothing);
  });

  testWidgets('finds a student in a long list', (tester) async {
    await _open(tester, _report(rows: [for (var i = 1; i < 10; i++) _row(i, 'Student $i', marks: i)]));
    await tester.enterText(find.byType(TextField), '21cs007');
    await tester.pumpAndSettle();
    expect(find.text('Student 7'), findsOneWidget);
    expect(find.text('Student 1'), findsNothing);
  });

  testWidgets('not allowed: the message, no results', (tester) async {
    final app = await _open(tester, _report(), role: 'teacher');
    app.api.on['GET $_path/report'] = (_) => (403, {'detail': 'Not assigned to this class group'});
    await app.go(tester, '/staff');
    await app.go(tester, '/staff/exams/3/results');
    expect(find.text('Not assigned to this class group'), findsOneWidget);
    expect(find.text('Asha Test'), findsNothing);
  });

  testWidgets('fits a small phone with large text in Urdu', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    final app = staffApp('institution_admin', me: {'language': 'ur'});
    app.api.on['GET $_path/report'] = (_) => (200, _report());
    await app.start(tester);
    await app.go(tester, '/staff/exams/3/results');
    await scrollTo(tester, find.text('Chitra Test'));
    expect(tester.takeException(), isNull);
  });
}
