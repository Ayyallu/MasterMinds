import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'actions.dart';
import 'staff_lists.dart';

/// A provider and what is known of its saved key: never the key itself.
typedef ProviderKey = ({
  String provider,
  String label,
  String defaultModel,
  bool saved,
  String? last4,
  String? model,
  String? chatModel,
  String? scanModel,
  bool inUse,
  bool? works,
});

typedef KeyState = ({
  bool canSave,
  bool allowed,
  bool chat,
  bool priced,
  bool chatPriced,
  bool scanPriced,
  String active,
  String activeModel,
  String source,
  List<ProviderKey> keys,
  List<({int id, String name, String code, bool allowed, String? provider, String? model})> colleges,
});

/// The keys at `/admin/ai/keys` or `/institutions/{id}/ai/keys`.
final aiKeysProvider = FutureProvider.autoDispose.family<KeyState, String>(
  (ref, path) async => readJson(await ref.read(sessionApiProvider).get(path), (j) {
    final active = j['active']! as Map<String, Object?>;
    return (
      canSave: j['can_save']! as bool,
      allowed: j['allowed'] as bool? ?? true,
      chat: j['chat_available'] as bool? ?? false,
      priced: j['active_priced'] as bool? ?? true,
      chatPriced: j['chat_priced'] as bool? ?? true,
      scanPriced: j['scan_priced'] as bool? ?? true,
      active: active['provider']! as String,
      activeModel: active['model']! as String,
      source: active['source']! as String,
      keys: [
        for (final k in (j['keys']! as List<Object?>).cast<Map<String, Object?>>())
          (
            provider: k['provider']! as String,
            label: k['label']! as String,
            defaultModel: k['default_model']! as String,
            saved: k['saved']! as bool,
            last4: k['last4'] as String?,
            model: k['model'] as String?,
            chatModel: k['chat_model'] as String?,
            scanModel: k['scan_model'] as String?,
            inUse: k['in_use']! as bool,
            works: k['test_ok'] as bool?,
          ),
      ],
      colleges: [
        for (final c in (j['colleges'] as List<Object?>? ?? const []).cast<Map<String, Object?>>())
          (
            id: c['institution_id']! as int,
            name: c['name']! as String,
            code: c['code']! as String,
            allowed: c['allowed']! as bool,
            provider: c['provider'] as String?,
            model: c['model'] as String?,
          ),
      ],
    );
  }),
);

/// Adds, tests and removes AI keys: the college's own (US-96) or those of the
/// platform (US-100). A typed key is only in the dialog and never stored.
class AiKeys extends ConsumerStatefulWidget {
  const AiKeys({super.key, required this.path, this.isPlatform = false});
  final String path;
  final bool isPlatform;

  @override
  ConsumerState<AiKeys> createState() => _AiKeysState();
}

class _AiKeysState extends ConsumerState<AiKeys> with PageActions {
  ({bool ok, String text})? _tested;

  @override
  void reload() => ref.invalidate(aiKeysProvider);

  Future<void> _test(ProviderKey k) async {
    setState(() => _tested = null);
    final answer = await act(
      k.provider,
      () => api.send('POST', '${widget.path}/${k.provider}/test', timeout: const Duration(seconds: 75)),
    );
    if (answer is! Map<String, Object?> || !mounted) return;
    final ok = answer['ok'] == true;
    setState(
      () => _tested = (
        ok: ok,
        text: ok
            ? tr('aiKeys.testOk', {'label': k.label})
            : tr('aiKeys.testFailed', {'label': k.label, 'message': '${answer['message'] ?? ''}'}),
      ),
    );
  }

  Future<void> _edit(ProviderKey k, {required bool chat}) async {
    final done = sent(
      await showDialog<Sent>(
        context: context,
        builder: (_) => _KeyDialog(
          item: k,
          chat: chat,
          send: (body) => api.put('${widget.path}/${k.provider}', body: body),
          models: (key) async => readJson(
            await api.post('${widget.path}/${k.provider}/models', body: {'api_key': key}),
            (j) => (j['models']! as List<Object?>).cast<String>(),
          ),
        ),
      ),
      done: 'app.saved',
    );
    if (done && mounted) await _test(k);
  }

