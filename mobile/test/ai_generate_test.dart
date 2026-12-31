// US-88: making questions with AI.
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/app.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _generate = 'POST $base/ai/generate';

const _jobs = 'GET $base/ai/jobs';

Map<String, Object?> job({
  int id = 31,
  String status = 'completed',
  int stored = 5,
  String? error,
  Map<String, Object?> more = const {},
}) => {
  'id': id,
  'status': status,
  'provider': 'claude',
  'model': 'test-model',
  'requested_count': 5,
  'stored_count': stored,
  'rejected_count': 0,
  'duplicate_count': 0,
  'error': error,
  'breakdown': {
    'by_type': {'single_mcq': 3, 'numerical': 2},
    'by_difficulty': {'easy': 5},
    'by_co': {'CO1': 5},
    'by_bloom': {'apply': 5},
    'by_source': {'Page 3': 5},
  },
  'done_count': 0,
  'can_cancel': status == 'pending' || status == 'running',
  'can_retry': status == 'failed' || status == 'cancelled',
  'subject': 'Physics',
  'mine': true,
  'created_at': '2026-12-30T04:30:00Z',
  ...more,
};

Map<String, Object?> budget({bool warning = false, bool usedUp = false, bool own = false}) => {
  'month': '2026-12-01',
  'effective_budget_inr': '1000.00',
  'spent_inr': '850.00',
  'percent_used': 85.0,
  'warning': warning,
  'used_up': usedUp,
  'own_key': own,
};

