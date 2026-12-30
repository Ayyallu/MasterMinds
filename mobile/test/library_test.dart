// US-101: the global library.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'platform_support.dart';
import 'staff_support.dart';
import 'support.dart';

const _search = 'POST /global/library/search';
const _review = 'POST /global/questions/versions/40/review';

Map<String, Object?> _question(String status) => {
  'question_id': 4,
  'version_id': 40,
  'version_no': 1,
  'type': 'single_mcq',
  'text': 'What is 2 + 2?',
  'difficulty': 'easy',
  'marks': 1,
  'status': status,
  'subject': 'maths',
  'ai_generated': true,
  'topics': <String>[],
  'options': [
    {'id': 1, 'text': 'Four', 'is_correct': true},
    {'id': 2, 'text': 'Five', 'is_correct': false},
  ],
};

void main() {
  /// Opens the app as a reviewer who is in no college.
  Future<TestApp> reviewer(WidgetTester tester, {String status = 'in_review'}) async {
    final app = platformApp(
      me: {
        'is_super_admin': false,
        'platform_roles': ['central_academic_reviewer'],
        'roles': ['central_academic_reviewer'],
      },
    );
    app.api.on[_search] = (_) => (200, [_question(status)]);
    await app.start(tester);
    return app;
  }

  testWidgets('a reviewer starts with the questions that wait and approves one', (tester) async {
    final app = await reviewer(tester);
    expect(app.api.bodyOf(_search), {'status': 'in_review'});
    expect(app.api.to('GET /admin/dashboard'), isEmpty);
    app.api.on[_review] = (_) => (200, {'version_id': 40, 'status': 'approved'});
    await scrollTo(tester, find.text('Approve'));
    expect(find.textContaining('College'), findsNothing);
    await tapOn(tester, find.text('Approve'));
    expect(app.api.to(_review).single.url.queryParameters, {'approve': 'true'});
    expect(app.api.to(_search), hasLength(2));
  });

  testWidgets('a question is sent back with a reason', (tester) async {
    final app = await reviewer(tester);
    app.api.on[_review] = (_) => (200, {'version_id': 40, 'status': 'rejected'});
    await scrollTo(tester, find.text('Send back'));
    await tapOn(tester, find.text('Send back'));
    await tapOn(tester, find.widgetWithText(FilledButton, 'Send back'));
    expect(app.api.to(_review), isEmpty);
    await tester.enterText(find.byType(TextField).last, 'Two right answers');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Send back'));
    expect(app.api.to(_review).single.url.queryParameters, {'approve': 'false'});
    expect(app.api.bodyOf(_review), {'reason': 'Two right answers'});
  });

  testWidgets('a reviewer makes global questions with AI, which then wait for review', (tester) async {
    final app = await reviewer(tester);
    app.api
      ..on['GET /ai/status'] = ((_) =>
          (200, {'provider': 'claude', 'model': 'test-model', 'configured': true, 'source': 'platform'}))
      ..on['POST /global/ai/generate'] = ((_) => (
        202,
        {
          'id': 31,
          'status': 'pending',
          'provider': 'claude',
          'model': 'test-model',
          'requested_count': 5,
          'stored_count': 0,
          'rejected_count': 0,
          'duplicate_count': 0,
          'error': null,
          'breakdown': <String, Object?>{},
        },
      ))
      ..on['GET /global/ai/jobs'] = ((_) => (
        200,
        [
          {
            'id': 31,
            'status': 'completed',
            'provider': 'claude',
            'model': 'test-model',
            'requested_count': 5,
            'stored_count': 5,
            'rejected_count': 0,
            'duplicate_count': 0,
            'error': null,
            'breakdown': <String, Object?>{},
          },
        ],
      ));
    await tapOn(tester, find.text('Generate'));
    expect(app.api.to('GET /ai/status').single.url.queryParameters, isEmpty);
    await type(tester, 'Subject (optional)', 'Maths');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Generate'));
    final body = app.api.bodyOf('POST /global/ai/generate');
    expect(body['subject'], 'Maths');
    expect(body['idempotency_key'], isNotEmpty);
    expect(body.containsKey('course_id'), isFalse);
    await tapOn(tester, find.text('Review new candidates'));
    expect(find.text('Global library'), findsOneWidget);
    expect(app.api.bodyOf(_search), {'status': 'in_review'});
  });

  group('staff of a college', () {
    Future<TestApp> open(WidgetTester tester, {required bool used}) async {
      final app = staffApp('teacher');
      var isUsed = used;
      app.api
        ..on[_search] = ((_) => (200, [_question('approved')]))
        ..on['GET $base/offerings'] = ((_) => (200, [offeringRow(1, 'CS301'), offeringRow(2, 'CS302')]))
        ..on['GET $base/library/adopted'] = ((_) => (200, [if (isUsed) _question('approved')]))
        ..on['POST $base/library/adopt'] = ((_) {
          isUsed = true;
          return (200, <String, Object?>{});
        })
        ..on['DELETE $base/library/adopted/40'] = ((_) {
          isUsed = false;
          return (204, null);
        });
      await app.start(tester);
      await app.go(tester, '/staff/library');
      return app;
    }

    testWidgets('use an approved question, and cannot review or make any', (tester) async {
      final app = await open(tester, used: false);
      expect(find.text('Generate'), findsNothing);
      expect(find.text('Approve'), findsNothing);
      expect(find.text('In review'), findsNothing);
      await scrollTo(tester, find.text('Add to my exam pool'));
      await tapOn(tester, find.text('Add to my exam pool'));
      // The course whose exams may use it (US-114).
      expect(find.text('Which course is this question for?'), findsOneWidget);
      expect(app.api.to('POST $base/library/adopt'), isEmpty);
      await tapOn(tester, find.textContaining('CS302'));
      expect(app.api.bodyOf('POST $base/library/adopt'), {
        'version_ids': [40],
        'course_id': 2,
      });
      await scrollTo(tester, find.text('Remove from pool'));
    });

    testWidgets('see what they use and remove it', (tester) async {
      final app = await open(tester, used: true);
      await tapOn(tester, find.widgetWithText(ChoiceChip, 'In your exam pool'));
      await scrollTo(tester, find.text('Remove from pool'));
      await tapOn(tester, find.text('Remove from pool'));
      expect(app.api.to('DELETE $base/library/adopted/40'), hasLength(1));
      expect(find.textContaining('existing exams keep it'), findsOneWidget);
      expect(find.text('No questions match'), findsOneWidget);
    });

    testWidgets('search by subject', (tester) async {
      final app = await open(tester, used: false);
      await tapOn(tester, find.textContaining('Filters'));
      await type(tester, 'Subject', 'maths');
      await tapOn(tester, find.widgetWithText(FilledButton, 'Search'));
      expect(app.api.bodyOf(_search), {'subject': 'maths'});
    });
  });
}
