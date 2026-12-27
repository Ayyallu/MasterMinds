import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'auth_repository.dart';
import 'links.dart';
import 'session.dart';
import 'sign_out_button.dart';

/// What is wrong with a new password, or null. The server checks it again.
String? passwordProblem(String password, String repeated, {required String mismatch}) {
  final length = password.runes.length;
  if (length < 8 || length > 128) return tr('app.passwordLength');
  return password == repeated ? null : tr(mismatch);
}

/// A form that sends something and shows why it did not work.
mixin Sending<T extends ConsumerStatefulWidget> on ConsumerState<T> {
  bool busy = false;
  String? error;
  int? errorStatus;

  void fail(String message) => setState(() => error = message);

  Future<bool> run(Future<void> Function() action) async {
    if (busy) return false;
    setState(() {
      busy = true;
      error = null;
      errorStatus = null;
    });
    try {
      await action();
      return true;
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          error = e.message;
          errorStatus = e.status;
        });
      }
      return false;
    } finally {
      if (mounted) setState(() => busy = false);
    }
  }
}

class PageTitle extends StatelessWidget {
  const PageTitle(this.title, this.subtitle, {super.key});
  final String title;
  final String subtitle;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Semantics(header: true, child: Text(title, style: theme.textTheme.headlineMedium)),
        const SizedBox(height: 4),
        Text(subtitle, style: TextStyle(color: theme.colorScheme.onSurfaceVariant)),
        const SizedBox(height: 24),
      ],
    );
  }
}

/// Current and new password. Other devices are signed out, this one is not.
class _ChangeForm extends ConsumerStatefulWidget {
  const _ChangeForm({this.onChanged});
  final VoidCallback? onChanged;

  @override
  ConsumerState<_ChangeForm> createState() => _ChangeFormState();
}

class _ChangeFormState extends ConsumerState<_ChangeForm> with Sending {
  final _current = TextEditingController();
  final _next = TextEditingController();
  final _repeat = TextEditingController();

  @override
  void dispose() {
    _current.dispose();
    _next.dispose();
    _repeat.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final problem = _current.text.isEmpty
        ? tr('app.enterPassword')
        : passwordProblem(_next.text, _repeat.text, mismatch: 'password.mismatch');
    if (problem != null) return fail(problem);
    final done = await run(
      () => ref.read(sessionProvider.notifier).changePassword(current: _current.text, next: _next.text),
    );
    if (!done) return;
    TextInput.finishAutofillContext();
    if (mounted) widget.onChanged?.call();
  }

  @override
  Widget build(BuildContext context) => AutofillGroup(
    child: Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        PasswordField(
          key: const Key('current-password'),
          controller: _current,
          label: context.tr('password.current'),
          enabled: !busy,
        ),
        const SizedBox(height: 16),
        PasswordField(
          key: const Key('new-password'),
          controller: _next,
          label: context.tr('password.new'),
          hint: context.tr('password.newHint'),
          enabled: !busy,
          isNew: true,
        ),
        const SizedBox(height: 16),
        PasswordField(
          key: const Key('repeat-password'),
          controller: _repeat,
          label: context.tr('password.confirm'),
          enabled: !busy,
          isNew: true,
          onSubmitted: _submit,
        ),
        if (error case final error?) ...[const SizedBox(height: 16), Notice(error)],
        const SizedBox(height: 24),
        SubmitButton(
          key: const Key('save-password'),
          label: context.tr('password.submit'),
          busy: busy,
          onPressed: _submit,
        ),
      ],
    ),
  );
}

class ChangePasswordScreen extends StatelessWidget {
  const ChangePasswordScreen({super.key});

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('password.title'))),
    body: PageColumn(
      children: [
        _ChangeForm(
          onChanged: () {
            ScaffoldMessenger.of(context)
                .showSnackBar(SnackBar(content: Text(context.tr('password.updated'))));
            context.go('/'); // the home of their role
          },
        ),
      ],
    ),
  );
}

/// The only screen after an administrator reset the password (US-57).
class NewPasswordScreen extends ConsumerWidget {
  const NewPasswordScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => Scaffold(
    body: PageColumn(
      children: [
        PageTitle(context.tr('mustChange.title'), context.tr('mustChange.subtitle')),
        Notice(context.tr('mustChange.hint'), isError: false),
        const SizedBox(height: 24),
        const _ChangeForm(),
        const SizedBox(height: 8),
        TextButton(onPressed: () => askSignOut(context, ref), child: Text(context.tr('common.signOut'))),
      ],
    ),
  );
}

class ForgotPasswordScreen extends ConsumerStatefulWidget {
  const ForgotPasswordScreen({super.key});

  @override
  ConsumerState<ForgotPasswordScreen> createState() => _ForgotPasswordScreenState();
}

