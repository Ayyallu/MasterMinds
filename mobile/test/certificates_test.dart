// US-130 and US-131: certificates of skill tests.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/student/certificates.dart';
import 'package:material_ui/material_ui.dart';

import 'exam_form_test.dart' show exam, path;
import 'staff_support.dart';
import 'support.dart';

const _number = '7K2M-9QXA-31TB-VW8D';
const _valid = <String, Object?>{
  'id': 4,
  'status': 'valid',
  'skill': 'Python programming',
  'exam_title': 'Python test 1',
  'college': 'ABC College',
  'issued_on': '2026-12-31',
  'name': 'பிரியா கண்ணன்',
  'number': _number,
  'has_logo': true,
  'institution_id': 1,
  'check_url': 'https://exams.example.com/certificate?number=$_number',
};
const _withdrawn = <String, Object?>{
  'id': 3,
  'status': 'withdrawn',
  'skill': 'Typing',
  'exam_title': 'Typing test',
  'college': 'ABC College',
  'issued_on': '2026-11-02',
  'reason': 'Wrong paper',
};

Map<String, Object?> _result({required bool passed, Object? certificate}) => {
  'exam_title': 'Python test 1',
  'practice': false,
  'attempt_no': 1,
  'total_marks': 20,
  'awarded_marks': passed ? 16 : 7,
  'questions': <Object>[],
  'skill_test': {
    'skill': 'Python programming',
    'pass_percent': 60,
    'passed': passed,
    'certificate': certificate,
  },
};

Future<TestApp> _student(WidgetTester tester, {List<Object> exams = const []}) async {
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api
    ..student()
    ..on['GET /student/exams'] = ((_) => (200, exams))
    ..on['GET /student/profile'] = ((_) => (200, {'full_name': 'Test Student', 'roll_number': '23CS001'}));
  await app.start(tester);
  return app;
}

