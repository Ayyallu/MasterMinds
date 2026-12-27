import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'actions.dart';
import 'staff.dart';
import 'staff_lists.dart';
import 'try_chat.dart';
import 'upload_dialog.dart';

const _paused = {
  'questions': 'chatbot.pausedQuestions',
  'share': 'chatbot.pausedShare',
  'budget': 'chatbot.pausedBudget',
  'no_price': 'chatbot.pausedNoPrice',
  'no_key': 'chatbot.pausedNoKey',
};

typedef _Settings = ({
  bool available,
  bool enabled,
  List<({String course, int documents})> courses,
  int daily,
  int percent,
  int monthly,
  bool ownKey,
  int questions,
  String spent,
  String share,
  String? paused,
});

typedef _Document = ({int id, String title, String file, bool isReadable, DateTime? published});

final _settingsProvider = FutureProvider.autoDispose.family<_Settings, int>(
  (ref, college) async =>
      readJson(await ref.read(sessionApiProvider).get('/institutions/$college/chat/settings'), (j) {
        final limits = j['limits']! as Map<String, Object?>;
        final month = j['month']! as Map<String, Object?>;
        return (
          available: j['available']! as bool,
          enabled: j['enabled']! as bool,
          courses: [
            for (final c in (j['courses']! as List<Object?>).cast<Map<String, Object?>>())
              (course: '${c['code']} ${c['name']}', documents: c['documents']! as int),
          ],
          daily: limits['daily_limit']! as int,
          percent: limits['budget_percent']! as int,
          monthly: limits['monthly_questions']! as int,
          ownKey: month['own_key']! as bool,
          questions: month['questions']! as int,
          spent: '₹${month['spent_inr']}',
          share: '₹${month['share_inr']}',
          paused: month['paused'] as String?,
        );
      }),
);

final _documentsProvider = FutureProvider.autoDispose
    .family<({int maxBytes, List<_Document> documents}), int>(
      (ref, college) async => readJson(
        await ref.read(sessionApiProvider).get('/institutions/$college/chat/documents'),
        (j) => (
          maxBytes: j['max_bytes']! as int,
          documents: [
            for (final d in (j['documents']! as List<Object?>).cast<Map<String, Object?>>())
              (
                id: d['id']! as int,
                title: d['title']! as String,
                file: d['filename']! as String,
                isReadable: d['text_status'] == 'ready',
                published: readTime(d['published_at']),
              ),
          ],
        ),
      ),
    );

/// The chatbot of the college: on or off, its limits and documents about the
/// college (US-96). Only where the Super Admin made it available.
class ChatbotSettings extends ConsumerStatefulWidget {
  const ChatbotSettings({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<ChatbotSettings> createState() => _ChatbotSettingsState();
}

class _ChatbotSettingsState extends ConsumerState<ChatbotSettings> with PageActions {
  int get _college => widget.session.college.id;
  String get _path => '/institutions/$_college/chat';

  @override
  void reload() => ref
    ..invalidate(_settingsProvider)
    ..invalidate(_documentsProvider);

  Future<void> _switch(bool on) async {
    if (await askFirst(
      context,
      title: tr(on ? 'app.turnOnChat' : 'app.turnOffChat'),
      body: on ? '${tr('chatbot.onHelp')}\n\n${tr('app.testFirst')}' : tr('chatbot.offHelp'),
      confirm: tr(on ? 'chatbot.turnOn' : 'chatbot.turnOff'),
    )) {
      await act(
        'switch',
        () => api.put('$_path/settings', body: {'enabled': on}),
        done: on ? 'chatbot.turnedOn' : 'chatbot.turnedOff',
      );
    }
  }

  Future<void> _limits(_Settings s) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _LimitsDialog(
        settings: s,
        send: (body) => api.put('$_path/limits', body: body),
      ),
    ),
    done: 'chatbot.limitsSaved',
  );