class _ForgotPasswordScreenState extends ConsumerState<ForgotPasswordScreen> with Sending {
  final _email = TextEditingController();
  bool _sent = false;

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!AuthRepository.isEmail(_email.text)) return fail(tr('app.enterEmail'));
    final done = await run(() => ref.read(authRepositoryProvider).requestReset(_email.text));
    if (done && mounted) setState(() => _sent = true);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(),
    body: PageColumn(
      children: [
        PageTitle(
          context.tr('forgotPassword.forgotYourPassword'),
          context.tr('forgotPassword.enterTheEmailAddressYou'),
        ),
        if (_sent)
          Notice(context.tr('forgotPassword.ifAnAccountExistsFor'), isError: false)
        else ...[
          TextField(
            key: const Key('email'),
            controller: _email,
            decoration: InputDecoration(labelText: context.tr('forgotPassword.email')),
            enabled: !busy,
            autocorrect: false,
            keyboardType: TextInputType.emailAddress,
            textInputAction: TextInputAction.done,
            autofillHints: const [AutofillHints.email],
            onSubmitted: (_) => _submit(),
          ),
          if (error case final error?) ...[const SizedBox(height: 16), Notice(error)],
          const SizedBox(height: 24),
          SubmitButton(
            key: const Key('send-link'),
            label: context.tr('forgotPassword.sendResetLink'),
            busy: busy,
            onPressed: _submit,
          ),
          const SizedBox(height: 24),
          Text(context.tr('forgotPassword.studentsWhoSignInWith')),
        ],
        const SizedBox(height: 8),
        TextButton(
          onPressed: () => context.go('/login/reset-password'),
          child: Text(context.tr('app.haveCode')),
        ),
      ],
    ),
  );
}

/// Sets a password with the code of a reset or activation link. Until the
/// links open the app (US-69), the link or its code is pasted.
class ResetPasswordScreen extends ConsumerStatefulWidget {
  const ResetPasswordScreen({super.key});

  @override
  ConsumerState<ResetPasswordScreen> createState() => _ResetPasswordScreenState();
}

/// The code in a pasted link (`...#token=CODE` or `...?token=CODE`), or the
/// pasted text itself.
String resetCode(String pasted) {
  final text = pasted.trim();
  return RegExp('[?#&]token=([^&#]+)').firstMatch(text)?.group(1) ?? text;
}

class _ResetPasswordScreenState extends ConsumerState<ResetPasswordScreen> with Sending {
  late final String? _linked = ref.read(linksProvider).takeToken();
  late final _code = TextEditingController(text: _linked);
  final _next = TextEditingController();
  final _repeat = TextEditingController();
  bool _done = false;

  @override
  void dispose() {
    _code.dispose();
    _next.dispose();
    _repeat.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final code = resetCode(_code.text);
    final problem = code.isEmpty
        ? tr('app.enterCode')
        : passwordProblem(_next.text, _repeat.text, mismatch: 'resetPassword.theTwoPasswordsDontMatch');
    if (problem != null) return fail(problem);
    final done = await run(
      () => ref.read(authRepositoryProvider).confirmReset(code: code, password: _next.text),
    );
    if (done && mounted) setState(() => _done = true);
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(),
    body: PageColumn(
      children: [
        PageTitle(
          context.tr('resetPassword.setYourPassword'),
          context.tr('resetPassword.chooseANewPasswordFor'),
        ),
        if (_done) ...[
          Notice(context.tr('resetPassword.yourPasswordIsSetYou'), isError: false),
          const SizedBox(height: 24),
          FilledButton(
            onPressed: () => context.go('/login'),
            child: Text(context.tr('resetPassword.signIn')),
          ),
        ] else ...[
          if (_linked == null) ...[
            TextField(
              key: const Key('code'),
              controller: _code,
              decoration: InputDecoration(
                labelText: context.tr('resetPassword.resetCode'),
                helperText: context.tr('resetPassword.pasteTheCodeFromYour'),
                helperMaxLines: 3,
              ),
              enabled: !busy,
              autocorrect: false,
              enableSuggestions: false,
              textInputAction: TextInputAction.next,
            ),
            const SizedBox(height: 16),
          ],
          PasswordField(
            key: const Key('new-password'),
            controller: _next,
            label: context.tr('resetPassword.newPassword'),
            hint: context.tr('password.newHint'),
            enabled: !busy,
            isNew: true,
          ),
          const SizedBox(height: 16),
          PasswordField(
            key: const Key('repeat-password'),
            controller: _repeat,
            label: context.tr('resetPassword.confirmNewPassword'),
            enabled: !busy,
            isNew: true,
            onSubmitted: _submit,
          ),
          if (error case final error?) ...[const SizedBox(height: 16), Notice(error)],
          if (errorStatus == 401) // unknown, used or expired code
            TextButton(
              onPressed: () => context.go('/login/forgot-password'),
              child: Text(context.tr('app.newLink')),
            ),
          const SizedBox(height: 24),
          SubmitButton(
            key: const Key('set-password'),
            label: context.tr('resetPassword.setPassword'),
            busy: busy,
            onPressed: _submit,
          ),
        ],
      ],
    ),
  );
}