void main() {
  late TestApp app;

  Future<void> open(WidgetTester tester, {Map<String, String>? kept, String page = '/staff/ai'}) async {
    app = staffApp('teacher');
    app.data.saved.addAll(kept ?? {});
    final api = app.api;
    api.on['GET /ai/status'] = (_) =>
        (200, {'provider': 'claude', 'model': 'test-model', 'configured': true, 'source': 'platform'});
    api.on['GET $base/ai/budget'] = (_) => (200, budget());
    api.on['GET $base/library/stats'] = (_) =>
        (200, {'reused_from_library': 3, 'ai_generated': 40, 'shared_to_library': 1});
    api.on['GET $base/offerings'] = (_) => (200, [offeringRow(1, 'CS301')]);
    api.on['GET $base/courses/1/outcomes'] = (_) => (200, outcomeList({11: 'CO1', 12: 'CO2'}));
    api.on['GET $base/courses/1/syllabus'] = (_) => (
      200,
      {
        'can_manage': true,
        'max_chars': 12000,
        'max_bytes': 1000000,
        'documents': [
          {
            'id': 5,
            'title': 'Long book',
            'text_status': 'ready',
            'total_chars': 15000,
            'sections': [
              for (var i = 1; i <= 3; i++)
                {'id': 50 + i, 'label': 'Page $i', 'char_count': 5000, 'preview': 'Text $i'},
            ],
          },
          {'id': 6, 'title': 'Scan', 'text_status': 'no_text', 'total_chars': 0, 'sections': <Object>[]},
        ],
      },
    );
    api.on[_generate] = (_) => (202, job(status: 'pending', stored: 0));
    api.on[_jobs] = (_) => (200, [job()]);
    await app.start(tester);
    if (page != '/staff') await app.go(tester, page);
  }

  Future<void> generate(WidgetTester tester) => tapOn(tester, find.widgetWithText(FilledButton, 'Generate'));

  testWidgets('from the menu: which AI, and questions of a course that wait for review', (tester) async {
    await open(tester, page: '/staff');
    await tapOn(tester, find.byIcon(Icons.menu));
    await tapOn(tester, find.text('AI generation'));
    expect(find.text('Using claude · test-model'), findsOneWidget);
    await type(tester, 'Count', '51');
    await generate(tester);
    expect(find.text('Count: enter a whole number from 1 to 50'), findsOneWidget);
    await type(tester, 'Count', '5');
    await choose(tester, 'Course (optional)', 'CS301');
    await tapOn(tester, find.textContaining('CO1:'));
    await tapOn(tester, find.textContaining('CO2:'));
    await generate(tester);
    expect(find.text('Tick at least one course outcome'), findsOneWidget);
    await tapOn(tester, find.textContaining('CO1:'));
    await type(tester, 'Instructions (optional)', 'Short scenarios');
    expect(app.api.to(_generate), isEmpty);
    await generate(tester);

    final body = app.api.bodyOf(_generate);
    expect(body.remove('idempotency_key'), hasLength(24));
    expect(body, {
      'question_type': 'single_mcq',
      'count': 5,
      'difficulty': 'medium',
      'subject': null,
      'grade': null,
      'topics': <Object>[],
      'course_id': 1,
      'co_ids': [11],
      'instructions': 'Short scenarios',
    });
    expect(find.text('Your request is in the queue. You can leave this page.'), findsOneWidget);
    expect(find.text('Physics · 5 questions'), findsOneWidget);
    expect(find.text('By type: 3 Single choice, 2 Numerical · By difficulty: 5 Easy'), findsOneWidget);
    expect(find.text('By syllabus section: 5 Page 3'), findsOneWidget);
    await tapOn(tester, find.text('Review new candidates'));
    expect(app.api.bodyOf('POST $base/questions/search'), {'job_id': 31});
    expect(find.text('Only the questions of AI request #31 are shown.'), findsOneWidget);
    // Nothing is left to ask for.
    expect(app.data.saved.values.join(), isNot(contains('idempotency_key')));
  });

  testWidgets('a mix with a split', (tester) async {
    await open(tester);
    await tapOn(tester, find.text('Mix several question types'));
    await tapOn(tester, find.text('Split by difficulty'));
    await generate(tester);
    expect(find.text('Choose a question type and how many questions'), findsOneWidget);
    await type(tester, 'Single choice', '40');
    await type(tester, 'Numerical', '20');
    await generate(tester);
    expect(find.text('How many of each type: enter a whole number from 1 to 50'), findsOneWidget);
    await type(tester, 'Numerical', '5');
    expect(find.text('Total: 45 of up to 50 questions'), findsOneWidget);
    await type(tester, 'Hard (%)', '30');
    await generate(tester);
    expect(find.text('The difficulty split must add up to 100%'), findsOneWidget);
    await type(tester, 'Easy (%)', '30');
    await generate(tester);
    final body = app.api.bodyOf(_generate);
    expect(body['mix'], [
      {'question_type': 'single_mcq', 'count': 40},
      {'question_type': 'numerical', 'count': 5},
    ]);
    expect(body['difficulty_split'], {'easy': 30, 'medium': 40, 'hard': 30});
    expect(body.containsKey('question_type'), isFalse);
  });

  testWidgets('US-133: questions for practice are easy or medium, and the library is not asked', (
    tester,
  ) async {
    await open(tester);
    await choose(tester, 'Difficulty', 'Hard');
    await type(tester, 'Subject (optional)', 'Physics');
    await tapOn(tester, find.text('For practice only'));
    expect(find.text('Hard'), findsNothing);
    await tapOn(tester, find.text('Split by difficulty'));
    expect(find.text('Hard (%)'), findsNothing);
    await generate(tester);
    final body = app.api.bodyOf(_generate);
    expect(body['for_practice'], true);
    expect(body['difficulty'], 'medium');
    expect(body['difficulty_split'], {'easy': 50, 'medium': 50, 'hard': 0});
  });

  testWidgets('pages of the syllabus, up to the limit', (tester) async {
    await open(tester);
    await choose(tester, 'Course (optional)', 'CS301');
    await tapOn(tester, find.widgetWithText(InputDecorator, 'Syllabus (optional)'));
    expect(find.text('Scan'), findsNothing); // nothing to read in it
    await tapOn(tester, find.text('Long book'));
    await generate(tester);
    expect(find.text('Tick the pages or sections to generate from'), findsOneWidget);
    await tapOn(tester, find.text('0 chosen'));
    for (var i = 1; i <= 3; i++) {
      await tapOn(tester, find.textContaining('Page $i'));
    }
    const tooLong = 'Choose pages or sections that add up to 12,000 characters or less';
    expect(find.text(tooLong), findsOneWidget);
    await tapOn(tester, find.text('Selected: 15,000 of 12,000 characters'));
    await generate(tester);
    expect(find.text(tooLong), findsOneWidget);
    await tapOn(tester, find.text('3 chosen'));
    await tapOn(tester, find.textContaining('Page 2'));
    await tapOn(tester, find.text('Selected: 10,000 of 12,000 characters'));
    await generate(tester);
    expect(app.api.bodyOf(_generate)['document_id'], 5);
    expect(app.api.bodyOf(_generate)['section_ids'], [51, 53]);
  });

  testWidgets('US-136: whole chapters, up to 200 questions', (tester) async {
    await open(tester);
    await choose(tester, 'Course (optional)', 'CS301');
    await tapOn(tester, find.text('Make questions from whole chapters'));
    expect(find.text('Syllabus (optional)'), findsNothing);
    expect(find.widgetWithText(CheckboxListTile, 'Scan'), findsNothing); // nothing to read in it
    expect(find.widgetWithText(TextField, '100'), findsOneWidget);
    await generate(tester);
    expect(find.text('Tick at least one chapter'), findsOneWidget);
    await tapOn(tester, find.widgetWithText(CheckboxListTile, 'Long book'));
    await type(tester, 'Count', '201');
    await generate(tester);
    expect(find.text('Count: enter a whole number from 1 to 200'), findsOneWidget);
    await type(tester, 'Count', '200');
    await generate(tester);
    final body = app.api.bodyOf(_generate);
    expect(body['document_ids'], [5]);
    expect(body['count'], 200);
    expect(body.containsKey('document_id'), isFalse);
  });

  testWidgets('US-136: the limit is 50 again without whole chapters', (tester) async {
    await open(tester);
    await choose(tester, 'Course (optional)', 'CS301');
    await tapOn(tester, find.text('Make questions from whole chapters'));
    await tapOn(tester, find.text('Make questions from whole chapters'));
    await generate(tester);
    expect(app.api.bodyOf(_generate)['count'], 50);
    expect(app.api.bodyOf(_generate).containsKey('document_ids'), isFalse);
  });

  testWidgets('US-136: parts of a chapter, and the rest after a failed part', (tester) async {
    await open(tester, page: '/staff');
    const parts = {'requested_count': 100, 'parts_total': 5};
    var row = job(status: 'running', stored: 40, more: {...parts, 'parts_done': 2, 'done_count': 45});
    app.api
      ..on[_jobs] = ((_) => (200, [row]))
      ..on['POST $base/ai/jobs/31/retry'] = ((_) =>
          (202, row = job(id: 32, status: 'pending', stored: 0, more: {...parts, 'parts_done': 3})));
    await app.go(tester, '/staff/ai/jobs');
    expect(find.textContaining('2 of 5 parts done'), findsOneWidget);
    await tapOn(tester, find.text('Cancel request'));
    expect(find.textContaining('Questions of finished parts are kept.'), findsOneWidget);
    await tapOn(tester, find.text('Cancel').last);
    row = job(
      stored: 60,
      error: 'Part 4 of 5 could not be made',
      more: {...parts, 'parts_done': 3, 'partial': true, 'can_retry': true},
    );
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.textContaining('60 of 100 stored'), findsOneWidget);
    expect(find.text('Part 4 of 5 could not be made'), findsOneWidget);
    await tapOn(tester, find.text('Make the rest'));
    expect(find.text('Waiting'), findsOneWidget);
  });

  testWidgets('the shared library is used first, and only the rest is made', (tester) async {
    await open(tester);
    app.api.on['POST $base/library/matches'] = (_) => (
      200,
      {
        'available': 2,
        'already_adopted': 1,
        'ai_needed': 3,
        'questions': [
          {'version_id': 71, 'text': r'What is $x$?'},
          {'version_id': 72, 'text': 'What is y?'},
        ],
      },
    );
    app.api.on['POST $base/library/adopt'] = (_) => (200, {'adopted': 2, 'already_adopted': 0});
    await type(tester, 'Subject (optional)', 'Operating Systems');
    await tapOn(tester, find.text('Check library & generate'));
    expect(app.api.to(_generate), isEmpty);
    expect(find.text('Use 2 from the library and generate only 3 with AI.'), findsOneWidget);
    await tapOn(tester, find.text('Use 2 + generate 3'));
    expect(app.api.bodyOf('POST $base/library/adopt'), {
      'version_ids': [71, 72],
    });
    expect(app.api.bodyOf(_generate)['count'], 3);
    expect(find.text('Your requests'), findsOneWidget);
  });

  testWidgets('budget: a warning, and a refusal with nothing made', (tester) async {
    await open(tester, page: '/staff');
    app.api.on['GET $base/ai/budget'] = (_) => (200, budget(warning: true));
    await app.go(tester, '/staff/ai');
    expect(find.textContaining("80% of this month's AI budget is used."), findsOneWidget);
    expect(find.textContaining('₹850.00 of ₹1000.00 spent (85%'), findsOneWidget);
    const message = "Your college's AI budget for this month is used up. Ask your College Admin.";
    app.api.on[_generate] = (_) => (403, {'detail': message});
    await type(tester, 'Instructions (optional)', 'Keep me');
    await generate(tester);
    expect(find.text(message), findsOneWidget);
    // The entries are still there and the next try is a new request.
    await scrollTo(tester, find.text('Keep me'));
    final first = app.api.bodyOf(_generate)['idempotency_key'];
    await generate(tester);
    expect(app.api.bodyOf(_generate)['idempotency_key'], isNot(first));
  });

  testWidgets('no warning for a college with its own key', (tester) async {
    await open(tester, page: '/staff');
    app.api.on['GET $base/ai/budget'] = (_) => (200, budget(warning: true, own: true));
    app.api.on['GET /ai/status'] = (_) =>
        (200, {'provider': 'mock', 'model': 'mock', 'configured': true, 'source': 'server'});
    await app.go(tester, '/staff/ai');
    expect(find.textContaining('80% of this'), findsNothing);
    expect(find.textContaining('Demo mode'), findsOneWidget);
  });

  testWidgets('a lost connection: the same request is asked for again, not a second one', (tester) async {
    await open(tester);
    app.api.offline = true;
    await generate(tester);
    expect(find.text(tr('app.aiLost')), findsOneWidget);
    final key = app.api.bodyOf(_generate)['idempotency_key'];
    // The phone closes the app; afterwards it asks by itself.
    final kept = {...app.data.saved};
    await tester.pumpWidget(const SizedBox());
    await open(tester, kept: kept, page: '/staff');
    app.container(tester).read(routerProvider).go('/staff/ai');
    await tester.pumpAndSettle();
    expect(app.api.bodyOf(_generate)['idempotency_key'], key);
    expect(app.api.to(_generate), hasLength(1));
    expect(find.text('Physics · 5 questions'), findsOneWidget);
    expect(jsonEncode(app.data.saved), isNot(contains('$key')));
  });

  testWidgets('the list follows the work and stops asking at the end', (tester) async {
    await open(tester, page: '/staff');
    var rows = [
      job(id: 1, status: 'pending', stored: 0, more: {'ahead': 2}),
      job(id: 2, status: 'running', stored: 0, more: {'done_count': 3}),
    ];
    app.api.on[_jobs] = (_) => (200, rows);
    await app.go(tester, '/staff/ai/jobs');
    expect(find.text('Waiting'), findsOneWidget);
    expect(find.textContaining('2 requests ahead of yours'), findsOneWidget);
    expect(find.textContaining('3 of 5'), findsOneWidget);
    rows = [
      job(id: 1, status: 'failed', stored: 0, error: 'The provider refused the key'),
      job(id: 2, stored: 3, error: 'Some parts could not be generated', more: {'partial': true}),
    ];
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
    expect(find.text('Failed'), findsOneWidget);
    expect(find.text('The provider refused the key'), findsOneWidget);
    expect(find.text('Partly ready'), findsOneWidget);
    final asked = app.api.to(_jobs).length;
    await tester.pump(const Duration(seconds: 20));
    expect(app.api.to(_jobs), hasLength(asked));
  });

  testWidgets('cancel after a question, and try again', (tester) async {
    await open(tester, page: '/staff');
    var row = job(status: 'running', stored: 0);
    app.api
      ..on[_jobs] = ((_) => (200, [row]))
      ..on['POST $base/ai/jobs/31/cancel'] = ((_) => (200, row = job(status: 'cancelled', stored: 0)))
      ..on['POST $base/ai/jobs/31/retry'] = ((_) => (202, row = job(id: 32, status: 'pending', stored: 0)));
    await app.go(tester, '/staff/ai/jobs');
    await tapOn(tester, find.text('Cancel request'));
    expect(find.textContaining('What the AI has already used is still charged.'), findsOneWidget);
    await tapOn(tester, find.text('Yes, cancel it'));
    expect(find.text('Cancelled'), findsOneWidget);
    await tapOn(tester, find.text('Try again'));
    expect(find.text('Waiting'), findsOneWidget);
    expect(find.textContaining('next in line'), findsOneWidget);
  });
}
