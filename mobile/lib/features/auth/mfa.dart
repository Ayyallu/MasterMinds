import 'dart:convert';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'password_screens.dart';
import 'session.dart';
import 'sign_out_button.dart';

/// A code of the authenticator app, or a recovery code.
class CodeField extends StatelessWidget {
  const CodeField({
    super.key,
    required this.controller,
    required this.label,
    required this.hint,
    this.isRecovery = false,
    this.enabled = true,
    this.onSubmitted,
  });
  final TextEditingController controller;
  final String label;
  final String hint;
  final bool isRecovery;
  final bool enabled;
  final VoidCallback? onSubmitted;

  @override
  Widget build(BuildContext context) => TextField(
    controller: controller,
    enabled: enabled,
    autofocus: true,
    autocorrect: false,
    enableSuggestions: false,
    textDirection: TextDirection.ltr,
    keyboardType: isRecovery ? TextInputType.visiblePassword : TextInputType.number,
    autofillHints: isRecovery ? null : const [AutofillHints.oneTimeCode],
    maxLength: isRecovery ? 32 : 8,
    decoration: InputDecoration(labelText: label, helperText: hint, helperMaxLines: 3, counterText: ''),
    onSubmitted: (_) => onSubmitted?.call(),
  );
}

List<String> readCodes(Object? json) =>
    readJson(json, (j) => (j['recovery_codes']! as List<Object?>).cast<String>());

/// The recovery codes, shown once and kept nowhere in the app.
class RecoveryCodes extends ConsumerWidget {
  const RecoveryCodes({super.key, required this.codes, required this.done, required this.onDone});
  final List<String> codes;
  final String done;
  final VoidCallback onDone;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final text =
        'MasterMinds recovery codes\nEach code works once. Keep them somewhere safe.\n\n'
        '${codes.join('\n')}\n';
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 16,
      children: [
        Notice(context.tr('mfaSetup.saveTheseRecoveryCodesNow'), isError: false),
        InfoCard(
          title: context.tr('mfaSetup.recoveryCodes'),
          lines: [
            SelectableText(
              codes.join('\n'),
              textDirection: TextDirection.ltr,
              style: const TextStyle(height: 1.8, fontFeatures: [FontFeature.tabularFigures()]),
            ),
          ],
        ),
        OutlinedButton.icon(
          icon: const Icon(Icons.copy),
          label: Text(context.tr('mfaSetup.copyCodes')),
          onPressed: () async {
            await Clipboard.setData(ClipboardData(text: text));
            if (context.mounted) showMessage(context, tr('mfaSetup.recoveryCodesCopied'));
          },
        ),
        OutlinedButton.icon(
          icon: const Icon(Icons.save_alt),
          label: Text(context.tr('app.saveFile')),
          onPressed: () async {
            try {
              await ref
                  .read(phoneFilesProvider)
                  .share(
                    'masterminds-recovery-codes.txt',
                    'text/plain',
                    utf8.encode(text),
                    from: Offset.zero & MediaQuery.sizeOf(context),
                  );
            } on Exception {
              if (context.mounted) showMessage(context, tr('mfaSetup.couldNotCopySelectThe'), isError: true);
            }
          },
        ),
        _Saved(done: done, onDone: onDone),
      ],
    );
  }
}

class _Saved extends StatefulWidget {
  const _Saved({required this.done, required this.onDone});
  final String done;
  final VoidCallback onDone;

  @override
  State<_Saved> createState() => _SavedState();
}

class _SavedState extends State<_Saved> {
  bool _saved = false;

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    spacing: 8,
    children: [
      CheckboxListTile(
        contentPadding: EdgeInsets.zero,
        controlAffinity: ListTileControlAffinity.leading,
        title: Text(context.tr('mfaSetup.iHaveSavedMyRecovery')),
        value: _saved,
        onChanged: (on) => setState(() => _saved = on!),
      ),
      FilledButton(onPressed: _saved ? widget.onDone : null, child: Text(widget.done)),
    ],
  );
}

/// The only screen of a Super Admin without a second factor (US-97).
class MfaNeededScreen extends ConsumerStatefulWidget {
  const MfaNeededScreen({super.key});

  @override
  ConsumerState<MfaNeededScreen> createState() => _MfaNeededScreenState();
}

class _MfaNeededScreenState extends ConsumerState<MfaNeededScreen> with Sending {
  final _code = TextEditingController();
  ({String key, Uri uri})? _setup;
  List<String>? _codes;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _begin() => run(() async {
    final setup = readJson(
      await ref.read(sessionApiProvider).post('/auth/mfa/setup'),
      (j) => (key: j['secret']! as String, uri: Uri.parse(j['otpauth_uri']! as String)),
    );
    if (mounted) setState(() => _setup = setup);
  });