  Future<void> _remove(ProviderKey k) async {
    if (await askFirst(
      context,
      title: tr('aiKeys.removeTitle', {'label': k.label}),
      body: tr(
        !k.inUse
            ? 'aiKeys.removeUnused'
            : widget.isPlatform
            ? 'aiKeys.removePlatform'
            : 'aiKeys.removeCollege',
      ),
      confirm: tr('aiKeys.remove'),
    )) {
      if (mounted) setState(() => _tested = null);
      await act(k.provider, () => api.delete('${widget.path}/${k.provider}'), done: 'app.deleted');
    }
  }

  Future<void> _allow(int college, bool allowed) => act(
    'college$college',
    () => api.put('${widget.path}/colleges/$college', body: {'allowed': allowed}),
    done: 'app.saved',
  );

  @override
  Widget build(BuildContext context) {
    final provider = aiKeysProvider(widget.path);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('aiKeys.title'))),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(provider),
          refresh: () => ref.refresh(provider.future),
          content: (s) => [
            Text(
              context.tr(widget.isPlatform ? 'aiKeys.subtitlePlatform' : 'aiKeys.subtitleCollege'),
              style: mutedText(context),
            ),
            if (!s.allowed)
              Notice(context.tr('aiKeys.notAllowed'), isError: false)
            else if (!s.canSave)
              Notice(
                context.tr(widget.isPlatform ? 'app.keysNotReady' : 'aiKeys.notReadyCollege'),
                isError: false,
              ),
            InfoCard(
              title: context.tr('aiKeys.nowUsing'),
              lines: [
                Text(s.active == 'mock' ? context.tr('aiKeys.demo') : '${_label(s)}\n${s.activeModel}'),
                Text(
                  context.tr(switch (s.source) {
                    'college' => 'aiKeys.sourceCollege',
                    _ when !widget.isPlatform => 'aiKeys.sourceShared',
                    'platform' => 'aiKeys.sourcePortal',
                    _ => 'aiKeys.sourceServer',
                  }),
                  style: mutedText(context),
                ),
              ],
            ),
            if (!s.priced) Notice(context.tr('aiKeys.noPrice')),
            if (s.chat && !s.chatPriced) Notice(context.tr('aiKeys.noChatPrice')),
            if (s.priced && !s.scanPriced) Notice(context.tr('aiKeys.noScanPrice')),
            if (_tested case final tested?) Notice(tested.text, isError: !tested.ok),
            PageHeading(context.tr(widget.isPlatform ? 'aiKeys.platformKeys' : 'aiKeys.ownKeys')),
            for (final k in s.keys) _card(context, s, k),
            if (widget.isPlatform) ...[
              PageHeading(context.tr('aiKeys.colleges')),
              Text(context.tr('aiKeys.collegesHint'), style: mutedText(context)),
              for (final c in s.colleges)
                Card(
                  child: SwitchListTile(
                    title: Text('${c.name} (${c.code})'),
                    subtitle: Text(
                      c.provider == null ? context.tr('aiKeys.none') : '${c.provider} ${c.model ?? ''}',
                    ),
                    value: c.allowed,
                    onChanged: busy == null ? (on) => _allow(c.id, on) : null,
                  ),
                ),
            ],
          ],
        ),
      ),
    );
  }

  String _label(KeyState s) => s.keys.where((k) => k.provider == s.active).firstOrNull?.label ?? s.active;

  Widget _card(BuildContext context, KeyState s, ProviderKey k) => InfoCard(
    key: ValueKey(k.provider),
    title: k.label,
    pill: k.saved ? StatusPill(context.tr(k.inUse && s.allowed ? 'aiKeys.inUse' : 'aiKeys.notInUse')) : null,
    menu: k.saved
        ? MoreMenu({
            if (s.allowed && s.canSave) 'aiKeys.edit': () => _edit(k, chat: s.chat),
            'aiKeys.remove': () => _remove(k),
          }, enabled: busy == null)
        : null,
    lines: [
      Text(
        k.saved ? context.tr('aiKeys.endsIn', {'last4': k.last4 ?? ''}) : context.tr('aiKeys.notAdded'),
        style: mutedText(context),
      ),
      if (k.saved && k.model != null) Text(k.model!),
      if (s.chat && k.chatModel != null)
        Text(context.tr('aiKeys.chatUses', {'model': k.chatModel!}), style: mutedText(context)),
      if (k.scanModel case final model?)
        Text(context.tr('aiKeys.scanUses', {'model': model}), style: mutedText(context)),
      if (k.works case final works?)
        IconLine(
          works ? Icons.check_circle_outline : Icons.error_outline,
          context.tr(works ? 'aiKeys.works' : 'aiKeys.lastTestFailed'),
        ),
    ],
    action: !s.allowed
        ? null
        : OutlinedButton(
            onPressed: busy != null || !k.saved && !s.canSave
                ? null
                : () => k.saved ? _test(k) : _edit(k, chat: s.chat),
            child: Text(
              context.tr(
                busy == k.provider
                    ? 'common.loading'
                    : k.saved
                    ? 'aiKeys.test'
                    : 'aiKeys.add',
              ),
            ),
          ),
  );
}

