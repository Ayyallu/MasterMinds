import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import 'core/api_client.dart';
import 'core/preferences.dart';
import 'core/strings.dart';
import 'core/theme.dart';
import 'features/auth/delete_account.dart';
import 'features/auth/join_screens.dart';
import 'features/auth/links.dart';
import 'features/auth/login_screen.dart';
import 'features/auth/mfa.dart';
import 'features/auth/password_screens.dart';
import 'features/auth/session.dart';
import 'features/auth/status_screens.dart';
import 'features/chat/chat_screen.dart';
import 'features/exam/demo.dart';
import 'features/exam/exam_screen.dart';
import 'features/exam/result_screen.dart';
import 'features/platform/ai_cost.dart';
import 'features/platform/colleges.dart';
import 'features/platform/reports.dart';
import 'features/platform/library.dart';
import 'features/platform/suggestions.dart';
import 'features/platform/platform_home.dart';
import 'features/platform/requests.dart';
import 'features/platform/users.dart';
import 'features/platform/platform_settings.dart';
import 'features/staff/academic_page.dart';
import 'features/staff/ai_generate.dart';
import 'features/staff/ai_jobs.dart';
import 'features/staff/ai_keys.dart';
import 'features/staff/ai_usage.dart';
import 'features/staff/audit_log.dart';
import 'features/staff/chat_reports.dart';
import 'features/staff/suggestions.dart';
import 'features/staff/chatbot_settings.dart';
import 'features/staff/college_settings.dart';
import 'features/staff/course_detail.dart';
import 'features/staff/course_list.dart';
import 'features/staff/exam_analysis.dart';
import 'features/staff/exam_certificates.dart';
import 'features/staff/offering_form.dart';
import 'features/staff/exam_detail.dart';
import 'features/staff/exam_form.dart';
import 'features/staff/exam_results.dart';
import 'features/staff/invitations.dart';
import 'features/staff/question_bank.dart';
import 'features/staff/question_reports.dart';
import 'features/staff/staff.dart';
import 'features/staff/staff_home.dart';
import 'features/staff/staff_lists.dart';
import 'features/staff/people_import.dart';
import 'features/staff/students.dart';
import 'features/student/calendar.dart';
import 'features/student/certificates.dart';
import 'features/student/marks.dart';
import 'features/student/material.dart';
import 'features/student/practice.dart';
import 'features/student/practice_session.dart';
import 'features/student/progress.dart';
import 'features/student/profile_screen.dart';
import 'features/student/reminders.dart';
import 'features/student/student_home.dart';

bool _isUnder(String home, Uri uri) =>
    !uri.hasScheme && !uri.hasAuthority && (uri.path == home || uri.path.startsWith('$home/'));

bool _isPage(Uri uri) => ['/student', '/staff', '/platform'].any((home) => _isUnder(home, uri));

/// What the sign-in screen has to keep: the page to go to afterwards, and
/// what a link from an email asked for (US-69).
Map<String, String> _kept(Uri here) {
  if (_isPage(here)) return {'from': '$here'};
  final asked = here.queryParameters;
  final from = Uri.tryParse(asked['from'] ?? '');
  return {
    if (from != null && _isPage(from)) 'from': '$from',
    'link': ?asked['link'],
    'college': ?asked['college'],
  };
}

String _with(String path, Map<String, String> kept) =>
    kept.isEmpty ? path : '${Uri(path: path, queryParameters: kept)}';

