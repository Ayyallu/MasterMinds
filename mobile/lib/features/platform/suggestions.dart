import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../staff/actions.dart';
import '../staff/staff_lists.dart';
import '../staff/suggestions.dart';
import 'platform.dart';

typedef IdeaFilter = ({String? status, String? kind, String? area, bool byVotes, String word, int page});
typedef IdeaPage = ({List<Idea> items, int total, int page, int pages, int fresh});

final allIdeasProvider = FutureProvider.autoDispose.family<IdeaPage, IdeaFilter>(
  (ref, f) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get(
          '/admin/suggestions',
          query: {
            'status': ?f.status,
            'kind': ?f.kind,
            'area': ?f.area,
            if (f.word.isNotEmpty) 'q': f.word,
            'sort': f.byVotes ? 'votes' : 'newest',
            'page': '${f.page}',
          },
        ),
    (j) => (
      items: [for (final row in rowsOf(j['items'])) Idea.fromJson(row)],
      total: j['total']! as int,
      page: j['page']! as int,
      pages: j['pages']! as int,
      fresh: j['new']! as int,
    ),
  ),
);

/// Suggestions of all colleges: decide, answer, share and delete (US-118).
class PlatformSuggestions extends ConsumerStatefulWidget {
  const PlatformSuggestions({super.key});

  @override
  ConsumerState<PlatformSuggestions> createState() => _PlatformSuggestionsState();
}

class _PlatformSuggestionsState extends ConsumerState<PlatformSuggestions> with PageActions {
  final _word = TextEditingController();
  String? _status;
  String? _kind;
  String? _area;
  bool _byVotes = false;
  String _asked = '';
  int _page = 1;

  @override
  void dispose() {
    _word.dispose();
    super.dispose();
  }

  @override
  void reload() => ref
    ..invalidate(allIdeasProvider)
    ..invalidate(platformBoardProvider);

  void _choose(VoidCallback change) => setState(() {
    change();
    _page = 1;
  });

  Future<void> _answer(Idea idea) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _AnswerDialog(
        idea: idea,
        send: (body) => api.put('/admin/suggestions/${idea.id}', body: body),
      ),
    ),
    done: 'ideas.saved',
  );

  Future<void> _share(Idea idea) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _ShareDialog(
        idea: idea,
        send: (body) => api.put('/admin/suggestions/${idea.id}/share', body: body),
      ),
    ),
    done: 'ideas.nowShared',
  );

  Future<void> _remove(Idea idea, {required bool all}) async {
    final yes = await askFirst(
      context,
      title: tr(all ? 'ideas.deleteTitle' : 'ideas.unshare'),
      body: tr(all ? 'ideas.deleteText' : 'ideas.unshareText'),
      confirm: tr(all ? 'ideas.delete' : 'ideas.unshare'),
    );
    if (yes && mounted) {
      await act(
        idea.id,
        () => api.delete('/admin/suggestions/${idea.id}${all ? '' : '/share'}'),
        done: all ? 'ideas.deleted' : 'ideas.unshared',
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = allIdeasProvider((
      status: _status,
      kind: _kind,
      area: _area,
      byVotes: _byVotes,
      word: _asked,
      page: _page,
    ));
    final state = ref.watch(provider);
    final found = state.value;
    ChoiceField<String> pick(
      String label,
      String? value,
      Map<String, String> texts,
      ValueChanged<String?> set,
    ) => ChoiceField<String>(
      label: context.tr(label),
      value: value,
      none: context.tr('ideas.any'),
      options: ideaChoices(context, texts),
      onChanged: (v) => _choose(() => set(v)),
    );
    return ListPage<Idea>(
      title: context.tr('ideas.nav'),
      state: state.whenData((f) => f.items),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/suggestions',
      empty: context.tr('ideas.nothingFound'),
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          TextField(
            controller: _word,
            maxLength: 100,
            textInputAction: TextInputAction.search,
            onSubmitted: (word) => _choose(() => _asked = word.trim()),
            decoration: InputDecoration(
              labelText: context.tr('ideas.search'),
              counterText: '',
              suffixIcon: IconButton(
                tooltip: context.tr('ideas.find'),
                icon: const Icon(Icons.search),
                onPressed: () => _choose(() => _asked = _word.text.trim()),
              ),
            ),
          ),
          pick('ideas.status', _status, ideaStatusTexts, (v) => _status = v),
          pick('ideas.kind', _kind, kindTexts, (v) => _kind = v),
          pick('ideas.area', _area, areaTexts, (v) => _area = v),
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(context.tr('ideas.mostVotes')),
            value: _byVotes,
            onChanged: (on) => _choose(() => _byVotes = on),
          ),
          if (found != null)
            Text(
              context.tr('ideas.count', {'n': '${found.total}', 'fresh': '${found.fresh}'}),
              style: mutedText(context),
            ),
        ],
      ),
      footer: found == null || found.pages < 2
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                Text(
                  context.tr('ideas.page', {'page': '${found.page}', 'pages': '${found.pages}'}),
                  textAlign: TextAlign.center,
                  style: mutedText(context),
                ),
                ButtonRow([
                  OutlinedButton(
                    onPressed: _page > 1 ? () => setState(() => _page--) : null,
                    child: Text(context.tr('ideas.previous')),
                  ),
                  OutlinedButton(
                    onPressed: _page < found.pages ? () => setState(() => _page++) : null,
                    child: Text(context.tr('ideas.next')),
                  ),
                ]),
              ],
            ),
      row: (idea) => InfoCard(
        key: ValueKey(idea.id),
        title: idea.title,
        pill: ideaPill(context, idea),
        menu: MoreMenu({
          idea.shared == null ? 'ideas.share' : 'ideas.changeShared': () => _share(idea),
          if (idea.shared != null) 'ideas.unshare': () => _remove(idea, all: false),
          'ideas.delete': () => _remove(idea, all: true),
        }, enabled: busy == null),
        lines: [
          ...ideaLines(
            context,
            idea,
            extra: [idea.college, idea.author, if (idea.at case final at?) showTime(context, at)],
          ),
          if (idea.note case final note?) ...[
            Text(context.tr('ideas.note'), style: mutedText(context)),
            Text(note),
          ],
          if (idea.shared != null)
            IconLine(
              Icons.public,
              joinParts(context, [
                context.tr('ideas.isShared'),
                context.tr('ideas.votes', {'n': '${idea.votes}'}),
                context.tr('ideas.fromColleges', {'n': '${idea.colleges}'}),
              ]),
            ),
        ],
        action: OutlinedButton(
          onPressed: busy == null ? () => _answer(idea) : null,
          child: Text(context.tr('ideas.decide')),
        ),
      ),
    );
  }
}

