// US-71: students of more than one college.
import 'dart:async';
import 'dart:convert';

import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:masterminds_app/features/student/college_title.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

const _abc = {'id': 1, 'code': 'ABC', 'name': 'ABC College'};
const _xyz = {'id': 2, 'code': 'XYZ', 'name': 'XYZ College'};
const _switch = 'PUT /auth/me/college';

Map<String, Object?> _me({
  List<Object> colleges = const [_abc, _xyz],
  List<String> inXyz = const ['student'],
  int? last = 1,
}) => {
  'colleges': colleges,
  'roles_by_institution': {
    '1': ['student'],
    '2': inXyz,
  },
  'last_institution_id': last,
};

Map<String, Object?> _exam(int id, int college, String title) => {
  'id': id,
  'institution_id': college,
  'title': title,
  'course_code': 'CS301',
  'course_name': 'Operating Systems',
  'exam_type': 'CIA-1',
  'status': 'scheduled',
  'start_at': '2026-12-28T04:30:00Z',
  'end_at': '2026-12-28T10:30:00Z',
  'duration_minutes': 60,
  'attempt_limit': 1,
  'results_published': false,
  'can_start': false,
  'attempts': <Object>[],
};

TestApp _app(Map<String, Object?> me) {
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  final api = app.api..student(me: me);
  api.on['GET /public/colleges/XYZ'] = (_) => (200, {..._xyz, 'city': 'Pune', 'has_logo': false});
  api.on['GET /student/exams'] = (_) => (200, [_exam(1, 1, 'ABC test'), _exam(2, 2, 'XYZ test')]);
  final before = api.on['GET /auth/me']!;
  api.on[_switch] = (r) {
    final id = (jsonDecode(r.body) as Map)['institution_id'];
    final (_, body) = before(r);
    final after = {...body! as Map<String, Object?>, 'last_institution_id': id};
    api.on['GET /auth/me'] = (_) => (200, after);
    return (200, after);
  };
  return app;
}

Future<void> _choose(WidgetTester tester, String college) async {
  await tester.tap(find.byTooltip('Switch college'));
  await tester.pumpAndSettle();
  await tester.tap(find.text(college).last);
  await tester.pumpAndSettle();
}

void main() {
  testWidgets('switching opens the other college and saves the choice', (tester) async {
    final app = _app(_me());
    await app.start(tester);
    expect(find.text('ABC test'), findsOneWidget);
    expect(find.text('XYZ test'), findsNothing);

    await _choose(tester, 'XYZ College (XYZ)');
    expect(jsonDecode(app.api.to(_switch).single.body), {'institution_id': 2});
    expect(find.text('XYZ College'), findsOneWidget);
    expect(find.text('XYZ test'), findsOneWidget);
    expect(find.text('ABC test'), findsNothing);
  });

  testWidgets('the chosen college is open the next time, also offline', (tester) async {
    final app = _app(_me());
    await app.start(tester);
    await _choose(tester, 'XYZ College (XYZ)');

    await tester.pumpWidget(const SizedBox());
    await app.start(tester);
    expect(find.text('XYZ test'), findsOneWidget);

    app.api.offline = true;
    await tester.pumpWidget(const SizedBox());
    await app.start(tester);
    expect(find.text('XYZ test'), findsOneWidget);
    expect(find.text('ABC test'), findsNothing);
  });

  testWidgets('one college: no switcher', (tester) async {
    await _app(_me(colleges: [_abc])).start(tester);
    expect(find.text('ABC College'), findsOneWidget);
    expect(find.byTooltip('Switch college'), findsNothing);
  });

  testWidgets('a college where they are faculty is not offered, and never opened', (tester) async {
    await _app(_me(inXyz: ['teacher'], last: 2)).start(tester);
    expect(find.text('ABC test'), findsOneWidget);
    expect(find.byTooltip('Switch college'), findsNothing);
  });

  testWidgets('membership ended: the college goes from the list', (tester) async {
    final app = _app(_me());
    await app.start(tester);
    app.api.student(me: _me(colleges: [_abc], last: null));
    app.api.on[_switch] = (_) => (403, {'detail': 'You are not a member of this college'});
    await _choose(tester, 'XYZ College (XYZ)');
    expect(find.text('You are not a member of this college'), findsOneWidget);
    expect(find.text('ABC College'), findsOneWidget);
    expect(find.byTooltip('Switch college'), findsNothing);
  });

  testWidgets('without a connection nothing changes', (tester) async {
    final app = _app(_me());
    await app.start(tester);
    app.api.offline = true;
    await _choose(tester, 'XYZ College (XYZ)');
    expect(find.byType(SnackBar), findsOneWidget);
    expect(find.text('ABC College'), findsOneWidget);
    expect(find.byType(CollegeTitle), findsOneWidget);
  });

  test('a list that arrives after the switch is not the other college\'s', () async {
    final store = MemoryUser();
    final me = Me.fromJson({'id': 7, 'full_name': 'Asha Rao', ..._me()});
    await store.openFor(me, 'XYZ');
    await store.saveExams((userId: 7, collegeId: 1), const [], DateTime(2026));
    expect(store.savedExams((userId: 7, collegeId: 2)), isNull);
    unawaited(store.delete());
  });

  testWidgets('fits a small phone with large text', (tester) async {
    tester.view.physicalSize = const Size(360, 740);
    tester.view.devicePixelRatio = 1;
    tester.platformDispatcher.textScaleFactorTestValue = 2;
    addTearDown(tester.view.reset);
    addTearDown(tester.platformDispatcher.clearTextScaleFactorTestValue);
    await _app(_me()).start(tester);
    await _choose(tester, 'XYZ College (XYZ)');
    expect(tester.takeException(), isNull);
  });
}
