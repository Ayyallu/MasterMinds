// US-96: what a College Admin sets for the college.
import 'dart:convert';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/strings.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

const _withChat = {
  'colleges': [
    {'id': 1, 'code': 'ABC', 'name': 'ABC College', 'chat_available': true},
  ],
};

void main() {
  Future<TestApp> open(
    WidgetTester tester,
    String page, {
    Map<String, Object?> me = const {},
    void Function(FakeApi)? set,
  }) async {
    final app = staffApp('institution_admin', me: me);
    set?.call(app.api);
    await app.start(tester);
    await app.go(tester, page);
    return app;
  }

  Finder inDialog(String text) => find.descendant(of: find.byType(AlertDialog), matching: find.text(text));
  Future<void> more(WidgetTester tester, String item) async {
    await tapOn(tester, find.byTooltip('More actions').first);
    await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
  }

  testWidgets('the chatbot is only in the settings where it is allowed', (tester) async {
    await open(tester, '/staff/college');
    expect(find.text('Languages'), findsOneWidget);
    expect(find.text('Chatbot'), findsNothing);
    await tester.pumpWidget(const SizedBox());
    await open(tester, '/staff/college', me: _withChat);
    expect(find.text('Chatbot'), findsOneWidget);
  });

  testWidgets('languages: the default one stays on and the screen follows', (tester) async {
    final app = await open(
      tester,
      '/staff/college/languages',
      set: (api) => api.on['PUT $base/languages'] = (_) => (200, <String, Object?>{}),
    );
    CheckboxListTile tile(String name) => tester.widget(find.widgetWithText(CheckboxListTile, name));
    expect(tile('English').onChanged, isNull);
    expect(tile('اردو').value, isTrue);
    await tapOn(tester, find.widgetWithText(CheckboxListTile, 'हिन्दी'));
    await choose(tester, 'Default language', 'हिन्दी');
    await tapOn(tester, find.widgetWithText(CheckboxListTile, 'English'));
    await tapOn(tester, find.text('Save languages'));
    expect(app.api.bodyOf('PUT $base/languages'), {
      'enabled_languages': ['hi', 'ur'],
      'default_language': 'hi',
    });
    // English is off now, so this phone shows the default.
    expect(currentLanguage, 'hi');
    currentLanguage = 'en';
  });

  Map<String, Object?> chat({bool enabled = false, String? paused}) => {
    'available': true,
    'enabled': enabled,
    'courses': [
      {'id': 1, 'code': 'CS301', 'name': 'Operating Systems', 'documents': 2},
    ],
    'limits': {'daily_limit': 20, 'budget_percent': 30, 'monthly_questions': 2000},
    'month': {
      'own_key': false,
      'questions': 12,
      'spent_inr': '4.20',
      'share_inr': '300.00',
      'paused': paused,
    },
  };
  Map<String, Object?> documents({String? published}) => {
    'max_bytes': 10 * 1024 * 1024,
    'documents': [
      {
        'id': 3,
        'title': 'Exam rules',
        'filename': 'rules.pdf',
        'text_status': 'ready',
        'published_at': published,
      },
    ],
  };

  testWidgets('the chatbot is turned on, limited, and given a document', (tester) async {
    final app = await open(
      tester,
      '/staff/college/chatbot',
      me: _withChat,
      set: (api) => api
        ..on['GET $base/chat/settings'] = ((_) => (200, chat(paused: 'no_price')))
        ..on['GET $base/chat/documents'] = ((_) => (200, documents()))
        ..on['PUT $base/chat/settings'] = ((_) {
          api.on['GET $base/chat/settings'] = (_) => (200, chat(enabled: true));
          return (200, chat(enabled: true));
        })
        ..on['PUT $base/chat/limits'] = ((_) => (200, chat(enabled: true)))
        ..on['PUT $base/chat/documents/3'] = ((_) {
          api.on['GET $base/chat/documents'] = (_) => (200, documents(published: '2026-12-27T10:00:00Z'));
          return (200, <String, Object?>{});
        }),
    );
    expect(find.textContaining('has not set a price'), findsOneWidget);
    expect(find.textContaining('₹4.20 of ₹300.00 used, 12 questions'), findsOneWidget);
    await tapOn(tester, find.text('Turn on'));
    expect(app.api.to('PUT $base/chat/settings'), isEmpty);
    await tapOn(tester, inDialog('Turn on'));
    expect(app.api.bodyOf('PUT $base/chat/settings'), {'enabled': true});
    expect(find.text('Turn off'), findsOneWidget);

    await tapOn(tester, find.text('Edit'));
    await type(tester, 'Questions per student per day', '500');
    await tapOn(tester, inDialog('Save limits'));
    expect(
      inDialog(tr('app.numberBetween', {'field': 'Questions per student per day', 'min': '1', 'max': '200'})),
      findsOneWidget,
    );
    await type(tester, 'Questions per student per day', '10');
    await tapOn(tester, inDialog('Save limits'));
    expect(app.api.bodyOf('PUT $base/chat/limits'), {
      'daily_limit': 10,
      'budget_percent': 30,
      'monthly_questions': 2000,
    });

    await scrollTo(tester, find.text('Exam rules'));
    expect(find.text('Try the chatbot'), findsNothing);
    await more(tester, 'Publish');
    await tapOn(tester, find.textContaining('This file has no exam questions'));
    await tapOn(tester, inDialog('Publish'));
    expect(app.api.bodyOf('PUT $base/chat/documents/3'), {'published': true, 'no_exam_questions': true});
    await scrollTo(tester, find.text('Try the chatbot'));
  });

  Map<String, Object?> keys({bool saved = false, bool allowed = true}) => {
    'can_save': true,
    'allowed': allowed,
    'chat_available': true,
    'active': {
      'provider': saved ? 'claude' : 'mock',
      'model': 'model-a',
      'configured': true,
      'source': saved ? 'college' : 'platform',
    },
    'keys': [
      {
        'provider': 'claude',
        'label': 'Claude',
        'default_model': 'model-a',
        'saved': saved,
        'last4': saved ? 'wxyz' : null,
        'model': saved ? 'model-b' : null,
        'chat_model': null,
        'in_use': saved,
        'test_ok': null,
      },
    ],
  };

  testWidgets('an AI key is saved, tested and never kept', (tester) async {
    const secret = 'synthetic-key-wxyz';
    final app = await open(
      tester,
      '/staff/college/ai-keys',
      set: (api) => api
        ..on['GET $base/ai/keys'] = ((_) => (200, keys()))
        ..on['POST $base/ai/keys/claude/models'] = ((_) => (
          200,
          {
            'models': ['model-a', 'model-b'],
          },
        ))
        ..on['PUT $base/ai/keys/claude'] = ((_) {
          api.on['GET $base/ai/keys'] = (_) => (200, keys(saved: true));
          return (200, <String, Object?>{});
        })
        ..on['POST $base/ai/keys/claude/test'] = ((_) =>
            (200, {'ok': false, 'message': 'The key was refused'})),
    );
    expect(find.text('Demo mode (placeholder questions)'), findsOneWidget);
    await tapOn(tester, find.text('Add key'));
    await tapOn(tester, inDialog('Save and test'));
    expect(find.text('Enter an API key'), findsOneWidget);
    await type(tester, 'API key', secret);
    final field = tester.widget<TextField>(find.widgetWithText(TextField, 'API key'));
    expect((field.obscureText, field.autofillHints, field.enableSuggestions), (true, null, false));
    await tapOn(tester, find.byTooltip('Load models').first);
    expect(app.api.bodyOf('POST $base/ai/keys/claude/models'), {'api_key': secret});
    await tapOn(tester, find.text('model-b'));
    await tapOn(tester, inDialog('Save and test'));
    expect(app.api.bodyOf('PUT $base/ai/keys/claude'), {
      'api_key': secret,
      'model': 'model-b',
      'in_use': true,
      'chat_model': '',
      'scan_model': '',
    });
    expect(find.text('Claude test failed: The key was refused'), findsOneWidget);
    expect(find.text('Ends in wxyz'), findsOneWidget);
    expect(find.textContaining(secret), findsNothing);
    expect(app.data.saved.values.join(), isNot(contains(secret)));
  });

  testWidgets('own AI keys that the Super Admin turned off', (tester) async {
    await open(
      tester,
      '/staff/college/ai-keys',
      set: (api) => api.on['GET $base/ai/keys'] = (_) => (200, keys(saved: true, allowed: false)),
    );
    expect(find.textContaining('has turned off own AI keys'), findsOneWidget);
    expect(find.text('Test'), findsNothing);
    await tapOn(tester, find.byTooltip('More actions'));
    expect(find.text('Edit'), findsNothing);
    expect(find.text('Remove'), findsOneWidget);
  });

  testWidgets('AI usage by person, course and chatbot in one of 6 months', (tester) async {
    Map<String, Object?> part(String name, {String? code, int? jobs}) => {
      'name': name,
      'code': ?code,
      'job_count': ?jobs,
      'questions': 30,
      'spent_inr': '12.50',
    };
    final app = await open(
      tester,
      '/staff/college/ai-usage',
      set: (api) => api.on['GET $base/ai/usage'] = (r) => (
        200,
        {
          'month': '${r.url.queryParameters['month'] ?? '2026-12'}-01',
          'current': {
            'month': '2026-12-01',
            'topup_inr': '100.00',
            'effective_budget_inr': '1100.00',
            'spent_inr': '900.00',
            'reserved_inr': '0.00',
            'percent_used': 81.8,
            'warning': true,
            'used_up': false,
          },
          'history': [
            for (final m in ['2026-11-01', '2026-12-01'])
              {'month': m, 'spent_inr': '900.00', 'topup_inr': '0.00', 'job_count': 9, 'chat_inr': '4.20'},
          ],
          'by_faculty': [part('Test Teacher', jobs: 3)],
          'by_course': [part('Operating Systems', code: 'CS301', jobs: 3)],
          'unpriced_jobs': 0,
          'chatbot': {
            'questions': 30,
            'spent_inr': '12.50',
            'by_course': [part('Operating Systems', code: 'CS301')],
          },
        },
      ),
    );
    expect(find.textContaining('81.8% of budget'), findsOneWidget);
    expect(find.textContaining('₹100.00'), findsOneWidget);
    await scrollTo(tester, find.text('Test Teacher'));
    await tester.drag(find.byType(ListView), const Offset(0, 200));
    await tester.pumpAndSettle();
    await choose(tester, 'Month', 'November 2026');
    expect(app.api.to('GET $base/ai/usage').last.url.query, 'month=2026-11');
    await scrollTo(tester, find.textContaining('All courses: ₹12.50'));
  });

  testWidgets('the audit log is filtered, in the time of the college, and shared', (tester) async {
    final app = await open(
      tester,
      '/staff/college/audit',
      set: (api) => api
        ..on['GET $base/audit-events/filters'] = ((_) => (
          200,
          {
            'actions': ['exam.approved', 'exam.rejected', 'score.corrected'],
            'actors': [
              {'id': 7, 'full_name': 'Test Teacher', 'email': null},
            ],
          },
        ))
        ..on['GET $base/audit-events.csv'] = ((_) => (200, Uint8List.fromList(utf8.encode('time,action'))))
        ..on['GET $base/audit-events'] = ((_) => (
          200,
          {
            'items': [
              {
                'id': 1,
                'created_at': '2026-12-26T20:00:00+00:00',
                'time_zone': 'Asia/Kolkata',
                'event_type': 'exam.rejected',
                'actor_user_id': 7,
                'actor_name': 'Test Teacher',
                'target': 'exam:3',
                'reason': 'Too long',
                'detail': {'reason': 'Too long', 'new_status': 'draft'},
              },
              {
                'id': 2,
                'created_at': '2026-12-26T20:00:00+00:00',
                'time_zone': 'Asia/Kolkata',
                'event_type': 'exam.closed',
                'actor_user_id': null,
              },
            ],
            'total': 60,
            'page': 1,
            'page_size': 50,
            'time_zone': 'Asia/Kolkata',
          },
        )),
    );
    Map<String, String> last() => app.api.to('GET $base/audit-events').last.url.queryParameters;
    expect(last()['date_from'], matches(RegExp(r'^\d{4}-\d\d-\d\d$')));
    await scrollTo(tester, find.text('Exam rejected'));
    // 20:00 UTC is the next day in India.
    expect(find.textContaining('Dec 27'), findsWidgets);
    expect(find.text('new status: draft'), findsOneWidget);
    await scrollTo(tester, find.text('System'));
    await tester.drag(find.byType(ListView), const Offset(0, 3000));
    await tester.pumpAndSettle();
    await choose(tester, 'Action', 'All exam events');
    await choose(tester, 'By', 'Test Teacher');
    await tapOn(tester, find.text('Any time'));
    expect(last(), {'action': 'exam.', 'actor_user_id': '7', 'page': '1'});
    await tapOn(tester, find.byTooltip('Export CSV'));
    expect(app.api.to('GET $base/audit-events.csv').single.url.queryParameters, {
      'action': 'exam.',
      'actor_user_id': '7',
    });
    expect(app.files.shared.single.name, 'audit-log.csv');
    await scrollTo(tester, find.byTooltip('Next'));
    await tapOn(tester, find.byTooltip('Next'));
    expect(last()['page'], '2');
  });
}
