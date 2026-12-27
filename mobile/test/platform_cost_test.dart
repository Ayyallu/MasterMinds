// US-100: the Super Admin controls AI cost and reads reports.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:material_ui/material_ui.dart';

import 'platform_support.dart';
import 'staff_support.dart';
import 'support.dart';

const _ai = '/admin/ai';

Map<String, Object?> _budget({String spent = '850.00'}) => {
  'institution_id': 1,
  'name': 'ABC College',
  'code': 'ABC',
  'status': 'active',
  'time_zone': 'Asia/Kolkata',
  'monthly_budget_inr': '1000.00',
  'topup_inr': '0.00',
  'effective_budget_inr': '1000.00',
  'uses_default': true,
  'month': '2026-12-01',
  'spent_inr': spent,
  'reserved_inr': '0.00',
  'job_count': 4,
};

void main() {
  Future<TestApp> budgets(WidgetTester tester, {bool priced = true}) async {
    final app = platformApp();
    app.api
      ..on['GET $_ai/budgets'] = ((_) => (
        200,
        {
          'default_college_budget_inr': '1000.00',
          'active_provider': 'nvidia',
          'active_model': 'test/model',
          'active_model_priced': priced,
          'colleges': [_budget()],
        },
      ))
      ..on['GET $_ai/prices'] = ((_) => (
        200,
        [
          if (priced)
            {
              'id': 3,
              'provider': 'nvidia',
              'model': 'test/model',
              'input_inr_per_million': '10.0000',
              'output_inr_per_million': '20.0000',
            },
        ],
      ));
    await app.start(tester);
    await app.go(tester, '/platform/ai-budgets');
    return app;
  }

  Finder button(String text) => find.widgetWithText(FilledButton, text);

  testWidgets('a budget changes and is loaded again', (tester) async {
    final app = await budgets(tester);
    app.api.on['PUT $_ai/budgets/1'] = (_) => (200, _budget());
    await scrollTo(tester, find.text('ABC College (ABC)'));
    expect(find.textContaining('₹850.00 · 85% of ₹1000.00'), findsOneWidget);
    await tapOn(tester, find.byTooltip('More actions').last);
    await tapOn(tester, find.text('Edit budget').last);
    await type(tester, 'Monthly budget (₹)', '99999999');
    await tapOn(tester, button('Save'));
    expect(find.text('Enter a budget between 0 and 10000000 rupees'), findsOneWidget);
    await type(tester, 'Monthly budget (₹)', '2,500.50');
    await tapOn(tester, button('Save'));
    expect(app.api.bodyOf('PUT $_ai/budgets/1'), {'monthly_budget_inr': '2500.50'});
    expect(app.api.to('GET $_ai/budgets'), hasLength(2));
  });

  testWidgets('a top-up needs an amount and a reason', (tester) async {
    final app = await budgets(tester);
    app.api.on['POST $_ai/budgets/1/topups'] = (_) => (200, _budget());
    await scrollTo(tester, find.text('ABC College (ABC)'));
    await tapOn(tester, find.byTooltip('More actions').last);
    await tapOn(tester, find.text('Add top-up').last);
    await type(tester, 'Top-up amount (₹)', '0');
    await tapOn(tester, button('Add top-up'));
    expect(find.text('Enter a top-up between 0.01 and 10000000 rupees'), findsOneWidget);
    await type(tester, 'Top-up amount (₹)', '500');
    await tapOn(tester, button('Add top-up'));
    expect(app.api.to('POST $_ai/budgets/1/topups'), isEmpty);
    await type(tester, 'Reason', 'Exam month');
    await tapOn(tester, button('Add top-up'));
    expect(app.api.bodyOf('POST $_ai/budgets/1/topups'), {'amount_inr': '500', 'reason': 'Exam month'});
  });

  testWidgets('a model without a price gets one', (tester) async {
    final app = await budgets(tester, priced: false);
    app.api.on['POST $_ai/prices'] = (_) => (201, <String, Object?>{});
    expect(find.textContaining('nvidia / test/model has no price'), findsOneWidget);
    await scrollTo(tester, find.text('Add price'));
    await tapOn(tester, find.text('Add price'));
    await type(tester, 'Input (₹ per million tokens)', '10.5');
    await tapOn(tester, button('Save'));
    expect(find.textContaining('Enter a price between 0 and 1000000'), findsOneWidget);
    await type(tester, 'Output (₹ per million tokens)', '20');
    await tapOn(tester, button('Save'));
    expect(app.api.bodyOf('POST $_ai/prices'), {
      'provider': 'nvidia',
      'model': 'test/model',
      'input_inr_per_million': '10.5',
      'output_inr_per_million': '20',
    });
  });

  testWidgets('a price is removed after a yes', (tester) async {
    final app = await budgets(tester);
    app.api.on['DELETE $_ai/prices/3'] = (_) => (204, null);
    await scrollTo(tester, find.text('test/model'));
    await more(tester, 'Remove');
    expect(app.api.to('DELETE $_ai/prices/3'), isEmpty);
    await tapOn(tester, button('Remove'));
    expect(app.api.to('DELETE $_ai/prices/3'), hasLength(1));
  });

  testWidgets('usage shows every college and the global library, whose budget can be cleared', (
    tester,
  ) async {
    final app = platformApp();
    app.api
      ..on['GET $_ai/usage'] = ((_) => (
        200,
        {
          'colleges': [
            {..._budget(), 'percent_used': 85.0, 'above_80': true},
          ],
          'above_80': [1],
          'colleges_spent_inr': '850.00',
          'global_library': {
            'month': '2026-12-01',
            'budget_inr': '500.00',
            'spent_inr': '50.00',
            'job_count': 2,
            'unpriced_jobs': 0,
            'percent_used': 10.0,
          },
        },
      ))
      ..on['PUT $_ai/global-budget'] = ((_) => (200, {'global_monthly_budget_inr': null}));
    await app.start(tester);
    await app.go(tester, '/platform/ai-usage');
    expect(find.textContaining('10.0% of ₹500.00'), findsOneWidget);
    await tapOn(tester, find.text('Set platform budget'));
    await type(tester, 'Monthly budget (₹)', '');
    await tapOn(tester, button('Save'));
    expect(app.api.bodyOf('PUT $_ai/global-budget'), {'global_monthly_budget_inr': null});
    await scrollTo(tester, find.textContaining('85.0% of ₹1000.00'));
  });

  testWidgets('the platform key is tested and a college may lose its own key', (tester) async {
    final app = platformApp();
    app.api.on['GET $_ai/keys'] = (_) => (
      200,
      {
        'can_save': true,
        'active': {'source': 'platform', 'provider': 'nvidia', 'model': 'test/model'},
        'keys': [
          {
            'provider': 'nvidia',
            'label': 'NVIDIA',
            'default_model': 'test/model',
            'saved': true,
            'last4': '9xyz',
            'model': 'test/model',
            'in_use': true,
          },
        ],
        'colleges': [
          {
            'institution_id': 1,
            'name': 'ABC College',
            'code': 'ABC',
            'allowed': true,
            'provider': null,
            'model': null,
          },
        ],
      },
    );
    app.api.on['PUT $_ai/keys/colleges/1'] = (_) => (200, <String, Object?>{});
    await app.start(tester);
    await app.go(tester, '/platform/ai-keys');
    expect(find.textContaining('9xyz'), findsOneWidget);
    await scrollTo(tester, find.byType(Switch));
    await tapOn(tester, find.byType(Switch));
    expect(app.api.bodyOf('PUT $_ai/keys/colleges/1'), {'allowed': false});
  });

  testWidgets('the chatbot is made available to a college', (tester) async {
    final app = platformApp();
    app.api
      ..on['GET /admin/chat/colleges'] = ((_) => (
        200,
        {
          'server_on': true,
          'colleges': [
            {
              'institution_id': 1,
              'name': 'ABC College',
              'code': 'ABC',
              'allowed': false,
              'on_for_students': true,
              'documents': 2,
            },
          ],
        },
      ))
      ..on['PUT /admin/chat/colleges/1'] = ((_) => (200, <String, Object?>{}));
    await app.start(tester);
    await app.go(tester, '/platform/chatbot');
    expect(find.textContaining('let only staff try it'), findsOneWidget);
    expect(find.textContaining('For students: Off'), findsOneWidget);
    await tapOn(tester, find.byType(Switch));
    expect(app.api.bodyOf('PUT /admin/chat/colleges/1'), {'allowed': true});
  });

  testWidgets('a report of a college is read through the recorded way', (tester) async {
    final app = platformApp();
    app.api
      ..on['GET /institutions/1/exams'] = ((_) => (200, [examRow(9, 'Test exam', 'closed')]))
      ..on['GET /admin/institutions/1/exams/9/report'] = ((_) => (
        200,
        {
          'exam_title': 'Test exam',
          'exam_status': 'closed',
          'results_published': false,
          'held': true,
          'completed': 1,
          'expected': 1,
          'average_percentage': 80,
          'absentees': <Object>[],
          'rows': [
            {
              'attempt_id': 4,
              'attempt_no': 1,
              'student_name': 'Asha Test',
              'register_number': '25CS001',
              'status': 'submitted',
              'awarded_marks': 8,
              'total_marks': 10,
              'corrected': false,
            },
          ],
        },
      ));
    await app.start(tester);
    await app.go(tester, '/platform/reports');
    expect(find.textContaining('is recorded in its audit log'), findsOneWidget);
    await choose(tester, 'College', 'ABC College (ABC)');
    await tapOn(tester, find.text('Test exam'));
    await scrollTo(tester, find.text('Asha Test'));
    expect(app.api.to('GET /admin/institutions/1/exams/9/report'), hasLength(1));
    expect(app.api.to('GET /institutions/1/exams/9/report'), isEmpty);
  });

  testWidgets('the audit log is filtered by college', (tester) async {
    final app = platformApp();
    app.api
      ..on['GET /admin/audit-events'] = ((_) => (
        200,
        {'items': <Object>[], 'total': 0, 'page': 1, 'page_size': 50, 'pages': 1, 'time_zone': 'UTC'},
      ))
      ..on['GET /admin/audit-events/filters'] = ((_) => (200, {'actions': <Object>[], 'actors': <Object>[]}));
    await app.start(tester);
    await app.go(tester, '/platform/audit');
    expect(find.textContaining('Your own viewing and exports are recorded too'), findsOneWidget);
    await tapOn(tester, find.widgetWithText(PickField, 'All institutions'));
    await tapOn(tester, find.text('XYZ College').last);
    expect(app.api.to('GET /admin/audit-events').last.url.queryParameters['institution_id'], '2');
  });
}
