// Shared by the tests of the platform screens.
import 'package:flutter_test/flutter_test.dart';
import 'package:masterminds_app/features/auth/models.dart';
import 'package:material_ui/material_ui.dart';

import 'staff_support.dart';
import 'support.dart';

extension PlatformApi on FakeApi {
  void superAdmin([Map<String, Object?> me = const {}]) {
    student();
    final base = on['GET /auth/me']!;
    on['GET /auth/me'] = (r) => (
      200,
      {
        ...base(r).$2! as Map<String, Object?>,
        'full_name': 'Root Test',
        'is_super_admin': true,
        'platform_roles': ['super_admin'],
        'mfa_enabled': true,
        'mfa_setup_required': false,
        'roles': ['super_admin'],
        'institution_ids': <int>[],
        'colleges': <Object>[],
        'roles_by_institution': <String, Object?>{},
        ...me,
      },
    );
  }
}

Map<String, Object?> collegeRow(int id, String code, {String city = 'Pune', String status = 'active'}) => {
  'id': id,
  'name': '$code College',
  'code': code,
  'status': status,
  'institution_type': 'college',
  'affiliation': null,
  'established_year': 1990,
  'head_name': null,
  'email': 'office@example.edu',
  'phone': '+91 44 1234 5678',
  'website': null,
  'address_line1': '1 Test Road',
  'address_line2': null,
  'city': city,
  'state': 'MH',
  'postal_code': '411001',
  'country': 'India',
  'time_zone': 'Asia/Kolkata',
  'has_logo': false,
  'created_at': '2026-12-01T00:00:00Z',
  'updated_at': null,
};

/// A Super Admin with a second factor, on a platform with two colleges.
TestApp platformApp({Map<String, Object?> me = const {}}) {
  final app = TestApp()..tokens.value = const Tokens(access: 'a', refresh: 'r');
  app.api
    ..superAdmin(me)
    ..on['GET /admin/dashboard'] = ((_) => (
      200,
      {
        'colleges_by_status': {'active': 3, 'pending': 0, 'disabled': 1},
        'pending_registrations': 1,
        'pending_requests': [
          {'id': 5, 'institution_name': 'Hill College', 'requested_code': 'HILL', 'created_at': null},
        ],
        'above_80': [
          {'institution_id': 1, 'name': 'ABC College', 'code': 'ABC', 'percent_used': 85.5},
        ],
        'recent_events': [
          {
            'id': 1,
            'event_type': 'institution.disabled',
            'institution_code': 'ABC',
            'actor_name': 'Root Test',
            'created_at': '2026-12-27T04:30:00Z',
          },
        ],
      },
    ))
    ..on['GET /admin/registrations'] = ((_) => (
      200,
      [
        {
          'id': 5,
          'institution_name': 'Hill College',
          'requested_code': 'HILL',
          'contact_name': 'Asha Test',
          'contact_email': 'asha@example.edu',
          'status': 'pending',
        },
      ],
    ))
    ..on['GET /admin/institutions'] = ((_) =>
        (200, [collegeRow(1, 'ABC'), collegeRow(2, 'XYZ', city: 'Chennai')]));
  return app;
}

/// Chooses [item] in the menu of the first card.
Future<void> more(WidgetTester tester, String item) async {
  await tapOn(tester, find.byTooltip('More actions').first);
  await tapOn(tester, find.widgetWithText(PopupMenuItem<Future<void> Function()>, item));
}