typedef _Send = Future<Object?> Function(Map<String, Object?> body);

class _AnswerDialog extends StatefulWidget {
  const _AnswerDialog({required this.idea, required this.send});
  final Idea idea;
  final _Send send;

  @override
  State<_AnswerDialog> createState() => _AnswerDialogState();
}

class _AnswerDialogState extends State<_AnswerDialog> {
  late String _status = widget.idea.status;
  late final _answer = TextEditingController(text: widget.idea.answer);
  late final _note = TextEditingController(text: widget.idea.note);

  @override
  void dispose() {
    _answer.dispose();
    _note.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('ideas.decide'),
    confirm: context.tr('ideas.save'),
    check: () => _status == 'not_planned' && _answer.text.trim().isEmpty ? tr('ideas.reasonNeeded') : null,
    send: () => widget.send({'status': _status, 'answer': _answer.text.trim(), 'note': _note.text.trim()}),
    children: [
      Text(widget.idea.title),
      ChoiceField<String>(
        label: context.tr('ideas.status'),
        value: _status,
        options: ideaChoices(context, ideaStatusTexts),
        onChanged: (status) => setState(() => _status = status!),
      ),
      LongField(
        controller: _answer,
        label: 'ideas.answer',
        max: 1000,
        helper: context.tr('ideas.answerHint'),
      ),
      LongField(controller: _note, label: 'ideas.note', max: 1000, helper: context.tr('ideas.noteHint')),
    ],
  );
}

class _ShareDialog extends StatefulWidget {
  const _ShareDialog({required this.idea, required this.send});
  final Idea idea;
  final _Send send;

  @override
  State<_ShareDialog> createState() => _ShareDialogState();
}

class _ShareDialogState extends State<_ShareDialog> {
  late final _title = TextEditingController(text: widget.idea.shared?.title ?? widget.idea.title);
  late final _text = TextEditingController(text: widget.idea.shared?.text ?? widget.idea.text);
  late final _answer = TextEditingController(
    text: widget.idea.shared == null ? widget.idea.answer : widget.idea.shared!.answer,
  );

  @override
  void dispose() {
    _title.dispose();
    _text.dispose();
    _answer.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('ideas.share'),
    confirm: context.tr('ideas.share'),
    check: () => ideaProblem(_title.text, _text.text),
    send: () =>
        widget.send({'title': _title.text.trim(), 'text': _text.text.trim(), 'answer': _answer.text.trim()}),
    children: [
      Notice(context.tr('ideas.shareCheck'), isError: false),
      IdeaFields(title: _title, text: _text),
      LongField(controller: _answer, label: 'ideas.publicAnswer', max: 1000),
    ],
  );
}