void main() {
  testWidgets('a student shares the PDF, and a withdrawn certificate has none', (tester) async {
    final app = await _student(tester);
    app.api.on['GET /student/certificates'] = (_) => (
      200,
      {
        'certificates': [_valid, _withdrawn],
      },
    );
    await scrollTo(tester, find.text('My certificates'));
    await tapOn(tester, find.text('My certificates'));
    expect(find.text('Issued on December 31, 2026'), findsOneWidget);
    expect(find.text(_number), findsOneWidget);

    // Drawing pictures needs real time. The logo cannot be loaded here (404).
    await tester.runAsync(() async {
      await tester.tap(find.text('Save or share the certificate'));
      for (var i = 0; i < 100 && app.files.shared.isEmpty; i++) {
        await Future<void>.delayed(const Duration(milliseconds: 100));
      }
    });
    await tester.pumpAndSettle();
    final file = app.files.shared.single;
    expect((file.name, file.type), ('certificate-$_number.pdf', 'application/pdf'));
    expect(latin1.decode(file.bytes.sublist(0, 5)), '%PDF-');

    await scrollTo(tester, find.textContaining('Wrong paper'));
    expect(find.text('Not valid'), findsOneWidget);
    final card = find.ancestor(of: find.text('Typing'), matching: find.byType(CertificateCard));
    expect(find.descendant(of: card, matching: find.byIcon(Icons.ios_share)), findsNothing);
  });

  testWidgets('the exam list says what is needed, the result whether the student passed', (tester) async {
    final app = await _student(
      tester,
      exams: [
        {
          'id': 8,
          'institution_id': 1,
          'title': 'Python test 1',
          'exam_type': 'Skill test',
          'skill_name': 'Python programming',
          'pass_percent': 60,
          'status': 'scheduled',
          'start_at': '2030-01-01T10:00:00Z',
          'end_at': '2030-01-01T12:00:00Z',
          'duration_minutes': 60,
          'attempt_limit': 1,
          'results_published': false,
          'can_start': false,
          'attempts': <Object>[],
        },
      ],
    );
    await scrollTo(tester, find.text('Pass mark 60%'));

    app.api.on['GET /attempts/31/result'] = (_) => (200, _result(passed: false));
    await app.go(tester, '/student/results/31');
    expect(find.text('Skill test: Python programming'), findsOneWidget);
    expect(find.textContaining('Not passed'), findsOneWidget);
    expect(find.text('Save or share the certificate'), findsNothing);

    app.api.on['GET /attempts/32/result'] = (_) => (200, _result(passed: true, certificate: _valid));
    await app.go(tester, '/student/results/32');
    expect(find.textContaining('Passed'), findsOneWidget);
    expect(find.text('Save or share the certificate'), findsOneWidget);
  });

  testWidgets('faculty write a skill test, which has no weightage', (tester) async {
    final app = staffApp('teacher');
    app.api
      ..on['GET $base/offerings'] = ((_) => (200, [offeringRow(1, 'CS301')]))
      ..on['GET $base/courses/1/outcomes'] = ((_) => (200, outcomeList({})))
      ..on['POST $path'] = ((_) => (201, exam()));
    await app.start(tester);
    await app.go(tester, '/staff/exams/new');
    await type(tester, 'Exam title', 'Python test 1');
    await choose(tester, 'Course offering', 'CS301');
    await tapOn(tester, find.widgetWithText(PickField, 'Exam type'));
    final list = find.byType(Dialog);
    await tester.enterText(find.descendant(of: list, matching: find.byType(TextField)), 'skill');
    await tester.pumpAndSettle();
    await tapOn(tester, find.descendant(of: list, matching: find.text('Skill test')));
    expect(find.widgetWithText(TextField, 'Weightage (%)'), findsNothing);
    final create = find.widgetWithText(FilledButton, 'Create draft');
    await tapOn(tester, create);
    expect(find.text('Name the skill.'), findsOneWidget);
    await type(tester, 'Skill', 'Python programming');
    await type(tester, 'Pass mark in %', '101');
    await tapOn(tester, create);
    expect(find.text('Enter a pass mark between 1 and 100 percent.'), findsOneWidget);
    await type(tester, 'Pass mark in %', '60');
    await tapOn(tester, create);
    final body = app.api.bodyOf('POST $path');
    expect(body['skill_name'], 'Python programming');
    expect((body['pass_percent'], body['weightage']), (60, 0));
  });

  for (final role in ['institution_admin', 'teacher']) {
    testWidgets('$role sees who has a certificate; only admins withdraw', (tester) async {
      final app = staffApp(role);
      var withdrawn = false;
      app.api
        ..on['GET $base/exams/3/certificates'] = ((_) => (
          200,
          {
            'certificates': [
              {
                'id': 4,
                'number': _number,
                'full_name': 'Asha Test',
                'register_number': '23CS001',
                'issued_on': '2026-12-31',
                'status': withdrawn ? 'withdrawn' : 'valid',
                'reason': withdrawn ? 'Wrong paper' : null,
              },
            ],
          },
        ))
        ..on['POST $base/certificates/4/withdraw'] = ((_) {
          withdrawn = true;
          return (204, null);
        });
      await app.start(tester);
      await app.go(tester, '/staff/exams/3/certificates');
      expect(find.text(_number), findsOneWidget);
      expect(find.text('Valid'), findsOneWidget);
      if (role == 'teacher') {
        expect(find.byTooltip('More actions'), findsNothing);
        return;
      }
      await tapOn(tester, find.byTooltip('More actions'));
      await tapOn(tester, find.text('Withdraw'));
      expect(find.textContaining('This cannot be undone'), findsOneWidget);
      await tester.enterText(find.byType(TextField), 'Wrong paper');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Withdraw'));
      expect(app.api.bodyOf('POST $base/certificates/4/withdraw'), {'reason': 'Wrong paper'});
      expect(find.text('Withdrawn'), findsOneWidget);
      expect(find.text('Wrong paper'), findsOneWidget);
    });
  }
}
