import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'actions.dart';
import 'staff.dart';
import 'staff_lists.dart';

const kindTexts = {
  'feature': 'ideas.kind.feature',
  'improvement': 'ideas.kind.improvement',
  'problem': 'ideas.kind.problem',
};
const areaTexts = {
  'exams': 'ideas.area.exams',
  'questions': 'ideas.area.questions',
  'results': 'ideas.area.results',
  'people': 'ideas.area.people',
  'courses': 'ideas.area.courses',
  'ai': 'ideas.area.ai',
  'app': 'ideas.area.app',
  'other': 'ideas.area.other',
};
const ideaStatusTexts = {
  'new': 'ideas.status.new',
  'under_review': 'ideas.status.under_review',
  'planned': 'ideas.status.planned',
  'done': 'ideas.status.done',
  'not_planned': 'ideas.status.not_planned',
};

List<(String, String)> ideaChoices(BuildContext context, Map<String, String> texts) => [
  for (final MapEntry(:key, :value) in texts.entries) (key, context.tr(value)),
];

/// A suggestion about MasterMinds, as its college, another college or the
/// Super Admin sees it; what the server leaves out is empty.
class Idea {
  Idea.fromJson(Map<String, Object?> j)
    : id = j['id']! as int,
      kind = j['kind']! as String,
      area = j['area'] as String?,
      title = j['title']! as String,
      text = j['text']! as String,
      status = j['status']! as String,
      answer = _some(j['answer']),
      note = _some(j['note']),
      author = j['author_name'] as String?,
      college = j['institution_name'] as String?,
      at = readTime(j['created_at']),
      isMine = j['mine'] as bool? ?? false,
      canWithdraw = j['can_withdraw'] as bool? ?? false,
      votes = j['votes'] as int? ?? 0,
      colleges = j['colleges'] as int? ?? 0,
      voted = j['voted'] as bool? ?? false,
      isOpen = j['open'] as bool? ?? false,
      shared = switch (j['shared']) {
        final Map<String, Object?> s => (
          title: s['title']! as String,
          text: s['text']! as String,
          answer: _some(s['answer']),
        ),
        _ => null,
      };

  final int id;
  final String kind;
  final String? area;
  final String title;
  final String text;
  final String status;
  final String? answer;
  final String? note;
  final String? author;
  final String? college;
  final DateTime? at;
  final bool isMine;
  final bool canWithdraw;
  final int votes;
  final int colleges;
  final bool voted;

  /// Whether it can be voted for.
  final bool isOpen;

  /// The text that all colleges see.
  final ({String title, String text, String? answer})? shared;

  static String? _some(Object? text) => text is String && text.isNotEmpty ? text : null;
}

/// The lines that every list shows.
List<Widget> ideaLines(BuildContext context, Idea idea, {List<String?> extra = const []}) => [
  Text(
    joinParts(context, [
      context.tr(kindTexts[idea.kind] ?? idea.kind),
      if (idea.area case final area?) context.tr(areaTexts[area] ?? area),
      for (final part in extra) ?part,
    ]),
    style: mutedText(context),
  ),
  Text(idea.text),
  if (idea.answer case final answer?) ...[
    Text(context.tr('ideas.answer'), style: mutedText(context)),
    Text(answer),
  ],
];

Widget ideaPill(BuildContext context, Idea idea) =>
    StatusPill(context.tr(ideaStatusTexts[idea.status] ?? idea.status), live: idea.status == 'planned');

final ideasProvider = FutureProvider.autoDispose.family<List<Idea>, String>(
  (ref, path) async => readJsonList(await ref.read(sessionApiProvider).get(path), Idea.fromJson),
);