  Future<void> _openApp(Uri uri) async {
    var opened = false;
    try {
      opened = await ref.read(openUrlProvider)(uri);
    } on Exception {
      /* no authenticator app on this phone */
    }
    if (!opened && mounted) showMessage(context, tr('app.noAuthenticator'), isError: true);
  }

  Future<void> _enable() async {
    if (_code.text.trim().length < 6) return fail(tr('app.enterSecondCode'));
    await run(() async {
      final codes = readCodes(
        await ref.read(sessionApiProvider).post('/auth/mfa/enable', body: {'totp_code': _code.text.trim()}),
      );
      if (mounted) setState(() => _codes = codes);
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    body: PageColumn(
      children: [
        PageTitle(
          context.tr('mfaSetup.multiFactorAuthentication'),
          context.tr('mfaSetup.superAdminsMustProtectTheir'),
        ),
        if (_codes case final codes?)
          RecoveryCodes(
            codes: codes,
            done: context.tr('mfaSetup.continueToMasterminds'),
            onDone: ref.read(sessionProvider.notifier).mfaDone,
          )
        else if (_setup case final setup?) ...[
          FilledButton.tonalIcon(
            icon: const Icon(Icons.open_in_new),
            label: Text(context.tr('app.openAuthenticator')),
            onPressed: () => _openApp(setup.uri),
          ),
          const SizedBox(height: 16),
          InfoCard(
            title: context.tr('mfaSetup.secretKey'),
            lines: [
              SelectableText(setup.key, textDirection: TextDirection.ltr),
              Text(context.tr('app.keyHelp'), style: mutedText(context)),
            ],
            action: OutlinedButton.icon(
              icon: const Icon(Icons.copy),
              label: Text(context.tr('app.copy')),
              onPressed: () async {
                await Clipboard.setData(ClipboardData(text: setup.key));
                if (context.mounted) showMessage(context, tr('app.copied'));
              },
            ),
          ),
          const SizedBox(height: 16),
          CodeField(
            controller: _code,
            label: context.tr('mfaSetup.verificationCode'),
            hint: context.tr('mfaSetup.enterThe6DigitCode'),
            enabled: !busy,
            onSubmitted: _enable,
          ),
          if (error case final error?) ...[const SizedBox(height: 16), Notice(error)],
          const SizedBox(height: 24),
          SubmitButton(label: context.tr('mfaSetup.enableMfa'), busy: busy, onPressed: _enable),
        ] else ...[
          if (error case final error?) ...[Notice(error), const SizedBox(height: 16)],
          SubmitButton(label: context.tr('mfaSetup.setUpAuthenticator'), busy: busy, onPressed: _begin),
        ],
        if (_codes == null) ...[
          const SizedBox(height: 8),
          TextButton(onPressed: () => askSignOut(context, ref), child: Text(context.tr('common.signOut'))),
        ],
      ],
    ),
  );
}

/// Makes new recovery codes; needs a current code of the authenticator.
class NewRecoveryCodes extends ConsumerStatefulWidget {
  const NewRecoveryCodes({super.key});

  @override
  ConsumerState<NewRecoveryCodes> createState() => _NewRecoveryCodesState();
}

class _NewRecoveryCodesState extends ConsumerState<NewRecoveryCodes> with Sending {
  final _code = TextEditingController();
  List<String>? _codes;

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    if (_code.text.trim().length < 6) return fail(tr('app.enterSecondCode'));
    await run(() async {
      final codes = readCodes(
        await ref
            .read(sessionApiProvider)
            .post('/auth/mfa/recovery-codes', body: {'totp_code': _code.text.trim()}),
      );
      if (mounted) setState(() => _codes = codes);
    });
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('mfaSetup.newRecoveryCodes'))),
    body: PageColumn(
      alignment: Alignment.topCenter,
      children: [
        if (_codes case final codes?)
          RecoveryCodes(codes: codes, done: context.tr('mfaSetup.done'), onDone: () => Navigator.pop(context))
        else ...[
          CodeField(
            controller: _code,
            label: context.tr('mfaSetup.authenticatorCode'),
            hint: context.tr('mfaSetup.creatingNewCodesMakesAll'),
            enabled: !busy,
            onSubmitted: _create,
          ),
          if (error case final error?) ...[const SizedBox(height: 16), Notice(error)],
          const SizedBox(height: 24),
          SubmitButton(label: context.tr('mfaSetup.createNewCodes'), busy: busy, onPressed: _create),
        ],
      ],
    ),
  );
}
