import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';
import '../student/exam.dart';
import '../student/student_home.dart' show showTime;
import 'chat.dart';

/// Asking about a course or the college (US-80).
class ChatScreen extends ConsumerStatefulWidget {
  const ChatScreen({super.key, required this.session});
  final SignedInStudent session;

  @override
  ConsumerState<ChatScreen> createState() => _ChatScreenState();
}

class _ChatScreenState extends ConsumerState<ChatScreen> {
  late final AppLifecycleListener _lifecycle;
  final _question = TextEditingController();
  final _scroll = ScrollController();

  Student get _student => (userId: widget.session.me.id, collegeId: widget.session.college.id);
  ChatController get _chat => ref.read(chatProvider(_student).notifier);

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: () => _chat.check());
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    _question.dispose();
    _scroll.dispose();
    super.dispose();
  }

  Future<void> _ask() async {
    final text = _question.text.trim();
    if (text.isEmpty) return;
    _question.clear();
    final refused = await _chat.ask(text);
    if (mounted && refused != null && _question.text.isEmpty) _question.text = refused;
  }

  void _showLast() => WidgetsBinding.instance.addPostFrameCallback((_) {
    if (!mounted || !_scroll.hasClients) return;
    final end = _scroll.position.maxScrollExtent;
    MediaQuery.disableAnimationsOf(context)
        ? _scroll.jumpTo(end)
        : unawaited(
            _scroll.animateTo(end, duration: const Duration(milliseconds: 200), curve: Curves.easeOut),
          );
  });

  Future<void> _delete(ChatThread thread) async {
    final sure = await showDialog<bool>(
      context: context,
      builder: (context) => AlertDialog(
        title: Text(context.tr('chat.deleteTitle')),
        content: Text(context.tr('chat.deleteBody')),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(context.tr('app.cancel'))),
          FilledButton(
            style: FilledButton.styleFrom(
              backgroundColor: Theme.of(context).colorScheme.error,
              foregroundColor: Theme.of(context).colorScheme.onError,
            ),
            onPressed: () => Navigator.pop(context, true),
            child: Text(context.tr('chat.delete')),
          ),
        ],
      ),
    );
    if (sure == true && mounted) await _chat.delete(thread);
  }

  Future<void> _showThreads() async {
    final chosen = await showModalBottomSheet<ChatThread>(
      context: context,
      showDragHandle: true,
      builder: (context) => SafeArea(
        child: _Threads(
          student: _student,
          onDelete: (thread) {
            Navigator.pop(context);
            unawaited(_delete(thread));
          },
        ),
      ),
    );
    if (chosen != null && mounted) await _chat.open(chosen);
  }

  /// Asked again when another company answers.
  String _consent(ChatInfo info) => '${_student.userId}|${info.provider ?? ''}';

  Future<void> _agree(ChatInfo info) async {
    await ref.read(settingsProvider).setChatConsent(_consent(info));
    if (mounted) setState(() {});
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(chatProvider(_student));
    ref.listen(chatProvider(_student).select((s) => s.turns), (_, turns) {
      if (turns.isNotEmpty) _showLast();
    });
    final info = state.info;
    final agreed = info != null && ref.read(settingsProvider).chatConsent == _consent(info);
    final usable = info != null && info.topics.isNotEmpty;
    return Scaffold(
      appBar: AppBar(
        title: Text(context.tr('chat.title')),
        actions: [
          if (usable && agreed)
            IconButton(
              tooltip: context.tr('chat.previous'),
              icon: const Icon(Icons.history),
              onPressed: state.busy ? null : _showThreads,
            ),
          if (usable && agreed && !state.locked)
            IconButton(
              tooltip: context.tr('chat.new'),
              icon: const Icon(Icons.add_comment_outlined),
              onPressed: state.busy || state.turns.isEmpty ? null : () => _chat.startNew(state.about!),
            ),
        ],
      ),
      body: info == null
          ? _Loading(error: state.error, onRetry: _chat.load)
          : !usable
          ? PageColumn(children: [_Nothing(enabled: info.enabled)])
          : !agreed
          ? _Consent(provider: info.provider, onAgree: () => _agree(info))
          : SafeArea(
              child: Center(
                child: ConstrainedBox(
                  constraints: const BoxConstraints(maxWidth: 720),
                  child: Column(
                    children: [
                      Expanded(
                        child: ListView(
                          controller: _scroll,
                          padding: const EdgeInsets.all(16),
                          children: [
                            for (final child in _content(context, state, info))
                              Padding(padding: const EdgeInsets.only(bottom: 16), child: child),
                          ],
                        ),
                      ),
                      if (!state.locked) _box(context, state, info),
                    ],
                  ),
                ),
              ),
            ),
    );
  }

  List<Widget> _content(BuildContext context, ChatState state, ChatInfo info) {
    final college = state.about == aboutCollege;
    return [
      InputDecorator(
        decoration: InputDecoration(labelText: context.tr('chat.about')),
        child: DropdownButtonHideUnderline(
          child: DropdownButton<int>(
            value: state.about,
            isExpanded: true,
            itemHeight: null,
            items: [
              for (final topic in info.topics)
                DropdownMenuItem(
                  value: topic.about,
                  child: Text(
                    (topic.about == aboutCollege ? context.tr('chat.college') : topic.name) +
                        (topic.locked ? ' (${context.tr('chat.lockedShort')})' : ''),
                  ),
                ),
            ],
            onChanged: state.busy ? null : (about) => _chat.startNew(about!),
          ),
        ),
      ),
      if (state.locked)
        Notice(
          state.topic?.lockedUntil == null
              ? context.tr('chat.locked')
              : context.tr('chat.lockedUntil', {'when': showTime(context, state.topic!.lockedUntil!)}),
          isError: false,
        )
      else if (state.turns.isEmpty)
        IconLine(Icons.auto_awesome_outlined, context.tr(college ? 'chat.startCollege' : 'chat.start'))
      else
        for (final turn in state.turns)
          _Turn(
            key: ValueKey(turn.clientId),
            turn: turn,
            college: college,
            contact: info.contact,
            onRetry: state.busy ? null : () => _chat.retry(turn),
            onReport: state.busy
                ? null
                : () => showDialog<void>(
                    context: context,
                    builder: (_) => _Report(student: _student, turn: turn, college: college),
                  ),
          ),
      if (state.error case final error?) Notice(error),
      Text(
        context.tr('chat.notice'),
        style: Theme.of(context).textTheme.bodySmall
            ?.copyWith(color: Theme.of(context).colorScheme.onSurfaceVariant),
      ),
    ];
  }

  Widget _box(BuildContext context, ChatState state, ChatInfo info) {
    final scheme = Theme.of(context).colorScheme;
    return DecoratedBox(
      decoration: BoxDecoration(
        color: scheme.surface,
        border: Border(top: BorderSide(color: scheme.outlineVariant)),
      ),
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 12, 8, 8),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 4,
          children: [
            Expanded(
              child: TextField(
                controller: _question,
                minLines: 1,
                maxLines: 4,
                maxLength: ChatController.longestQuestion,
                textCapitalization: TextCapitalization.sentences,
                buildCounter: (_, {required currentLength, required isFocused, required maxLength}) => null,
                decoration: InputDecoration(
                  labelText: context.tr('chat.question'),
                  helperText: info.left > 0
                      ? context.tr('app.chatLeft', {'n': '${info.left}'})
                      : context.tr('chat.noneLeft', {
                          'when': info.resetsAt == null ? '' : showTime(context, info.resetsAt!),
                        }),
                  helperMaxLines: 4,
                ),
              ),
            ),
            ValueListenableBuilder(
              valueListenable: _question,
              builder: (context, value, _) => Padding(
                padding: const EdgeInsets.only(top: 4),
                child: IconButton.filled(
                  tooltip: context.tr('chat.ask'),
                  icon: const Icon(Icons.arrow_upward),
                  onPressed: state.busy || info.left <= 0 || value.text.trim().isEmpty ? null : _ask,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}

class _Loading extends StatelessWidget {
  const _Loading({required this.error, required this.onRetry});
  final String? error;
  final VoidCallback onRetry;

  @override
  Widget build(BuildContext context) => PageColumn(
    children: [
      if (error case final error?) ...[
        Notice(error),
        const SizedBox(height: 12),
        OutlinedButton(onPressed: onRetry, child: Text(context.tr('app.retry'))),
      ] else
        Center(child: CircularProgressIndicator(semanticsLabel: context.tr('common.loading'))),
    ],
  );
}

class _Nothing extends StatelessWidget {
  const _Nothing({required this.enabled});
  final bool enabled;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.start,
    spacing: 8,
    children: [
      Text(
        context.tr(enabled ? 'chat.noCourses' : 'chat.off'),
        style: Theme.of(context).textTheme.titleMedium,
      ),
      if (enabled) Text(context.tr('chat.noCoursesBody')),
    ],
  );
}

/// Nothing is sent before the student agrees.
class _Consent extends StatelessWidget {
  const _Consent({required this.provider, required this.onAgree});
  final String? provider;
  final VoidCallback onAgree;

  @override
  Widget build(BuildContext context) => PageColumn(
    children: [
      Semantics(
        header: true,
        child: Text(context.tr('app.chatConsentTitle'), style: Theme.of(context).textTheme.headlineSmall),
      ),
      const SizedBox(height: 12),
      Text(context.tr('app.chatConsentBody', {'provider': provider ?? context.tr('app.chatCompany')})),
      const SizedBox(height: 12),
      Text(context.tr('chat.notice')),
      const SizedBox(height: 24),
      FilledButton(onPressed: onAgree, child: Text(context.tr('app.chatAgree'))),
      const SizedBox(height: 8),
      TextButton(onPressed: () => context.go('/student'), child: Text(context.tr('app.cancel'))),
    ],
  );
}

class _Threads extends ConsumerWidget {
  const _Threads({required this.student, required this.onDelete});
  final Student student;
  final ValueChanged<ChatThread> onDelete;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    // Watched, so that chats an exam has closed leave the list.
    final threads = ref.watch(chatProvider(student).select((s) => s.threads));
    return ListView(
      shrinkWrap: true,
      children: [
        ListTile(
          title: Semantics(
            header: true,
            child: Text(context.tr('chat.previous'), style: Theme.of(context).textTheme.titleLarge),
          ),
        ),
        if (threads.isEmpty) ListTile(title: Text(context.tr('chat.nonePrevious'))),
        for (final thread in threads)
          ListTile(
            title: Text(thread.title, maxLines: 2, overflow: TextOverflow.ellipsis),
            subtitle: Text(
              [
                thread.course ?? context.tr('chat.college'),
                showTime(context, thread.lastUsed),
                if (thread.corrected) context.tr('chat.hasCorrection'),
              ].join(' · '),
            ),
            trailing: IconButton(
              tooltip: context.tr('chat.deleteNamed', {'title': thread.title}),
              icon: const Icon(Icons.delete_outline),
              onPressed: () => onDelete(thread),
            ),
            onTap: () => Navigator.pop(context, thread),
          ),
      ],
    );
  }
}

/// Shows exactly what is sent, and asks why (US-81).
class _Report extends ConsumerStatefulWidget {
  const _Report({required this.student, required this.turn, required this.college});
  final Student student;
  final ChatTurn turn;
  final bool college;

  @override
  ConsumerState<_Report> createState() => _ReportState();
}

class _ReportState extends ConsumerState<_Report> {
  final _reason = TextEditingController();
  bool _busy = false;
  String? _error;

  @override
  void dispose() {
    _reason.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    setState(() {
      _busy = true;
      _error = null;
    });
    final error = await ref
        .read(chatProvider(widget.student).notifier)
        .report(widget.turn, _reason.text.trim());
    if (mounted) {
      setState(() {
        _busy = false;
        _error = error;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    // Closes when the report has arrived, and when an exam takes the answer
    // off the screen.
    ref.listen(
      chatProvider(widget.student)
          .select((s) => s.turns.any((t) => t.clientId == widget.turn.clientId && !t.reported)),
      (_, open) {
        if (!open) Navigator.pop(context);
      },
    );
    final scheme = Theme.of(context).colorScheme;
    return AlertDialog(
      scrollable: true,
      title: Text(context.tr('chat.report')),
      content: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        spacing: 12,
        children: [
          Text(context.tr(widget.college ? 'chat.reportHelpCollege' : 'chat.reportHelp')),
          Semantics(
            container: true,
            label: context.tr('chat.reportCopy'),
            child: DecoratedBox(
              decoration: BoxDecoration(
                border: Border.all(color: scheme.outlineVariant),
                borderRadius: BorderRadius.circular(12),
              ),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  spacing: 8,
                  children: [
                    Text(widget.turn.question, style: Theme.of(context).textTheme.titleSmall),
                    MathText(widget.turn.answer),
                    for (final s in widget.turn.sources)
                      IconLine(Icons.description_outlined, '${s.title}, ${s.label}'),
                  ],
                ),
              ),
            ),
          ),
          TextField(
            controller: _reason,
            minLines: 2,
            maxLines: 5,
            maxLength: 500,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(labelText: context.tr('chat.reportReason')),
          ),
          if (_error case final error?) Notice(error),
        ],
      ),
      actions: [
        TextButton(onPressed: () => Navigator.pop(context), child: Text(context.tr('app.cancel'))),
        ValueListenableBuilder(
          valueListenable: _reason,
          builder: (context, value, _) => FilledButton(
            onPressed: _busy || value.text.trim().length < 3 ? null : _send,
            child: Text(context.tr('chat.reportSend')),
          ),
        ),
      ],
    );
  }
}

class _Turn extends StatelessWidget {
  const _Turn({
    super.key,
    required this.turn,
    required this.college,
    required this.contact,
    required this.onRetry,
    required this.onReport,
  });
  final ChatTurn turn;
  final bool college;
  final Contact? contact;
  final VoidCallback? onRetry;
  final VoidCallback? onReport;

  @override
  Widget build(BuildContext context) {
    final scheme = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 12,
      children: [
        Align(
          alignment: AlignmentDirectional.centerEnd,
          child: DecoratedBox(
            decoration: BoxDecoration(
              color: scheme.primaryContainer,
              borderRadius: BorderRadius.circular(16),
            ),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 14, vertical: 10),
              child: Text(
                turn.question,
                semanticsLabel: '${context.tr('chat.you')} ${turn.question}',
                style: TextStyle(color: scheme.onPrimaryContainer),
              ),
            ),
          ),
        ),
        Semantics(
          liveRegion: true,
          container: true,
          child: Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                spacing: 12,
                children: _reply(context),
              ),
            ),
          ),
        ),
      ],
    );
  }

  List<Widget> _reply(BuildContext context) => switch (turn.status) {
    TurnStatus.pending => [
      const ExcludeSemantics(child: LinearProgressIndicator()),
      Text(context.tr('chat.reading')),
    ],
    TurnStatus.answered => [
      MathText(turn.answer, style: Theme.of(context).textTheme.bodyLarge),
      for (final source in turn.sources) IconLine(Icons.description_outlined, _source(context, source)),
      if (turn.correction case final correction?) ...[
        const Divider(height: 8),
        Text(
          context.tr(college ? 'chat.correctionCollege' : 'chat.correction'),
          style: Theme.of(context).textTheme.titleSmall,
        ),
        MathText(correction, style: Theme.of(context).textTheme.bodyLarge),
      ] else if (turn.reported)
        IconLine(Icons.flag_outlined, context.tr('chat.reported'))
      else if (turn.id != null)
        TextButton.icon(
          icon: const Icon(Icons.flag_outlined),
          label: Text(context.tr('chat.report')),
          onPressed: onReport,
        ),
    ],
    TurnStatus.notFound => [
      Text(context.tr(college ? 'chat.notFoundCollege' : 'chat.notFound')),
      if (college) _ContactLines(contact),
    ],
    TurnStatus.personal => [
      Text(context.tr('chat.personal')),
      TextButton(onPressed: () => context.go('/student'), child: Text(context.tr('chat.personalLink'))),
    ],
    TurnStatus.declined => [Text(context.tr('chat.declined'))],
    TurnStatus.distress => [
      Text(context.tr('chat.distress')),
      _ContactLines(contact),
      Text(context.tr('chat.distressUrgent')),
    ],
    TurnStatus.failed => [
      Text(turn.error ?? context.tr('chat.notAnswered')),
      OutlinedButton(onPressed: onRetry, child: Text(context.tr('chat.retry'))),
    ],
  };

  static String _source(BuildContext context, ChatSource source) {
    final published = source.published?.toLocal();
    return [
      '${source.title}, ${source.label}',
      if (published != null)
        context.tr('chat.published', {
          'date': DateFormat.yMMMd(Localizations.localeOf(context).languageCode).format(published),
        }),
    ].join(', ');
  }
}

/// The college's phone and email, each a button.
class _ContactLines extends ConsumerWidget {
  const _ContactLines(this.contact);
  final Contact? contact;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final phone = contact?.phone, email = contact?.email;
    if (phone == null && email == null) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text(contact!.name, style: Theme.of(context).textTheme.titleSmall),
        if (phone != null)
          TextButton.icon(
            icon: const Icon(Icons.phone_outlined),
            label: Text(phone, textDirection: TextDirection.ltr),
            onPressed: () =>
                openAddress(context, ref, Uri(scheme: 'tel', path: phone.replaceAll(RegExp(r'[^+\d]'), ''))),
          ),
        if (email != null)
          TextButton.icon(
            icon: const Icon(Icons.mail_outline),
            label: Text(email, textDirection: TextDirection.ltr),
            onPressed: () => openAddress(context, ref, Uri(scheme: 'mailto', path: email)),
          ),
      ],
    );
  }
}
