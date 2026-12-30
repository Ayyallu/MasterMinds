// Shared by the tests of the staff screens.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/core/dialogs.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'support.dart';

const base = '/institutions/1';
const abcMe = {'id': 1, 'code': 'ABC', 'name': 'ABC College'};
const xyzMe = {'id': 2, 'code': 'XYZ', 'name': 'XYZ College'};

Map<String, Object?> examRow(int id, String title, String status) => {
  'id': id,
  'title': title,
  'status': status,
  'offering_name': 'CS301 A',
  'exam_type': 'CIA-1',
  'start_at': '2026-12-28T04:30:00Z',
  'end_at': '2026-12-28T10:30:00Z',
};

Map<String, Object?> dashboard({bool admin = false, bool hod = false}) => {
  'role': admin ? 'admin' : 'faculty',
  'is_hod': hod,
  'exams_by_status': {'draft': 2, 'awaiting_approval': 2, 'scheduled': 1, 'live': 1},
  'live_exams': [examRow(1, 'Live test', 'live')],
  'upcoming_exams': [examRow(2, 'Next test', 'scheduled')],
  'awaiting_approval': [
    examRow(3, 'Waiting test', 'awaiting_approval'),
    examRow(4, 'Other department', 'awaiting_approval'),
  ],
  'to_decide': [
    if (admin || hod) examRow(3, 'Waiting test', 'awaiting_approval'),
    if (admin) examRow(4, 'Other department', 'awaiting_approval'),
  ],
  'draft_exams': [examRow(5, 'Draft test', 'draft')],
  'questions_in_review': 7,
  'questions_to_review': hod ? 12 : 0,
  'offerings': [
    {
      'id': 1,
      'name': 'CS301 A',
      'course_id': 1,
      'course_code': 'CS301',
      'course_name': 'Operating Systems',
      'term_name': 'Odd 2026',
      'students': 42,
    },
  ],
  'ai_usage': {
    'month': '2026-12',
    'jobs': 3,
    'questions': 30,
    'spent_inr': '12.50',
    'unpriced_jobs': 0,
    'by_course': <Object>[],
  },
  if (admin) ...{
    'pending_registrations': 4,
    'ai_budget': {
      'month': '2026-12',
      'effective_budget_inr': '1000.00',
      'spent_inr': '850.00',
      'reserved_inr': '0.00',
      'percent_used': 85.0,
      'warning': true,
      'used_up': false,
    },
  },
};

TestApp staffApp(String role, {bool hod = false, Map<String, Object?> me = const {}}) {
  final admin = role == 'institution_admin';
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  final api = app.api
    ..student(
      me: {
        'full_name': 'Rao Kumar',
        'roles_by_institution': {
          '1': [role],
        },
        ...me,
      },
    );
  api.on['GET /public/colleges/ABC'] = (_) => (
    200,
    {
      ...FakeApi.abc,
      'enabled_languages': ['en', 'ur'],
      'default_language': 'en',
    },
  );
  api.on['GET $base/dashboard'] = (_) => (200, dashboard(admin: admin, hod: hod));
  api.on['GET $base/exams'] = (_) => (
    200,
    [
      examRow(1, 'Live test', 'live'),
      examRow(3, 'Waiting test', 'awaiting_approval'),
      examRow(5, 'Draft test', 'draft'),
      examRow(6, 'Old test', 'archived'),
    ],
  );
  api.on['POST $base/questions/search'] = (_) => (
    200,
    [
      {
        'question_id': 4,
        'version_id': 9,
        'version_no': 1,
        'status': 'in_review',
        'can_review': admin,
        'text': 'Which one is a scheduler?',
        'type': 'single_mcq',
        'difficulty': 'easy',
        'marks': 2,
        'co_code': 'CO1',
        'explanation': 'It picks a process.',
        'options': [
          {'id': 1, 'text': 'The one that picks', 'is_correct': true},
        ],
      },
    ],
  );
  api.on['GET $base/members'] = (_) => (
    200,
    [
      {
        'user_id': 5,
        'full_name': 'Meena Test',
        'email': 'meena@example.edu',
        'register_number': '21CS042',
        'joined_at': '2026-12-20T04:30:00Z',
      },
    ],
  );
  return app;
}

/// Scrolls down to [finder] on the page in front.
Future<void> scrollTo(WidgetTester tester, Finder finder) => tester.scrollUntilVisible(
  finder,
  200,
  scrollable: find
      .byWidgetPredicate((w) => w is Scrollable && w.axisDirection == AxisDirection.down)
      .hitTestable()
      .last,
);

Future<void> tapOn(WidgetTester tester, Finder finder) async {
  await tester.ensureVisible(finder);
  await tester.pumpAndSettle();
  await tester.tap(finder);
  await tester.pumpAndSettle();
}

/// Chooses [option] in the field [label], which opens a list.
Future<void> choose(WidgetTester tester, String label, Pattern option, {int at = 0}) async {
  await tapOn(tester, find.widgetWithText(PickField, label).at(at));
  await tapOn(tester, find.descendant(of: find.byType(Dialog), matching: find.textContaining(option)).first);
}

Future<void> type(WidgetTester tester, String label, String text, {int at = 0}) async {
  final field = find.widgetWithText(TextField, label).at(at);
  await tester.ensureVisible(field);
  await tester.enterText(field, text);
  await tester.pumpAndSettle();
}

Map<String, Object?> offeringRow(int id, String code, {String? name, List<Object> faculty = const []}) => {
  'id': id,
  'name': '$code A',
  'course_id': id,
  'course_code': code,
  'course_name': name ?? 'Operating Systems',
  'term_id': 1,
  'term_name': 'Odd 2026',
  'registration_mode': 'section',
  'is_legacy': false,
  'sections': [
    {'id': 1, 'label': '2026 CSE A'},
  ],
  'faculty': faculty,
  'registered_count': 42,
  'exam_count': 0,
};

Map<String, Object?> outcomeList(Map<int, String> codes, {bool canManage = true}) => {
  'can_manage': canManage,
  'outcomes': [
    for (final MapEntry(:key, :value) in codes.entries)
      {'id': key, 'code': value, 'description': 'About $value'},
  ],
};
