import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'auth_repository.dart';
import 'college_picker.dart';
import 'links.dart';
import 'models.dart';
import 'password_screens.dart';
import 'session.dart';

/// Creating an account in the app (US-70). The stores allow it because the
/// app can also ask for its deletion (US-105).

/// Name and the new password, for both forms.
mixin _NewAccount<T extends ConsumerStatefulWidget> on Sending<T> {
  final name = TextEditingController();
  final password = TextEditingController();
  final repeat = TextEditingController();
  bool done = false;

  @override
  void dispose() {
    name.dispose();
    password.dispose();
    repeat.dispose();
    super.dispose();
  }

  String? accountProblem() => name.text.trim().isEmpty
      ? tr('app.nameNeeded')
      : passwordProblem(password.text, repeat.text, mismatch: 'invite.theTwoPasswordsDontMatch');

  Widget nameField() => TextField(
    key: const Key('full-name'),
    controller: name,
    decoration: InputDecoration(labelText: context.tr('invite.fullName'), counterText: ''),
    enabled: !busy,
    maxLength: 255,
    textCapitalization: TextCapitalization.words,
    textInputAction: TextInputAction.next,
    autofillHints: const [AutofillHints.name],
  );

  List<Widget> passwordFields(Future<void> Function() submit) => [
    PasswordField(
      key: const Key('new-password'),
      controller: password,
      label: context.tr('invite.password'),
      hint: context.tr('password.newHint'),
      enabled: !busy,
      isNew: true,
    ),
    PasswordField(
      key: const Key('repeat-password'),
      controller: repeat,
      label: context.tr('invite.confirmPassword'),
      enabled: !busy,
      isNew: true,
      onSubmitted: submit,
    ),
    if (error case final error?) Notice(error),
  ];

  /// What the page says when it worked, and the way to sign in.
  List<Widget> finished(String message) => [
    Notice(message, isError: false),
    FilledButton(onPressed: () => context.go('/login'), child: Text(context.tr('invite.signIn'))),
  ];
}

class _Page extends StatelessWidget {
  const _Page({required this.title, required this.subtitle, required this.children});
  final String title;
  final String subtitle;
  final List<Widget> children;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(),
    body: AutofillGroup(
      child: PageColumn(
        children: [
          PageTitle(title, subtitle),
          Column(crossAxisAlignment: CrossAxisAlignment.stretch, spacing: 16, children: children),
        ],
      ),
    ),
  );
}

/// A student registers; the college approves before they can sign in.
class RegisterScreen extends ConsumerStatefulWidget {
  const RegisterScreen({super.key});

  @override
  ConsumerState<RegisterScreen> createState() => _RegisterScreenState();
}

class _RegisterScreenState extends ConsumerState<RegisterScreen> with Sending, _NewAccount {
  final _roll = TextEditingController();
  final _email = TextEditingController();
  late College? _college = ref.read(settingsProvider).lastCollege;

  @override
  void dispose() {
    _roll.dispose();
    _email.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final college = _college;
    final email = _email.text.trim();
    if (college == null) return fail(tr('login.chooseCollege'));
    if (_roll.text.trim().isEmpty) return fail(tr('app.rollNumberNeeded'));
    if (email.isNotEmpty && !AuthRepository.isEmail(email)) return fail(tr('app.enterEmail'));
    if (accountProblem() case final problem?) return fail(problem);
    final sent = await run(
      () => ref
          .read(authRepositoryProvider)
          .register(
            college: college,
            rollNumber: _roll.text.trim(),
            name: name.text.trim(),
            password: password.text,
            email: email.isEmpty ? null : email,
          ),
    );
    if (sent && mounted) setState(() => done = true);
  }

  @override
  Widget build(BuildContext context) => _Page(
    title: context.tr('studentRegister.createYourStudentAccount'),
    subtitle: context.tr('app.registerExplain'),
    children: done
        ? finished(context.tr('studentRegister.yourAccountIsPendingApproval'))
        : [
            if (_college case final college?)
              CollegeCard(college: college, onChange: busy ? null : () => setState(() => _college = null))
            else
              CollegeSearch(onPick: (college) => setState(() => _college = college)),
            nameField(),
            TextField(
              key: const Key('roll-number'),
              controller: _roll,
              decoration: InputDecoration(labelText: context.tr('studentForm.rollNumber'), counterText: ''),
              enabled: !busy,
              maxLength: 64,
              autocorrect: false,
              textInputAction: TextInputAction.next,
            ),
            TextField(
              key: const Key('email'),
              controller: _email,
              decoration: InputDecoration(labelText: context.tr('studentRegister.emailOptional')),
              enabled: !busy,
              autocorrect: false,
              keyboardType: TextInputType.emailAddress,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.email],
            ),
            ...passwordFields(_submit),
            SubmitButton(
              label: context.tr('studentRegister.submitForApproval'),
              busy: busy,
              onPressed: _submit,
            ),
          ],
  );
}

/// Sets up the account of an invitation link; the code can also be pasted.
class InviteScreen extends ConsumerStatefulWidget {
  const InviteScreen({super.key});

  @override
  ConsumerState<InviteScreen> createState() => _InviteScreenState();
}

class _InviteScreenState extends ConsumerState<InviteScreen> with Sending, _NewAccount {
  late final String? _linked = ref.read(linksProvider).takeToken();
  late final _code = TextEditingController(text: _linked);

  @override
  void dispose() {
    _code.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    final code = resetCode(_code.text);
    if (code.isEmpty) return fail(tr('app.enterCode'));
    if (accountProblem() case final problem?) return fail(problem);
    final sent = await run(
      () => ref
          .read(authRepositoryProvider)
          .acceptInvitation(code: code, name: name.text.trim(), password: password.text),
    );
    if (sent && mounted) setState(() => done = true);
  }

  Future<void> _withMyAccount() async {
    final code = resetCode(_code.text);
    if (code.isEmpty) return fail(tr('app.enterCode'));
    await openWebsite(context, ref, '/invite?token=${Uri.encodeQueryComponent(code)}');
  }

  @override
  Widget build(BuildContext context) => _Page(
    title: context.tr('invite.joinYourInstitution'),
    subtitle: context.tr('invite.setYourNameAndA'),
    children: done
        ? finished(context.tr('invite.yourAccountIsReadySign'))
        : [
            if (_linked == null)
              TextField(
                key: const Key('code'),
                controller: _code,
                decoration: InputDecoration(
                  labelText: context.tr('invite.invitationCode'),
                  helperText: context.tr('invite.pasteTheCodeFromYour'),
                  helperMaxLines: 3,
                ),
                enabled: !busy,
                autocorrect: false,
                enableSuggestions: false,
                textInputAction: TextInputAction.next,
              ),
            nameField(),
            ...passwordFields(_submit),
            // Revoked, expired, used or unknown.
            if (errorStatus case 400 || 404 || 409 || 410)
              Text(context.tr('app.askNewInvitation'), style: mutedText(context)),
            SubmitButton(label: context.tr('invite.activateAccount'), busy: busy, onPressed: _submit),
            // Joining with an account of another college is a page of the website.
            OutlinedButton(
              onPressed: busy ? null : _withMyAccount,
              child: Text(context.tr('invite.haveAccount')),
            ),
          ],
  );
}
