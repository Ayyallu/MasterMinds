import '../../core/api_client.dart';
import '../../core/strings.dart';

class Tokens {
  const Tokens({required this.access, this.refresh});
  final String access;
  final String? refresh;

  factory Tokens.fromJson(Object? json) => switch (json) {
    {'access_token': final String access, 'refresh_token': final String refresh} => Tokens(
      access: access,
      refresh: refresh,
    ),
    _ => throw ApiException(0, tr('app.serverError')),
  };
}

/// What the public lookup returns for an active college (US-48).
class College {
  const College({
    required this.code,
    required this.name,
    this.city,
    this.hasLogo = false,
    this.defaultLanguage = 'en',
    this.languages = const ['en'],
  });

  final String code;
  final String name;
  final String? city;
  final bool hasLogo;
  final String defaultLanguage;
  final List<String> languages;

  factory College.fromJson(Map<String, Object?> json) => College(
    code: json['code']! as String,
    name: json['name']! as String,
    city: json['city'] as String?,
    hasLogo: json['has_logo'] as bool? ?? false,
    defaultLanguage: json['default_language'] as String? ?? 'en',
    languages: (json['enabled_languages'] as List<Object?>?)?.cast<String>().toList() ?? const ['en'],
  );

  Map<String, Object?> toJson() => {
    'code': code,
    'name': name,
    'city': city,
    'has_logo': hasLogo,
    'default_language': defaultLanguage,
    'enabled_languages': languages,
  };
}

/// The parts of `/auth/me` this version uses.
class Me {
  const Me({
    required this.id,
    required this.fullName,
    required this.colleges,
    required this.rolesByCollege,
    this.lastCollegeId,
    this.mustChangePassword = false,
    this.language,
    this.chatColleges = const {},
    this.marksColleges = const {},
    this.hodByCollege = const {},
    this.isSuperAdmin = false,
    this.isReviewer = false,
    this.mfaEnabled = false,
    this.mfaSetupRequired = false,
  });

  final int id;
  final String fullName;
  final List<({int id, String code, String name})> colleges;
  final Map<int, List<String>> rolesByCollege;
  final int? lastCollegeId;
  final bool mustChangePassword;

  /// The user's own choice; null follows the college.
  final String? language;

  /// Where the Super Admin has made the chatbot available (US-80).
  final Set<int> chatColleges;

  /// Where students may see their own internal marks (US-122).
  final Set<int> marksColleges;

  /// The departments they head, by college.
  final Map<int, List<int>> hodByCollege;

  /// The platform's own roles, in no college (US-97 to US-101).
  final bool isSuperAdmin;
  final bool isReviewer;
  final bool mfaEnabled;

  /// A Super Admin can do nothing else before the second factor is set up.
  final bool mfaSetupRequired;

  /// An answer of an unexpected shape is a server problem, not a crash.
  static Me parse(Object? json) {
    try {
      return Me.fromJson(json! as Map<String, Object?>);
    } on TypeError {
      throw ApiException(0, tr('app.serverError'));
    }
  }

  factory Me.fromJson(Map<String, Object?> json) => Me(
    id: json['id']! as int,
    fullName: json['full_name']! as String,
    colleges: [
      for (final c in (json['colleges'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
        (id: c['id']! as int, code: c['code']! as String, name: c['name']! as String),
    ],
    rolesByCollege: {
      for (final e in (json['roles_by_institution'] as Map<String, Object?>? ?? const {}).entries)
        int.parse(e.key): (e.value! as List<Object?>).cast<String>(),
    },
    hodByCollege: {
      for (final e in (json['hod_by_institution'] as Map<String, Object?>? ?? const {}).entries)
        int.parse(e.key): (e.value! as List<Object?>).cast<int>(),
    },
    isSuperAdmin: json['is_super_admin'] as bool? ?? false,
    isReviewer: (json['platform_roles'] as List<Object?>? ?? const []).contains('central_academic_reviewer'),
    mfaEnabled: json['mfa_enabled'] as bool? ?? false,
    mfaSetupRequired: json['mfa_setup_required'] as bool? ?? false,
    lastCollegeId: json['last_institution_id'] as int?,
    mustChangePassword: json['must_change_password'] as bool? ?? false,
    language: json['language'] as String?,
    chatColleges: {
      for (final c in (json['colleges'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
        if (c['chat_available'] == true) c['id']! as int,
    },
    marksColleges: {
      for (final c in (json['colleges'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
        if (c['internal_marks'] == true) c['id']! as int,
    },
  );

  Map<String, Object?> toJson() => {
    'id': id,
    'full_name': fullName,
    'colleges': [
      for (final c in colleges)
        {
          'id': c.id,
          'code': c.code,
          'name': c.name,
          'chat_available': chatColleges.contains(c.id),
          'internal_marks': marksColleges.contains(c.id),
        },
    ],
    'roles_by_institution': {for (final e in rolesByCollege.entries) '${e.key}': e.value},
    'hod_by_institution': {for (final e in hodByCollege.entries) '${e.key}': e.value},
    'last_institution_id': lastCollegeId,
    'is_super_admin': isSuperAdmin,
    'platform_roles': [if (isReviewer) 'central_academic_reviewer'],
    'must_change_password': mustChangePassword,
    'language': language,
  };

  bool _has(int collegeId, Set<String> roles) => rolesByCollege[collegeId]?.any(roles.contains) ?? false;

  /// Only per-college roles count (US-49): staff in one college can be a
  /// student in another.
  bool isStaffIn(int collegeId) => _has(collegeId, const {'teacher', 'institution_admin'});
  bool isAdminIn(int collegeId) => _has(collegeId, const {'institution_admin'});

  List<({int id, String code, String name})> get studentColleges =>
      colleges.where((c) => _has(c.id, const {'student'})).toList();

  /// Where the app has screens for them.
  List<({int id, String code, String name})> get openColleges =>
      colleges.where((c) => isStaffIn(c.id) || _has(c.id, const {'student'})).toList();

  /// The college to open: the one just used to sign in, else the last one
  /// used, else the first. Null for platform accounts without a college.
  ({int id, String code, String name})? collegeToOpen({String? preferCode}) {
    // A Super Admin works for the whole platform, never as one college's staff.
    final mine = isSuperAdmin ? const <Never>[] : openColleges;
    if (mine.isEmpty) return null;
    return mine.where((c) => c.code == preferCode).firstOrNull ??
        mine.where((c) => c.id == lastCollegeId).firstOrNull ??
        mine.first;
  }
}