class _KeyDialog extends StatefulWidget {
  const _KeyDialog({required this.item, required this.chat, required this.send, required this.models});
  final ProviderKey item;
  final bool chat;
  final Future<void> Function(Map<String, Object?>) send;
  final Future<List<String>> Function(String? key) models;

  @override
  State<_KeyDialog> createState() => _KeyDialogState();
}

class _KeyDialogState extends State<_KeyDialog> {
  final _key = TextEditingController();
  late final _model = TextEditingController(text: widget.item.model ?? widget.item.defaultModel);
  late final _chatModel = TextEditingController(text: widget.item.chatModel ?? '');
  late final _scanModel = TextEditingController(text: widget.item.scanModel ?? '');
  late bool _inUse = !widget.item.saved || widget.item.inUse;
  bool _loading = false;
  String? _error;

  @override
  void dispose() {
    _key
      ..clear()
      ..dispose();
    _model.dispose();
    _chatModel.dispose();
    _scanModel.dispose();
    super.dispose();
  }

  String? get _typed => _key.text.trim().isEmpty ? null : _key.text.trim();

  Future<void> _pick(TextEditingController field) async {
    setState(() {
      _loading = true;
      _error = null;
    });
    List<String>? models;
    try {
      models = await widget.models(_typed);
    } on ApiException catch (e) {
      _error = e.message;
    }
    if (!mounted) return;
    setState(() => _loading = false);
    if (models == null) return;
    final model = await pickOne(context, title: tr('app.pickModel'), items: models, label: (m) => m);
    if (model != null) field.text = model;
  }

  @override
  Widget build(BuildContext context) {
    final hasKey = widget.item.saved || _typed != null;
    Widget model(TextEditingController field, String label, String hint) => TextField(
      controller: field,
      autocorrect: false,
      maxLength: 200,
      decoration: InputDecoration(
        labelText: context.tr(label),
        helperText: context.tr(hint),
        helperMaxLines: 3,
        counterText: '',
        suffixIcon: IconButton(
          tooltip: context.tr('aiKeys.loadModels'),
          icon: const Icon(Icons.list),
          onPressed: hasKey && !_loading ? () => _pick(field) : null,
        ),
      ),
    );
    return FormDialog(
      title: context.tr('aiKeys.dialogTitle', {'label': widget.item.label}),
      confirm: context.tr('aiKeys.saveAndTest'),
      check: () {
        if (!hasKey) return tr('aiKeys.enterKey');
        return _model.text.trim().isEmpty ? tr('aiKeys.enterModel') : null;
      },
      send: () => widget.send({
        'api_key': _typed,
        'model': _model.text.trim(),
        'in_use': _inUse,
        if (widget.chat) 'chat_model': _chatModel.text.trim(),
        'scan_model': _scanModel.text.trim(),
      }),
      children: [
        // Not a password field: the phone must not offer to keep it.
        TextField(
          controller: _key,
          obscureText: true,
          autocorrect: false,
          enableSuggestions: false,
          enableIMEPersonalizedLearning: false,
          autofillHints: null,
          onChanged: (_) => setState(() {}),
          decoration: InputDecoration(
            labelText: context.tr('aiKeys.apiKey'),
            helperText: widget.item.saved
                ? context.tr('aiKeys.keepHint', {'last4': widget.item.last4 ?? ''})
                : context.tr('aiKeys.keyHint'),
            helperMaxLines: 3,
          ),
        ),
        model(_model, 'aiKeys.model', 'aiKeys.modelHint'),
        if (widget.chat) model(_chatModel, 'aiKeys.chatModel', 'aiKeys.chatModelHint'),
        model(_scanModel, 'aiKeys.scanModel', 'aiKeys.scanModelHint'),
        if (_loading) const LinearProgressIndicator(),
        if (_error case final error?) Notice(error),
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(context.tr('aiKeys.useIt')),
          value: _inUse,
          onChanged: (on) => setState(() => _inUse = on),
        ),
      ],
    );
  }
}