/// Every page follows the session, so no screen can be open without it.
final routerProvider = Provider<GoRouter>((ref) {
  final changed = ValueNotifier(0);
  ref.listen(sessionProvider, (_, _) => changed.value++);
  final router = GoRouter(
    initialLocation: '/start',
    refreshListenable: changed,
    redirect: (context, state) {
      final here = state.uri;
      if (here.hasScheme || here.hasAuthority) return ref.read(linksProvider).open(here);
      final kept = _kept(here);
      final linked = here.queryParameters.containsKey('link');
      // A link with a code works for everybody, signed in or not.
      if (linked && const {'/login/reset-password', '/login/invite'}.contains(here.path)) return null;
      switch (ref.read(sessionProvider)) {
        case SessionStarting() || SessionUnreachable():
          return here.path == '/start' ? null : _with('/start', kept);
        case SignedOut(:final notice):
          if (here.path == '/login' || here.path.startsWith('/login/')) return null;
          // Only a session that ended by itself, or a link, leads to a page.
          return notice == null && !linked ? '/login' : _with('/login', kept);
        case UseWebsite():
          return here.path == '/website' ? null : '/website';
        case NewPasswordNeeded():
          return here.path == '/new-password' ? null : _with('/new-password', kept);
        case MfaNeeded():
          return here.path == '/second-factor' ? null : _with('/second-factor', kept);
        case final SignedIn session:
          final home = session.home;
          if (_isUnder(home, here)) return null;
          final from = kept['from'];
          return (session.resumed || linked) && from != null && _isUnder(home, Uri.parse(from)) ? from : home;
      }
    },
    routes: [
      GoRoute(path: '/', redirect: (_, _) => '/start'),
      GoRoute(path: '/start', builder: (_, _) => const StartScreen()),
      GoRoute(
        path: '/login',
        builder: (_, state) {
          final code = state.uri.queryParameters['college'];
          return LoginScreen(key: ValueKey(code), collegeCode: code);
        },
        routes: [
          GoRoute(path: 'register', builder: (_, _) => const RegisterScreen()),
          GoRoute(
            path: 'invite',
            builder: (_, state) => InviteScreen(key: ValueKey(state.uri.queryParameters['link'])),
          ),
          GoRoute(path: 'forgot-password', builder: (_, _) => const ForgotPasswordScreen()),
          GoRoute(
            path: 'reset-password',
            builder: (_, state) => ResetPasswordScreen(key: ValueKey(state.uri.queryParameters['link'])),
          ),
        ],
      ),
      GoRoute(path: '/new-password', builder: (_, _) => const NewPasswordScreen()),
      GoRoute(path: '/second-factor', builder: (_, _) => const MfaNeededScreen()),
      GoRoute(
        path: '/platform',
        builder: (_, _) => _ForPlatform((s) => PlatformHome(session: s)),
        routes: [
          GoRoute(
            path: 'colleges',
            builder: (_, state) {
              final status = state.uri.queryParameters['status'];
              return _ForAdmin((_) => Colleges(key: ValueKey(status), status: status));
            },
          ),
          GoRoute(
            path: 'users',
            builder: (_, _) => _ForAdmin((s) => Users(session: s)),
          ),
          GoRoute(path: 'ai-usage', builder: (_, _) => _ForAdmin((_) => const PlatformAiUsage())),
          GoRoute(path: 'ai-budgets', builder: (_, _) => _ForAdmin((_) => const AiBudgets())),
          GoRoute(
            path: 'ai-keys',
            builder: (_, _) => _ForAdmin((_) => const AiKeys(path: '/admin/ai/keys', isPlatform: true)),
          ),
          GoRoute(path: 'chatbot', builder: (_, _) => _ForAdmin((_) => const ChatbotColleges())),
          GoRoute(path: 'audit', builder: (_, _) => _ForAdmin((_) => const PlatformAuditLog())),
          GoRoute(
            path: 'reports',
            builder: (_, _) => _ForAdmin((s) => PlatformReports(session: s)),
          ),
          GoRoute(
            path: 'library',
            builder: (_, _) => _ForAdmin((s) => GlobalLibrary(session: s)),
          ),
          GoRoute(path: 'suggestions', builder: (_, _) => _ForAdmin((_) => const PlatformSuggestions())),
          GoRoute(path: 'requests', builder: (_, _) => _ForAdmin((_) => const CollegeRequests())),
          GoRoute(
            path: 'settings',
            builder: (_, _) => _ForPlatform((s) => PlatformSettings(session: s)),
            routes: [
              GoRoute(path: 'password', builder: (_, _) => const ChangePasswordScreen()),
              GoRoute(
                path: 'super-admins',
                builder: (_, _) => _ForAdmin((s) => SuperAdmins(session: s)),
              ),
            ],
          ),
        ],
      ),
      GoRoute(path: '/website', builder: (_, _) => const UseWebsiteScreen()),
      GoRoute(
        path: '/staff',
        builder: (_, _) => _ForStaff((s) => StaffHome(session: s)),
        routes: [
          GoRoute(
            path: 'settings',
            builder: (_, _) => _ForStaff((s) => StaffSettings(session: s)),
            routes: [
              GoRoute(path: 'password', builder: (_, _) => const ChangePasswordScreen()),
              GoRoute(
                path: 'delete-account',
                builder: (_, _) => _ForStaff((s) => DeleteAccountScreen(session: s)),
              ),
            ],
          ),
          GoRoute(
            path: 'exams',
            builder: (_, state) =>
                _ForStaff((s) => StaffExams(session: s, status: state.uri.queryParameters['status'])),
            routes: [
              GoRoute(
                path: 'new',
                builder: (_, _) => _ForStaff((s) => ExamForm(session: s)),
              ),
              GoRoute(
                path: ':id',
                redirect: (_, state) =>
                    int.tryParse(state.pathParameters['id']!) == null ? '/staff/exams' : null,
                builder: (_, state) => _ForStaff(
                  (s) => ExamDetailScreen(session: s, examId: int.parse(state.pathParameters['id']!)),
                ),
                routes: [
                  GoRoute(
                    path: 'edit',
                    builder: (_, state) => _ForStaff(
                      (s) => ExamForm(session: s, examId: int.parse(state.pathParameters['id']!)),
                    ),
                  ),
                  GoRoute(
                    path: 'certificates',
                    builder: (_, state) => _ForStaff(
                      (s) => ExamCertificates(
                        examKey: (staff: s.staff, id: int.parse(state.pathParameters['id']!)),
                        canWithdraw: s.isAdmin,
                      ),
                    ),
                  ),
                  GoRoute(
                    path: 'analysis',
                    builder: (_, state) => _ForStaff(
                      (s) => ExamAnalysis(session: s, examId: int.parse(state.pathParameters['id']!)),
                    ),
                  ),
                  GoRoute(
                    path: 'results',
                    builder: (_, state) => _ForStaff(
                      (s) => ExamResults(session: s, examId: int.parse(state.pathParameters['id']!)),
                    ),
                  ),
                ],
              ),
            ],
          ),
          GoRoute(
            path: 'college',
            builder: (_, _) => _ForStaff((s) => CollegeSettings(session: s)),
            routes: [
              GoRoute(
                path: 'languages',
                builder: (_, _) => _ForStaff((s) => CollegeLanguages(session: s)),
              ),
              GoRoute(
                path: 'student-marks',
                builder: (_, _) => _ForStaff((s) => StudentMarksSetting(session: s)),
              ),
              GoRoute(
                path: 'chatbot',
                builder: (_, _) => _ForStaff((s) => ChatbotSettings(session: s)),
              ),
              GoRoute(
                path: 'ai-keys',
                builder: (_, _) => _ForStaff((s) => AiKeys(path: '/institutions/${s.college.id}/ai/keys')),
              ),
              GoRoute(
                path: 'ai-usage',
                builder: (_, _) => _ForStaff((s) => CollegeAiUsage(collegeId: s.college.id)),
              ),
              GoRoute(
                path: 'audit',
                builder: (_, _) =>
                    _ForStaff((s) => AuditLog(path: '/institutions/${s.college.id}/audit-events')),
              ),
            ],
          ),
          GoRoute(
            path: 'academic',
            builder: (_, _) => _ForStaff((s) => AcademicPage(session: s)),
          ),
          GoRoute(
            path: 'reports',
            builder: (_, _) => _ForStaff((s) => ChatReports(session: s)),
          ),
          GoRoute(
            path: 'question-reports',
            builder: (_, _) => _ForStaff((s) => QuestionReports(session: s)),
          ),
          GoRoute(
            path: 'suggestions',
            builder: (_, _) => _ForStaff((s) => Suggestions(session: s)),
          ),
          GoRoute(
            path: 'courses',
            builder: (_, _) => _ForStaff((s) => CourseList(session: s)),
            routes: [
              GoRoute(
                path: 'new',
                builder: (_, _) => _ForStaff((s) => OfferingForm(session: s)),
              ),
              GoRoute(
                path: ':id',
                builder: (_, state) => _ForStaff(
                  (s) => CourseDetail(
                    key: ValueKey(state.pathParameters['id']),
                    session: s,
                    id: int.parse(state.pathParameters['id']!),
                  ),
                ),
              ),
            ],
          ),
          GoRoute(
            path: 'ai',
            builder: (_, _) => _ForStaff((s) => AiGenerate(userId: s.me.id, staff: s.staff)),
            routes: [
              GoRoute(
                path: 'jobs',
                builder: (_, _) => _ForStaff((s) => AiJobs(staff: s.staff)),
              ),
            ],
          ),
          GoRoute(
            path: 'library',
            builder: (_, _) => _ForStaff((s) => GlobalLibrary(session: s, staff: s.staff)),
          ),
          GoRoute(
            path: 'questions',
            builder: (_, state) => _ForStaff(
              (s) => QuestionBank(
                session: s,
                status: state.uri.queryParameters['status'],
                key: ValueKey((state.uri.queryParameters['job'], state.uri.queryParameters['question'])),
                mine: state.uri.queryParameters['mine'] == 'true',
                jobId: int.tryParse(state.uri.queryParameters['job'] ?? ''),
                questionId: int.tryParse(state.uri.queryParameters['question'] ?? ''),
              ),
            ),
          ),
          GoRoute(
            path: 'people',
            builder: (_, _) => _ForStaff((s) => StudentRecords(session: s)),
            routes: [
              GoRoute(
                path: 'import',
                builder: (_, _) =>
                    _ForStaff((s) => PeopleImport(path: '/institutions/${s.college.id}/students/import')),
              ),
            ],
          ),
          GoRoute(
            path: 'members',
            builder: (_, _) => _ForStaff((s) => StaffMembers(session: s)),
          ),
          GoRoute(
            path: 'invitations',
            builder: (_, _) => _ForStaff((s) => Invitations(session: s)),
          ),
          GoRoute(
            path: 'students',
            builder: (_, _) => _ForStaff((s) => StudentsWaiting(session: s)),
          ),
        ],
      ),
      GoRoute(
        path: '/student',
        builder: (_, _) => _ForStudent((s) => StudentHome(session: s)),
        routes: [
          GoRoute(path: 'password', builder: (_, _) => const ChangePasswordScreen()),
          GoRoute(
            path: 'delete-account',
            builder: (_, _) => _ForStudent((s) => DeleteAccountScreen(session: s)),
          ),
          GoRoute(
            path: 'profile',
            builder: (_, _) => _ForStudent((s) => ProfileScreen(session: s)),
          ),
          GoRoute(
            path: 'marks',
            builder: (_, _) =>
                _ForStudent((s) => MyMarks(student: (userId: s.me.id, collegeId: s.college.id))),
          ),
          GoRoute(
            path: 'progress',
            builder: (_, _) =>
                _ForStudent((s) => MyProgress(student: (userId: s.me.id, collegeId: s.college.id))),
          ),
          GoRoute(
            path: 'certificates',
            builder: (_, _) =>
                _ForStudent((s) => MyCertificates(student: (userId: s.me.id, collegeId: s.college.id))),
          ),
          GoRoute(
            path: 'material',
            builder: (_, _) =>
                _ForStudent((s) => MaterialScreen(student: (userId: s.me.id, collegeId: s.college.id))),
          ),
          GoRoute(
            path: 'calendar',
            builder: (_, _) =>
                _ForStudent((s) => ExamCalendar(student: (userId: s.me.id, collegeId: s.college.id))),
          ),
          GoRoute(
            path: 'try',
            builder: (_, _) => _ForStudent(
              (s) => ExamScreen(
                examKey: (student: (userId: s.me.id, collegeId: s.college.id), attemptId: demoAttemptId),
              ),
            ),
          ),
          GoRoute(
            path: 'practice',
            builder: (_, state) => _ForStudent(
              (s) => PracticeScreen(
                student: (userId: s.me.id, collegeId: s.college.id),
                course: int.tryParse(state.uri.queryParameters['course'] ?? ''),
                topic: state.uri.queryParameters['topic'],
                outcome: int.tryParse(state.uri.queryParameters['co'] ?? ''),
              ),
            ),
            routes: [
              GoRoute(
                path: ':id',
                redirect: (_, state) =>
                    int.tryParse(state.pathParameters['id']!) == null ? '/student/practice' : null,
                builder: (_, state) => _ForStudent(
                  (s) => PracticeSession(
                    key: ValueKey(state.pathParameters['id']),
                    student: (userId: s.me.id, collegeId: s.college.id),
                    id: int.parse(state.pathParameters['id']!),
                  ),
                ),
              ),
            ],
          ),
          GoRoute(
            path: 'chat',
            builder: (_, _) => _ForStudent((s) => ChatScreen(session: s)),
          ),
          GoRoute(
            path: 'attempts/:id',
            redirect: (_, state) => int.tryParse(state.pathParameters['id']!) == null ? '/student' : null,
            builder: (_, state) => _ForStudent(
              (s) => ExamScreen(
                examKey: (
                  student: (userId: s.me.id, collegeId: s.college.id),
                  attemptId: int.parse(state.pathParameters['id']!),
                ),
              ),
            ),
          ),
          GoRoute(
            path: 'results/:id',
            redirect: (_, state) => int.tryParse(state.pathParameters['id']!) == null ? '/student' : null,
            builder: (_, state) => _ForStudent(
              (s) => ResultScreen(
                examKey: (
                  student: (userId: s.me.id, collegeId: s.college.id),
                  attemptId: int.parse(state.pathParameters['id']!),
                ),
              ),
            ),
          ),
        ],
      ),
    ],
  );
  ref.onDispose(() {
    router.dispose();
    changed.dispose();
  });
  return router;
});

