import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../auth/sign_out_button.dart';

/// The student's home. Exams, results and profile come with US-73.
class StudentHome extends ConsumerWidget {
  const StudentHome({super.key, required this.session});
  final SignedInStudent session;

  @override
  Widget build(BuildContext context, WidgetRef ref) => Scaffold(
    appBar: AppBar(title: Text(session.college.name), actions: [const SignOutButton()]),
    body: PageColumn(
      children: [
        Semantics(
          header: true,
          child: Text(
            tr('app.hello', {'name': session.me.fullName}),
            style: Theme.of(context).textTheme.headlineSmall,
          ),
        ),
        const SizedBox(height: 12),
        Text(tr('app.homeBody')),
        const SizedBox(height: 24),
        const WebsiteButton(path: '/student'),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          icon: const Icon(Icons.lock_outline),
          label: Text(tr('password.title')),
          onPressed: () => context.go('/student/password'),
        ),
      ],
    ),
  );
}
