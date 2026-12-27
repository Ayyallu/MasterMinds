import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/preferences.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/models.dart';
import '../auth/session.dart';
import 'staff_lists.dart';

/// What a College Admin sets for the college (US-96).
class CollegeSettings extends StatelessWidget {
  const CollegeSettings({super.key, required this.session});
  final SignedInStaff session;

  @override
  Widget build(BuildContext context) {
    Widget item(IconData icon, String text, String page) => ListTile(
      minTileHeight: 56,
      leading: Icon(icon),
      title: Text(context.tr(text)),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => context.push('/staff/college/$page'),
    );
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('app.collegeSettings'))),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Card(
              clipBehavior: Clip.antiAlias,
              child: Column(
                children: [
                  item(Icons.translate, 'langSettings.title', 'languages'),
                  if (session.me.chatColleges.contains(session.college.id))
                    item(Icons.forum_outlined, 'chatbot.title', 'chatbot'),
                  item(Icons.key_outlined, 'aiKeys.title', 'ai-keys'),
                  item(Icons.query_stats, 'adminLayout.aiUsage', 'ai-usage'),
                  item(Icons.history, 'adminAudit.auditLog', 'audit'),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}

final _collegeProvider = FutureProvider.autoDispose.family<College, String>(
  (ref, code) => ref.watch(authRepositoryProvider).college(code),
);

/// The languages people of the college can choose, and the default one.
class CollegeLanguages extends ConsumerStatefulWidget {
  const CollegeLanguages({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<CollegeLanguages> createState() => _CollegeLanguagesState();
}

class _CollegeLanguagesState extends ConsumerState<CollegeLanguages> {
  Set<String>? _on;
  String? _default;
  String? _error;
  bool _busy = false;

  Future<void> _save(College college, Set<String> on, String main) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final codes = [
      for (final code in languageNames.keys)
        if (on.contains(code)) code,
    ];
    try {
      await ref
          .read(sessionApiProvider)
          .put(
            '/institutions/${widget.session.college.id}/languages',
            body: {'enabled_languages': codes, 'default_language': main},
          );
      ref
          .read(languageProvider.notifier)
          .collegePicked(
            College(code: college.code, name: college.name, defaultLanguage: main, languages: codes),
          );
      ref.invalidate(_collegeProvider);
      if (mounted) showMessage(context, tr('langSettings.saved'));
    } on ApiException catch (e) {
      _error = e.message;
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) {
    final provider = _collegeProvider(widget.session.college.code);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('langSettings.title'))),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(provider),
          refresh: () => ref.refresh(provider.future),
          content: (college) {
            final on = _on ?? college.languages.toSet();
            final main = _default ?? college.defaultLanguage;
            return [
              Text(context.tr('langSettings.subtitle'), style: mutedText(context)),
              PageHeading(context.tr('langSettings.on')),
              Card(
                clipBehavior: Clip.antiAlias,
                child: Column(
                  children: [
                    for (final MapEntry(key: code, value: name) in languageNames.entries)
                      CheckboxListTile(
                        title: Text(name),
                        value: on.contains(code),
                        // The default one stays on, so one always is.
                        onChanged: _busy || code == main
                            ? null
                            : (tick) => setState(() => _on = tick! ? {...on, code} : ({...on}..remove(code))),
                      ),
                  ],
                ),
              ),
              ChoiceField<String>(
                label: context.tr('langSettings.default'),
                value: main,
                options: [
                  for (final MapEntry(key: code, value: name) in languageNames.entries)
                    if (on.contains(code)) (code, name),
                ],
                onChanged: _busy ? null : (code) => setState(() => _default = code),
              ),
              if (_error case final error?) Notice(error),
              SubmitButton(
                label: context.tr('langSettings.save'),
                busy: _busy,
                onPressed: () => _save(college, on, main),
              ),
            ];
          },
        ),
      ),
    );
  }
}
