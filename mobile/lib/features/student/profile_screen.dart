import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/preferences.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exam.dart';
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
    final language = ref.watch(languageProvider);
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
          if (language.options.length > 1) ...[
            _Choice(
              key: const Key('language'),
              label: context.tr('language.label'),
              value: language.code,
              options: {for (final code in language.options) code: languageNames[code]!},
              onChanged: (code) => _chooseLanguage(context, ref, code),
            ),
            const SizedBox(height: 16),
          ],
          _Choice(
            key: const Key('theme'),
            label: context.tr('theme.label'),
            value: ref.watch(themeProvider).name,
            options: {
              'system': context.tr('theme.system'),
              'light': context.tr('theme.light'),
              'dark': context.tr('theme.dark'),
            },
            onChanged: (name) => ref.read(themeProvider.notifier).choose(ThemeMode.values.byName(name)),
          ),
          const SizedBox(height: 24),
          const ReminderChoice(),
          const SizedBox(height: 24),
          OutlinedButton.icon(
            icon: const Icon(Icons.lock_outline),
            label: Text(context.tr('password.title')),
            onPressed: () => context.go('/student/password'),
          ),
        ],
      ),
    );
  }

  Future<void> _chooseLanguage(BuildContext context, WidgetRef ref, String code) async {
    final messenger = ScaffoldMessenger.of(context);
    try {
      await ref.read(languageProvider.notifier).choose(code);
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    }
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

class _Choice extends StatelessWidget {
  const _Choice({
    super.key,
    required this.label,
    required this.value,
    required this.options,
    required this.onChanged,
  });
  final String label;
  final String value;
  final Map<String, String> options;
  final ValueChanged<String> onChanged;

  @override
  Widget build(BuildContext context) => InputDecorator(
    decoration: InputDecoration(labelText: label),
    child: DropdownButtonHideUnderline(
      child: DropdownButton<String>(
        value: value,
        isExpanded: true,
        itemHeight: null,
        items: [
          for (final MapEntry(:key, :value) in options.entries)
            DropdownMenuItem(value: key, child: Text(value)),
        ],
        onChanged: (next) {
          if (next != null && next != value) onChanged(next);
        },
      ),
    ),
  );
}