/// Builds a page for the person it was opened for. While the page is leaving
/// after the session changed, it shows nothing of the old person, and never
/// turns into a page of the next one.
class _ForUser<T extends SignedIn> extends ConsumerStatefulWidget {
  const _ForUser(this.page);
  final Widget Function(T session) page;

  @override
  ConsumerState<_ForUser<T>> createState() => _ForUserState<T>();
}

class _ForUserState<T extends SignedIn> extends ConsumerState<_ForUser<T>> {
  int? _userId;

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    if (session is! T) return const Scaffold();
    _userId ??= session.me.id;
    return session.me.id == _userId ? widget.page(session) : const Scaffold();
  }
}

typedef _ForStudent = _ForUser<SignedInStudent>;
typedef _ForPlatform = _ForUser<SignedInPlatform>;

/// Pages of the Super Admin that a reviewer cannot use.
class _ForAdmin extends StatelessWidget {
  const _ForAdmin(this.page);
  final Widget Function(SignedInPlatform) page;

  @override
  Widget build(BuildContext context) =>
      _ForPlatform((s) => s.me.isSuperAdmin ? page(s) : PlatformHome(session: s));
}

typedef _ForStaff = _ForUser<SignedInStaff>;

class MasterMindsApp extends ConsumerStatefulWidget {
  const MasterMindsApp({super.key});