/// Suggestions of this college, and the ideas that all colleges vote for
/// (US-116, US-117 and US-121).
class Suggestions extends ConsumerStatefulWidget {
  const Suggestions({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<Suggestions> createState() => _SuggestionsState();
}

class _SuggestionsState extends ConsumerState<Suggestions> with PageActions {
  bool _shared = false;

  String get _path => '/institutions/${widget.session.college.id}/suggestions';

  @override
  void reload() => ref.invalidate(ideasProvider);

  Future<void> _write() async {
    final result = await showDialog<Sent>(
      context: context,
      builder: (_) => _WriteDialog(send: (body) => api.post(_path, body: body)),
    );
    if (sent(result, done: 'ideas.sent')) setState(() => _shared = false);
  }

  Future<void> _withdraw(Idea idea) async {
    final yes = await askFirst(
      context,
      title: tr('ideas.withdrawTitle'),
      body: tr('ideas.withdrawText'),
      confirm: tr('ideas.withdraw'),
    );
    if (yes && mounted) {
      await act(idea.id, () => api.delete('$_path/${idea.id}'), done: 'ideas.withdrawn');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = ideasProvider(_shared ? '$_path/shared' : _path);
    return ListPage<Idea>(
      title: context.tr('ideas.nav'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/suggestions',
      empty: context.tr(_shared ? 'ideas.noneShared' : 'ideas.none'),
      add: (context.tr('ideas.new'), _write),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Text(context.tr('ideas.subtitle'), style: mutedText(context)),
          SegmentedButton<bool>(
            segments: [
              ButtonSegment(
                value: false,
                label: Text(context.tr(widget.session.isAdmin ? 'ideas.ours' : 'ideas.mine')),
              ),
              ButtonSegment(value: true, label: Text(context.tr('ideas.shared'))),
            ],
            selected: {_shared},
            onSelectionChanged: (chosen) => setState(() => _shared = chosen.single),
          ),
        ],
      ),
      row: (idea) => InfoCard(
        key: ValueKey(idea.id),
        title: idea.title,
        pill: ideaPill(context, idea),
        lines: [
          ...ideaLines(
            context,
            idea,
            extra: [if (!idea.isMine) idea.author, if (idea.at case final at?) showTime(context, at)],
          ),
          if (_shared) Text(context.tr('ideas.votes', {'n': '${idea.votes}'}), style: mutedText(context)),
        ],
        action: _shared
            ? (idea.isOpen ? _vote(context, idea) : null)
            : idea.canWithdraw
            ? OutlinedButton(
                onPressed: busy == null ? () => _withdraw(idea) : null,
                child: Text(context.tr('ideas.withdraw')),
              )
            : null,
      ),
    );
  }

  Widget _vote(BuildContext context, Idea idea) {
    final onPressed = busy != null
        ? null
        : () => act(idea.id, () => api.put('$_path/shared/${idea.id}/vote', body: {'voted': !idea.voted}));
    return Semantics(
      selected: idea.voted,
      child: idea.voted
          ? FilledButton.icon(
              onPressed: onPressed,
              icon: const Icon(Icons.check),
              label: Text(context.tr('ideas.voted')),
            )
          : OutlinedButton(onPressed: onPressed, child: Text(context.tr('ideas.vote'))),
    );
  }
}

class _WriteDialog extends StatefulWidget {
  const _WriteDialog({required this.send});
  final Future<Object?> Function(Map<String, Object?> body) send;

  @override
  State<_WriteDialog> createState() => _WriteDialogState();
}

class _WriteDialogState extends State<_WriteDialog> {
  /// The same when it is sent again, so a lost connection saves it once.
  final _id = newRequestKey();
  final _title = TextEditingController();
  final _text = TextEditingController();
  String _kind = 'feature';
  String? _area;

  @override
  void dispose() {
    _title.dispose();
    _text.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('ideas.new'),
    confirm: context.tr('ideas.send'),
    check: () => ideaProblem(_title.text, _text.text),
    send: () => widget.send({
      'client_id': _id,
      'kind': _kind,
      'area': _area,
      'title': _title.text.trim(),
      'text': _text.text.trim(),
    }),
    children: [
      ChoiceField<String>(
        label: context.tr('ideas.kind'),
        value: _kind,
        options: ideaChoices(context, kindTexts),
        onChanged: (kind) => setState(() => _kind = kind!),
      ),
      ChoiceField<String>(
        label: context.tr('ideas.area'),
        value: _area,
        none: context.tr('ideas.noArea'),
        options: ideaChoices(context, areaTexts),
        onChanged: (area) => setState(() => _area = area),
      ),
      IdeaFields(title: _title, text: _text, helper: context.tr('ideas.privacy')),
    ],
  );
}

String? ideaProblem(String title, String text) => title.trim().characters.length < 3
    ? tr('ideas.titleWrong')
    : text.trim().characters.length < 10
    ? tr('ideas.textWrong')
    : null;

class IdeaFields extends StatelessWidget {
  const IdeaFields({super.key, required this.title, required this.text, this.helper});
  final TextEditingController title;
  final TextEditingController text;
  final String? helper;

  @override
  Widget build(BuildContext context) => Column(
    spacing: 12,
    children: [
      TextField(
        controller: title,
        maxLength: 120,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(labelText: context.tr('ideas.titleLabel'), counterText: ''),
      ),
      LongField(controller: text, label: 'ideas.text', max: 2000, helper: helper),
    ],
  );
}

class LongField extends StatelessWidget {
  const LongField({super.key, required this.controller, required this.label, required this.max, this.helper});
  final TextEditingController controller;

  /// The key of its text.
  final String label;
  final int max;
  final String? helper;

  @override
  Widget build(BuildContext context) => TextField(
    controller: controller,
    maxLength: max,
    minLines: 3,
    maxLines: 8,
    textCapitalization: TextCapitalization.sentences,
    decoration: InputDecoration(
      labelText: context.tr(label),
      helperText: helper,
      helperMaxLines: 6,
      alignLabelWithHint: true,
    ),
  );
}
