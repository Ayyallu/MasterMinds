import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/preferences.dart';
import '../../core/strings.dart';

/// Language and theme (US-72), for students and staff.
class ScreenChoices extends ConsumerWidget {
  const ScreenChoices({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final language = ref.watch(languageProvider);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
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
      ],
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
