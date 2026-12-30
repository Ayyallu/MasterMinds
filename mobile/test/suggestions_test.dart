// US-116 to US-118 and US-121: suggestions about MasterMinds.
import 'package:flutter_test/flutter_test.dart';
import 'package:material_ui/material_ui.dart';

import 'platform_support.dart';
import 'staff_support.dart';

const _path = '$base/suggestions';

Map<String, Object?> idea(int id, {String status = 'new', Map<String, Object?> more = const {}}) => {
  'id': id,
  'kind': 'feature',
  'area': 'results',
  'title': 'Export to Excel $id',
  'text': 'We copy the marks by hand.',
  'status': status,
  'answer': null,
  'created_at': '2026-12-30T04:30:00Z',
  ...more,
};

void main() {
  testWidgets('faculty: send one, withdraw one', (tester) async {
    final app = staffApp('teacher');
    var rows = [
      idea(1, more: {'mine': true, 'can_withdraw': true}),
      idea(2, status: 'planned', more: {'mine': true, 'can_withdraw': false, 'answer': 'In spring.'}),
    ];
    app.api
      ..on['GET $_path'] = ((_) => (200, rows))
      ..on['POST $_path'] = ((_) => (201, idea(3)))
      ..on['DELETE $_path/1'] = ((_) {
        rows = [rows.last];
        return (204, null);
      });
    await app.start(tester);
    await tapOn(tester, find.byIcon(Icons.menu));
    await tapOn(tester, find.text('Suggestions'));
    expect(find.text('My suggestions'), findsOneWidget);
    expect(find.text('In spring.'), findsOneWidget);

    await tapOn(tester, find.text('New suggestion'));
    await tapOn(tester, find.text('Send'));
    expect(find.text('Enter a title of 3 to 120 characters'), findsOneWidget);
    await type(tester, 'Title', 'Bigger timer');
    await type(tester, 'Description', 'Too short');
    await tapOn(tester, find.text('Send'));
    expect(find.text('Describe your suggestion in 10 to 2000 characters'), findsOneWidget);
    expect(app.api.to('POST $_path'), isEmpty);
    await type(tester, 'Description', 'The timer is hard to read.');
    // A lost connection keeps the entries, and the same key is sent again.
    app.api.offline = true;
    await tapOn(tester, find.text('Send'));
    app.api.offline = false;
    final key = app.api.bodyOf('POST $_path')['client_id'];
    await tapOn(tester, find.text('Send'));
    expect(app.api.bodyOf('POST $_path'), {
      'client_id': key,
      'kind': 'feature',
      'area': null,
      'title': 'Bigger timer',
      'text': 'The timer is hard to read.',
    });
    expect(find.text('Thank you. Your suggestion was sent.'), findsOneWidget);

    await tapOn(tester, find.text('Withdraw'));
    await tapOn(tester, find.widgetWithText(FilledButton, 'Withdraw'));
    expect(find.text('Export to Excel 1'), findsNothing);
  });

  testWidgets('voting for a shared idea', (tester) async {
    final app = staffApp('institution_admin');
    var voted = false;
    app.api
      ..on['GET $_path'] = ((_) => (200, <Object>[]))
      ..on['GET $_path/shared'] = ((_) => (
        200,
        [
          idea(5, status: 'planned', more: {'votes': voted ? 4 : 3, 'voted': voted, 'open': true}),
          idea(6, status: 'done', more: {'votes': 9, 'voted': false, 'open': false}),
        ],
      ))
      ..on['PUT $_path/shared/5/vote'] = ((_) {
        voted = !voted;
        return (200, <String, Object?>{});
      });
    await app.start(tester);
    await app.go(tester, '/staff/suggestions');
    expect(find.text('No suggestions yet'), findsOneWidget);
    await tapOn(tester, find.text('Ideas from all colleges'));
    expect(find.text('3 votes'), findsOneWidget);
    await tapOn(tester, find.text('Vote for this')); // only the open one
    expect(app.api.bodyOf('PUT $_path/shared/5/vote'), {'voted': true});
    expect(find.text('4 votes'), findsOneWidget);
    expect(find.text('You voted'), findsOneWidget);
  });

  testWidgets('the Super Admin answers, shares and deletes', (tester) async {
    final app = platformApp();
    const all = 'GET /admin/suggestions';
    app.api
      ..on[all] = ((_) => (
        200,
        {
          'items': [
            idea(
              1,
              more: {
                'institution_name': 'ABC College',
                'author_name': 'Rao Kumar',
                'votes': 0,
                'colleges': 0,
              },
            ),
          ],
          'total': 21,
          'page': 1,
          'pages': 2,
          'new': 1,
        },
      ))
      ..on['PUT /admin/suggestions/1'] = ((_) => (200, <String, Object?>{}))
      ..on['PUT /admin/suggestions/1/share'] = ((_) => (200, <String, Object?>{}))
      ..on['DELETE /admin/suggestions/1'] = ((_) => (204, null));
    await app.start(tester);
    await tapOn(tester, find.byIcon(Icons.menu));
    await tapOn(tester, find.text('Suggestions'));
    expect(find.textContaining('ABC College'), findsOneWidget);
    expect(find.text('21 suggestions, 1 new in all'), findsOneWidget);
    await choose(tester, 'Status', 'New');
    expect(app.api.to(all).last.url.queryParameters, {'status': 'new', 'sort': 'newest', 'page': '1'});

    await tapOn(tester, find.text('Decide and answer'));
    await tapOn(tester, find.widgetWithText(InputDecorator, 'Status').last);
    await tapOn(tester, find.text('Not planned'));
    await tapOn(tester, find.text('Save'));
    expect(find.text('Write a short reason for the college'), findsOneWidget);
    await type(tester, 'Answer', 'The CSV export does this.');
    await tapOn(tester, find.text('Save'));
    expect(app.api.bodyOf('PUT /admin/suggestions/1'), {
      'status': 'not_planned',
      'answer': 'The CSV export does this.',
      'note': '',
    });

    await more(tester, 'Share with all colleges');
    expect(find.textContaining('Remove names of people and colleges'), findsOneWidget);
    await type(tester, 'Title', 'Excel export');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Share with all colleges'));
    expect(app.api.bodyOf('PUT /admin/suggestions/1/share')['title'], 'Excel export');

    await more(tester, 'Delete');
    await tapOn(tester, find.widgetWithText(FilledButton, 'Delete'));
    expect(app.api.to('DELETE /admin/suggestions/1'), hasLength(1));

    await tester.pump(const Duration(seconds: 6)); // the message at the bottom
    await tester.pumpAndSettle();
    await tapOn(tester, find.text('Next'));
    expect(app.api.to(all).last.url.queryParameters['page'], '2');
  });
}
