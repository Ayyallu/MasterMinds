import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import 'core/preferences.dart';
import 'core/strings.dart';
import 'core/theme.dart';
import 'features/auth/login_screen.dart';
import 'features/auth/password_screens.dart';
import 'features/auth/session.dart';
import 'features/auth/status_screens.dart';
import 'features/student/profile_screen.dart';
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
        builder: (_, _) => _ForSession<SignedInStudent>((s) => StudentHome(session: s)),
        routes: [
          GoRoute(path: 'password', builder: (_, _) => const ChangePasswordScreen()),
          GoRoute(
            path: 'profile',
            builder: (_, _) => _ForSession<SignedInStudent>((s) => ProfileScreen(session: s)),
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

/// Builds a page with the session it needs. While the page is leaving after
/// the session changed, there is nothing of the old user left to show.
class _ForSession<S extends Session> extends ConsumerWidget {
  const _ForSession(this.page);
  final Widget Function(S session) page;

  @override
  Widget build(BuildContext context, WidgetRef ref) => switch (ref.watch(sessionProvider)) {
    final S session => page(session),
    _ => const Scaffold(),
  };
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
    _lifecycle = AppLifecycleListener(onResume: () => ref.read(sessionProvider.notifier).appResumed());
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => MaterialApp.router(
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
