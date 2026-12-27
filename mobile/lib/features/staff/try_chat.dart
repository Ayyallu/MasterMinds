import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';

const _noAnswer = {
  'not_found': 'tryChat.notFound',
  'distress': 'tryChat.distress',
  'declined': 'tryChat.declined',
  'personal': 'tryChat.personal',
};

/// Where an answer comes from, as "title, page".
String sourcesText(Object? sources) => [
  for (final s in (sources as List<Object?>? ?? const []).cast<Map<String, Object?>>())
    '${s['title']}, ${s['label']}',
].join('; ');

/// Staff ask the chatbot a question as students would (US-91). Nothing is
/// saved; the cost counts.
class TryChat extends ConsumerStatefulWidget {
  const TryChat({super.key, required this.path});
  final String path;

  @override
  ConsumerState<TryChat> createState() => _TryChatState();
}

class _TryChatState extends ConsumerState<TryChat> {
  final _question = TextEditingController();
  ({String status, String answer, String sources})? _reply;
  String? _error;
  bool _busy = false;

  @override
  void dispose() {
    _question.dispose();
    super.dispose();
  }

  Future<void> _ask() async {
    final question = _question.text.trim();
    if (question.isEmpty) return;
    FocusScope.of(context).unfocus();
    setState(() {
      _busy = true;
      _error = _reply = null;
    });
    try {
      final answer = await ref
          .read(sessionApiProvider)
          .send('POST', widget.path, body: {'question': question}, timeout: const Duration(seconds: 75));
      _reply = readJson(
        answer,
        (j) => (
          status: j['status']! as String,
          answer: j['answer'] as String? ?? '',
          sources: sourcesText(j['sources']),
        ),
      );
    } on ApiException catch (e) {
      _error = e.message;
    }
    if (mounted) setState(() => _busy = false);
  }

  @override
  Widget build(BuildContext context) => InfoCard(
    title: context.tr('tryChat.title'),
    lines: [
      const SizedBox(height: 4),
      TextField(
        controller: _question,
        minLines: 2,
        maxLines: 5,
        maxLength: 1000,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('app.testQuestion'),
          helperText: context.tr('tryChat.hint'),
          helperMaxLines: 4,
          counterText: '',
        ),
      ),
      if (_error case final error?) Notice(error),
      if (_reply case final reply?)
        Semantics(
          liveRegion: true,
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 8,
            children: [
              if (reply.status == 'answered') ...[
                MathText(reply.answer),
                Text(context.tr('tryChat.from', {'pages': reply.sources}), style: mutedText(context)),
              ] else
                Notice(context.tr(_noAnswer[reply.status] ?? 'tryChat.failed'), isError: false),
            ],
          ),
        ),
    ],
    action: SubmitButton(label: context.tr('tryChat.ask'), busy: _busy, onPressed: _ask),
  );
}
