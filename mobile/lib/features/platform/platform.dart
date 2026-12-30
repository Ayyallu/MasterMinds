import 'package:flutter/widgets.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../auth/models.dart';
import '../auth/session.dart';
import '../staff/staff.dart';

/// What the screens of the platform load (US-98). Nothing of it is kept on
/// the phone.

typedef PlatformEvent = ({int id, String action, String? college, String? who, DateTime at});
typedef PlatformBoard = ({
  int active,
  int disabled,
  int requests,
  int newIdeas,
  List<({String name, String code})> latestRequests,
  List<({int id, String name, num percent})> above80,
  List<PlatformEvent> events,
});

Iterable<Map<String, Object?>> rowsOf(Object? list) => (list! as List<Object?>).cast();

final platformBoardProvider = FutureProvider.autoDispose<PlatformBoard>(
  (ref) async => readJson(await ref.read(sessionApiProvider).get('/admin/dashboard'), (j) {
    final colleges = j['colleges_by_status']! as Map<String, Object?>;
    return (
      active: colleges['active'] as int? ?? 0,
      disabled: colleges['disabled'] as int? ?? 0,
      requests: j['pending_registrations']! as int,
      newIdeas: j['new_suggestions'] as int? ?? 0,
      latestRequests: [
        for (final r in rowsOf(j['pending_requests']))
          (name: r['institution_name']! as String, code: r['requested_code']! as String),
      ],
      above80: [
        for (final c in rowsOf(j['above_80']))
          (id: c['institution_id']! as int, name: c['name']! as String, percent: c['percent_used']! as num),
      ],
      events: [
        for (final e in rowsOf(j['recent_events']))
          (
            id: e['id']! as int,
            action: e['event_type']! as String,
            college: e['institution_code'] as String?,
            who: e['actor_name'] as String?,
            at: readTime(e['created_at'])!,
          ),
      ],
    );
  }),
);

/// A college as the Super Admin sees it. [json] goes back when it is edited.
class ManagedCollege {
  const ManagedCollege(this.json);
  final Map<String, Object?> json;

  int get id => json['id']! as int;
  String get name => json['name']! as String;
  String get code => json['code']! as String;
  String get status => json['status']! as String;
  bool get isActive => status == 'active';
  bool get hasLogo => json['has_logo'] == true;
  String? text(String field) => switch (json[field]) {
    null => null,
    final value => '$value',
  };

  College get college => College(code: code, name: name, hasLogo: hasLogo);

  bool matches(String term) => [
    name,
    code,
    text('city'),
    text('state'),
    text('country'),
  ].any((v) => v?.toLowerCase().contains(term.trim().toLowerCase()) ?? false);
}

final managedCollegesProvider = FutureProvider.autoDispose<List<ManagedCollege>>(
  (ref) async =>
      readJsonList(await ref.read(sessionApiProvider).get('/admin/institutions'), ManagedCollege.new),
);

/// "school" is only for records from before the college model.
const collegeTypes = {
  'college': 'institution.college',
  'university': 'institution.university',
  'other': 'institution.other',
};
const _schoolType = 'institution.school';

String collegeTypeText(BuildContext context, String? type) =>
    context.tr(type == 'school' ? _schoolType : collegeTypes[type] ?? 'institution.institution');

String accountStatusText(BuildContext context, String status) => switch (status) {
  'active' => context.tr('adminUsers.active'),
  'disabled' => context.tr('adminUsers.disabled'),
  'pending' => context.tr('adminUsers.pending'),
  _ => status,
};
