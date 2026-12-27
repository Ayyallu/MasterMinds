import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import 'core/theme.dart';
import 'features/auth/login_screen.dart';
import 'features/auth/session.dart';
import 'features/auth/status_screens.dart';
import 'features/student/student_home.dart';

/// Every page follows the session, so no screen can be open without it.
final routerProvider = Provider<GoRouter>((ref) {
  final changed = ValueNotifier(0);
  ref.listen(sessionProvider, (_, _) => changed.value++);
  final router = GoRouter(
    initialLocation: '/start',
    refreshListenable: changed,
    redirect: (context, state) {
      final home = switch (ref.read(sessionProvider)) {
        SessionStarting() || SessionUnreachable() => '/start',
        SignedOut() => '/login',
        UseWebsite() => '/website',
        SignedInStudent() => '/student',
      };
      return state.matchedLocation == home ? null : home;
    },
    routes: [
      GoRoute(path: '/start', builder: (_, _) => const StartScreen()),
      GoRoute(path: '/login', builder: (_, _) => const LoginScreen()),
      GoRoute(
        path: '/website',
        builder: (_, _) => _ForSession<UseWebsite>((s) => UseWebsiteScreen(reason: s.reason)),
      ),
      GoRoute(
        path: '/student',
        builder: (_, _) => _ForSession<SignedInStudent>((s) => StudentHome(session: s)),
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

class MasterMindsApp extends ConsumerWidget {
  const MasterMindsApp({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => MaterialApp.router(
    title: 'MasterMinds',
    debugShowCheckedModeBanner: false,
    theme: appTheme(Brightness.light),
    darkTheme: appTheme(Brightness.dark),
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
