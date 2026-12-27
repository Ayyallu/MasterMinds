import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import 'core/api_client.dart';
import 'core/preferences.dart';
import 'core/strings.dart';
import 'core/theme.dart';
import 'features/auth/login_screen.dart';
import 'features/auth/password_screens.dart';
import 'features/auth/session.dart';
import 'features/auth/status_screens.dart';
import 'features/chat/chat_screen.dart';
import 'features/exam/exam_screen.dart';
import 'features/exam/result_screen.dart';
import 'features/student/profile_screen.dart';
import 'features/student/reminders.dart';
import 'features/student/student_home.dart';

bool _isStudentPage(Uri uri) =>
    !uri.hasScheme && !uri.hasAuthority && (uri.path == '/student' || uri.path.startsWith('/student/'));

/// The student page to return to, carried through the sign-in screen.
String? _from(Uri here) {
  if (_isStudentPage(here)) return '$here';
  final from = Uri.tryParse(here.queryParameters['from'] ?? '');
  return from != null && _isStudentPage(from) ? '$from' : null;
}

String _with(String path, String? from) =>
    from == null ? path : '${Uri(path: path, queryParameters: {'from': from})}';

/// Every page follows the session, so no screen can be open without it.
final routerProvider = Provider<GoRouter>((ref) {
  final changed = ValueNotifier(0);
  ref.listen(sessionProvider, (_, _) => changed.value++);
  final router = GoRouter(
    initialLocation: '/start',
    refreshListenable: changed,
    redirect: (context, state) {
      final here = state.uri;
      switch (ref.read(sessionProvider)) {
        case SessionStarting() || SessionUnreachable():
          return here.path == '/start' ? null : _with('/start', _from(here));
        case SignedOut(:final notice):
          if (here.path == '/login' || here.path.startsWith('/login/')) return null;
          // Only a session that ended by itself leads back to the page.
          return notice == null ? '/login' : _with('/login', _from(here));
        case UseWebsite():
          return here.path == '/website' ? null : '/website';
        case NewPasswordNeeded():
          return here.path == '/new-password' ? null : _with('/new-password', _from(here));
        case SignedInStudent(:final resumed):
          if (_isStudentPage(here)) return null;
          final from = _from(here);
          return resumed && from != null ? from : '/student';
      }
    },
    routes: [
      GoRoute(path: '/start', builder: (_, _) => const StartScreen()),
      GoRoute(
        path: '/login',
        builder: (_, _) => const LoginScreen(),
        routes: [
          GoRoute(path: 'forgot-password', builder: (_, _) => const ForgotPasswordScreen()),
          GoRoute(path: 'reset-password', builder: (_, _) => const ResetPasswordScreen()),
        ],
      ),
      GoRoute(path: '/new-password', builder: (_, _) => const NewPasswordScreen()),
      GoRoute(path: '/website', builder: (_, _) => const UseWebsiteScreen()),
      GoRoute(
        path: '/student',
        builder: (_, _) => _ForStudent((s) => StudentHome(session: s)),
        routes: [
          GoRoute(path: 'password', builder: (_, _) => const ChangePasswordScreen()),
          GoRoute(
            path: 'profile',
            builder: (_, _) => _ForStudent((s) => ProfileScreen(session: s)),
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

/// Builds a page for the student it was opened for. While the page is leaving
/// after the session changed, it shows nothing of the old student, and never
/// turns into a page of the next one.
class _ForStudent extends ConsumerStatefulWidget {
  const _ForStudent(this.page);
  final Widget Function(SignedInStudent session) page;

  @override
  ConsumerState<_ForStudent> createState() => _ForStudentState();
}

class _ForStudentState extends ConsumerState<_ForStudent> {
  int? _userId;

  @override
  Widget build(BuildContext context) {
    final session = ref.watch(sessionProvider);
    if (session is! SignedInStudent) return const Scaffold();
    _userId ??= session.me.id;
    return session.me.id == _userId ? widget.page(session) : const Scaffold();
  }
}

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

  /// A reminder leads to the home screen of its exam's college, once its
  /// student is signed in (US-79). It never closes an open exam.
  Future<void> _openReminder() async {
    final reminders = ref.read(remindersProvider.notifier);
    final session = ref.read(sessionProvider);
    final opened = reminders.opened;
    if (opened == null || session is! SignedInStudent) return;
    reminders.opened = null;
    final router = ref.read(routerProvider);
    final here = router.routerDelegate.currentConfiguration.uri.path;
    if (opened.userId != session.me.id || here.startsWith('/student/attempts/')) return;
    final college = session.me.studentColleges.where((c) => c.id == opened.collegeId).firstOrNull;
    try {
      if (college != null) await ref.read(sessionProvider.notifier).switchCollege(college);
    } on ApiException {
      /* the switcher on the home screen is there to try again */
    }
    if (mounted && ref.read(sessionProvider) is SignedInStudent) router.go('/student');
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
