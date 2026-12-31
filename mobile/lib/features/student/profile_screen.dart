import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/delete_account.dart';
import '../auth/screen_choices.dart';
import '../auth/session.dart';
import '../messages/message_choice.dart';
import '../messages/messages.dart';
import 'exam.dart';
import 'exams.dart';
import 'reminder_choice.dart';

typedef StudentProfile = Map<String, Object?>;

/// Not kept on the phone.
final profileProvider = FutureProvider.autoDispose.family<StudentProfile, Student>((ref, student) async {
  final json = await ref
      .read(sessionApiProvider)
      .get('/student/profile', query: {'institution_id': '${student.collegeId}'});
  if (json is! StudentProfile) throw ApiException(0, tr('app.serverError'));
  return json;
});

/// The student's record, read only, and how the app looks (US-72, US-73).
class ProfileScreen extends ConsumerWidget {
  const ProfileScreen({super.key, required this.session});
  final SignedInStudent session;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = profileProvider((userId: session.me.id, collegeId: session.college.id));
    final state = ref.watch(provider);
    // US-127: not during an exam.
    final exams = ref
        .watch(examsProvider((userId: session.me.id, collegeId: session.college.id)))
        .value
        ?.exams;
    final examRunning = exams?.any((e) => e.inProgress != null) ?? true;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('student.profile'))),
      body: PageColumn(
        alignment: Alignment.topCenter,
        children: [
          switch (state) {
            AsyncData(:final value) => _Record(value),
            AsyncError(:final error, isLoading: false) => Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Notice(error is ApiException ? error.message : context.tr('student.loadFailed')),
                const SizedBox(height: 12),
                OutlinedButton(
                  onPressed: () => ref.invalidate(provider),
                  child: Text(context.tr('app.retry')),
                ),
              ],
            ),
            _ => Center(child: CircularProgressIndicator(semanticsLabel: context.tr('common.loading'))),
          },
          const SizedBox(height: 24),
          const ScreenChoices(),
          const SizedBox(height: 24),
          const ReminderChoice(),
          const MessageChoice([MessageKind.exams, MessageKind.results]),
          const SizedBox(height: 24),
          if (!examRunning) ...[
            OutlinedButton.icon(
              icon: const Icon(Icons.play_circle_outline),
              label: Text(context.tr('demo.title')),
              onPressed: () => context.go('/student/try'),
            ),
            const SizedBox(height: 8),
          ],
          OutlinedButton.icon(
            icon: const Icon(Icons.lock_outline),
            label: Text(context.tr('password.title')),
            onPressed: () => context.go('/student/password'),
          ),
          const SizedBox(height: 8),
          DeleteAccountButton(onPressed: () => context.go('/student/delete-account')),
        ],
      ),
    );
  }
}

class _Record extends StatelessWidget {
  const _Record(this.profile);
  final StudentProfile profile;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final programme = '${profile['programme_code'] ?? ''} ${profile['programme_name'] ?? ''}'.trim();
    final rows = {
      'student.rollNumber': profile['roll_number'],
      'student.programme': programme,
      'student.batch': profile['batch'],
      'student.section': profile['section'],
      'student.semester': profile['current_semester'],
      'student.email': profile['email'],
    };
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            Row(
              spacing: 14,
              children: [
                CircleAvatar(
                  radius: 24,
                  backgroundColor: theme.colorScheme.primaryContainer,
                  child: Icon(Icons.person, color: theme.colorScheme.onPrimaryContainer),
                ),
                Expanded(child: Text('${profile['full_name'] ?? ''}', style: theme.textTheme.titleLarge)),
              ],
            ),
            const Divider(height: 8),
            for (final MapEntry(:key, :value) in rows.entries)
              if (value != null && value != '')
                MergeSemantics(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(
                        context.tr(key),
                        style: theme.textTheme.bodySmall?.copyWith(color: theme.colorScheme.onSurfaceVariant),
                      ),
                      Text('$value', style: theme.textTheme.bodyLarge),
                    ],
                  ),
                ),
          ],
        ),
      ),
    );
  }
}