  Future<void> _upload(int maxBytes) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => UploadDialog(
        title: tr('collegeDocs.upload'),
        help: tr('courseSyllabus.pdfOrPlainTextUp', {'maxMb': '${maxBytes ~/ (1024 * 1024)}'}),
        example: 'collegeDocs.example',
        maxBytes: maxBytes,
        send: (file) => api.upload('$_path/documents', file),
      ),
    ),
    done: 'collegeDocs.uploaded',
  );

  Future<Object?> _publish(_Document d, bool on) =>
      api.put('$_path/documents/${d.id}', body: {'published': on, 'no_exam_questions': on});

  Future<void> _askPublish(_Document d) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => ConfirmedDialog(
        title: tr('collegeDocs.publishTitle', {'title': d.title}),
        body: tr('collegeDocs.publishHelp'),
        tick: tr('collegeDocs.confirm'),
        confirm: tr('collegeDocs.publish'),
        send: () => _publish(d, true),
      ),
    ),
    done: 'app.saved',
  );

  Future<void> _delete(_Document d) async {
    if (await askFirst(
      context,
      title: tr('courseSyllabus.delete3', {'title': d.title}),
      body: tr('collegeDocs.deleteHelp'),
      confirm: tr('courseSyllabus.delete'),
    )) {
      await act(d.id, () => api.delete('$_path/documents/${d.id}'), done: 'app.deleted');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = _settingsProvider(_college);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('chatbot.title'))),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(provider),
          refresh: () {
            ref.invalidate(_documentsProvider);
            return ref.refresh(provider.future);
          },
          content: (s) => s.available
              ? [
                  if (_paused[s.paused] case final paused?) Notice(context.tr(paused)),
                  InfoCard(
                    title: context.tr('chatbot.status'),
                    pill: StatusPill(context.tr(s.enabled ? 'chatbot.on' : 'chatbot.off')),
                    lines: [Text(context.tr(s.enabled ? 'chatbot.onHelp' : 'chatbot.offHelp'))],
                    action: s.enabled
                        ? OutlinedButton(
                            onPressed: busy == null ? () => _switch(false) : null,
                            child: Text(context.tr('chatbot.turnOff')),
                          )
                        : FilledButton(
                            onPressed: busy == null ? () => _switch(true) : null,
                            child: Text(context.tr('chatbot.turnOn')),
                          ),
                  ),
                  InfoCard(
                    title: context.tr('chatbot.limits'),
                    lines: [
                      Text(
                        s.ownKey
                            ? tr('chatbot.monthQuestions', {'n': '${s.questions}', 'limit': '${s.monthly}'})
                            : tr('chatbot.monthSpend', {
                                'spent': s.spent,
                                'share': s.share,
                                'n': '${s.questions}',
                              }),
                      ),
                      Text('${context.tr('chatbot.dailyLimit')}: ${s.daily}'),
                      Text(
                        s.ownKey
                            ? '${context.tr('chatbot.monthlyQuestions')}: ${s.monthly}'
                            : '${context.tr('chatbot.budgetPercent')}: ${s.percent}',
                      ),
                    ],
                    action: OutlinedButton(
                      onPressed: busy == null ? () => _limits(s) : null,
                      child: Text(context.tr('courseOutcomes.edit')),
                    ),
                  ),
                  InfoCard(
                    title: context.tr('chatbot.courses'),
                    lines: [
                      if (s.courses.isEmpty) Text(context.tr('chatbot.noCourses')),
                      for (final c in s.courses) Text('${c.course}: ${c.documents}'),
                      Text(context.tr('chatbot.howToShare'), style: mutedText(context)),
                    ],
                  ),
                  ..._documents(context),
                ]
              : [Notice(context.tr('chatbot.notAvailable'), isError: false)],
        ),
      ),
    );
  }

  List<Widget> _documents(BuildContext context) {
    final state = ref.watch(_documentsProvider(_college));
    final list = state.value;
    final language = Localizations.localeOf(context).languageCode;
    return [
      PageHeading(context.tr('collegeDocs.title')),
      Text(context.tr('collegeDocs.help'), style: mutedText(context)),
      if (state.error case final ApiException error) Notice(error.message),
      if (list == null && state.isLoading) const PageLoading(),
      if (list != null) ...[
        if (list.documents.isEmpty) Text(context.tr('collegeDocs.none'), style: mutedText(context)),
        for (final d in list.documents)
          InfoCard(
            key: ValueKey(d.id),
            title: d.title,
            pill: StatusPill(switch (d.published) {
              final at? => context.tr('collegeDocs.publishedOn', {
                'date': DateFormat.yMMMd(language).format(at.toLocal()),
              }),
              null => context.tr(d.isReadable ? 'collegeDocs.notPublished' : 'courseSyllabus.noTextFound'),
            }),
            menu: MoreMenu({
              if (d.published != null)
                'collegeDocs.unpublish': () => act(d.id, () => _publish(d, false), done: 'app.saved')
              else if (d.isReadable)
                'collegeDocs.publish': () => _askPublish(d),
              'courseSyllabus.delete': () => _delete(d),
            }, enabled: busy == null),
            lines: [Text(d.file, style: mutedText(context))],
          ),
        OutlinedButton.icon(
          icon: const Icon(Icons.upload_file_outlined),
          onPressed: busy == null ? () => _upload(list.maxBytes) : null,
          label: Text(context.tr('collegeDocs.upload')),
        ),
        if (list.documents.any((d) => d.published != null)) TryChat(path: '$_path/try'),
      ],
    ];
  }
}

class _LimitsDialog extends StatefulWidget {
  const _LimitsDialog({required this.settings, required this.send});
  final _Settings settings;
  final Future<void> Function(Map<String, int>) send;

  @override
  State<_LimitsDialog> createState() => _LimitsDialogState();
}

class _LimitsDialogState extends State<_LimitsDialog> {
  late final _daily = TextEditingController(text: '${widget.settings.daily}');
  late final _percent = TextEditingController(text: '${widget.settings.percent}');
  late final _monthly = TextEditingController(text: '${widget.settings.monthly}');

  @override
  void dispose() {
    _daily.dispose();
    _percent.dispose();
    _monthly.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('chatbot.limits'),
    confirm: context.tr('chatbot.saveLimits'),
    check: () =>
        wholeNumberProblem(tr('chatbot.dailyLimit'), _daily.text, max: 200) ??
        (widget.settings.ownKey
            ? wholeNumberProblem(tr('chatbot.monthlyQuestions'), _monthly.text)
            : wholeNumberProblem(tr('chatbot.budgetPercent'), _percent.text, max: 100)),
    send: () => widget.send({
      'daily_limit': int.parse(_daily.text),
      'budget_percent': widget.settings.ownKey ? widget.settings.percent : int.parse(_percent.text),
      'monthly_questions': widget.settings.ownKey ? int.parse(_monthly.text) : widget.settings.monthly,
    }),
    children: [
      NumberField(label: context.tr('chatbot.dailyLimit'), controller: _daily),
      if (widget.settings.ownKey)
        NumberField(
          label: context.tr('chatbot.monthlyQuestions'),
          controller: _monthly,
          helper: context.tr('chatbot.monthlyQuestionsHint'),
        )
      else
        NumberField(
          label: context.tr('chatbot.budgetPercent'),
          controller: _percent,
          helper: context.tr('chatbot.budgetPercentHint'),
        ),
    ],
  );
}