  @override
  ConsumerState<MasterMindsApp> createState() => _MasterMindsAppState();
}

class _MasterMindsAppState extends ConsumerState<MasterMindsApp> {
  late final AppLifecycleListener _lifecycle;

  @override
  void initState() {
    super.initState();
    ref.read(remindersProvider.notifier).onOpened = _openReminder;
    _lifecycle = AppLifecycleListener(onResume: () => ref.read(sessionProvider.notifier).appResumed());
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  /// A reminder leads to the home screen of its exam's college (US-79), a
  /// message to its exam or result (US-104), once its user is signed in. It never closes an open exam.
  Future<void> _openReminder() async {
    final reminders = ref.read(remindersProvider.notifier);
    final session = ref.read(sessionProvider);
    final opened = reminders.opened;
    if (opened == null || session is! SignedIn) return;
    reminders.opened = null;
    final router = ref.read(routerProvider);
    final here = router.routerDelegate.currentConfiguration.uri.path;
    if (opened.userId != session.me.id || here.startsWith('/student/attempts/')) return;
    final college = session.me.openColleges.where((c) => c.id == opened.collegeId).firstOrNull;
    try {
      if (college != null) await ref.read(sessionProvider.notifier).switchCollege(college);
    } on ApiException {
      /* the switcher on the home screen is there to try again */
    }
    // The router sends a page of the other role to this one's home.
    if (mounted && ref.read(sessionProvider) is SignedIn) router.go(opened.page);
  }

  @override
  Widget build(BuildContext context) {
    ref.listen(sessionProvider, (_, _) => unawaited(_openReminder()));
    return _app(context);
  }

  Widget _app(BuildContext context) => MaterialApp.router(
    title: 'MasterMinds',
    debugShowCheckedModeBanner: false,
    theme: appTheme(Brightness.light),
    darkTheme: appTheme(Brightness.dark),
    themeMode: ref.watch(themeProvider),
    locale: Locale(ref.watch(languageProvider).code),
    supportedLocales: [for (final code in languageNames.keys) Locale(code)],
    localizationsDelegates: GlobalMaterialLocalizations.delegates,
    routerConfig: ref.watch(routerProvider),
  );
}

/// Shown instead of the app when it was built without a safe server address.
class BuildProblem extends StatelessWidget {
  const BuildProblem(this.message, {super.key});
  final String message;

  @override
  Widget build(BuildContext context) => MaterialApp(
    home: Scaffold(
      body: Center(
        child: Padding(padding: const EdgeInsets.all(24), child: Text(message)),
      ),
    ),
  );
}
