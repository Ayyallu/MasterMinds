import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/app_update.dart';
import '../../core/preferences.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'auth_repository.dart';
import 'college_picker.dart';
import 'models.dart';
import 'session.dart';

/// One sign-in form for everyone (US-66, as US-47 and US-48 on the website):
/// an email, or a roll number together with a college.
class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key, this.collegeCode});

  /// The college of a link from an email.
  final String? collegeCode;

  @override
  ConsumerState<LoginScreen> createState() => _LoginScreenState();
}

class _LoginScreenState extends ConsumerState<LoginScreen> {
  final _identifier = TextEditingController();
  final _password = TextEditingController();
  final _passwordFocus = FocusNode();
  College? _college;
  String? _error;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    if (ref.read(sessionProvider) case SignedOut(:final notice)) _error = notice;
    _college = ref.read(settingsProvider).lastCollege;
    if (widget.collegeCode case final code? when code.toUpperCase() != _college?.code.toUpperCase()) {
      unawaited(_linked(code));
    } else if (_college case final college?) {
      unawaited(_check(college));
    }
  }

  @override
  void dispose() {
    _identifier.dispose();
    _password.dispose();
    _passwordFocus.dispose();
    super.dispose();
  }

  /// The remembered college is shown at once, also offline. It is forgotten
  /// only when the server says that it does not exist (any more).
  Future<void> _check(College remembered) async {
    try {
      final fresh = await ref.read(authRepositoryProvider).college(remembered.code);
      if (mounted && _college?.code == remembered.code) setState(() => _college = fresh);
    } on ApiException catch (e) {
      if (e.status != 404 || !mounted || _college?.code != remembered.code) return;
      await ref.read(settingsProvider).setLastCollege(null);
      if (!mounted) return;
      setState(() {
        _college = null;
        _error = tr('app.collegeGone');
      });
    }
  }

  Future<void> _linked(String code) async {
    try {
      final college = await ref.read(authRepositoryProvider).college(code);
      if (mounted) _pick(college);
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.status == 404 ? tr('login.linkUnknown') : e.message);
    }
  }

  void _pick(College college) {
    ref.read(languageProvider.notifier).collegePicked(college);
    setState(() {
      _college = college;
      _error = null;
    });
  }

  void _changeCollege() {
    unawaited(ref.read(settingsProvider).setLastCollege(null));
    setState(() {
      _college = null;
      _error = null;
    });
  }

  Future<void> _submit() async {
    if (_busy) return;
    final identifier = _identifier.text.trim();
    final problem = identifier.isEmpty
        ? tr('app.enterIdentifier')
        : _college == null && !AuthRepository.isEmail(identifier)
        ? tr('login.chooseCollege')
        : _password.text.isEmpty
        ? tr('app.enterPassword')
        : null;
    if (problem != null) {
      setState(() => _error = problem);
      return;
    }
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref
          .read(sessionProvider.notifier)
          .signIn(identifier: identifier, password: _password.text, college: _college);
      TextInput.finishAutofillContext(); // offer to save the password
    } on ApiException catch (e) {
      if (mounted) setState(() => _error = e.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final college = _college;
    return Scaffold(
      body: AutofillGroup(
        child: PageColumn(
          children: [
            const BrandMark(),
            const SizedBox(height: 24),
            Semantics(
              header: true,
              child: Text(context.tr('login.title'), style: theme.textTheme.headlineMedium),
            ),
            const SizedBox(height: 4),
            Text(
              context.tr(college == null ? 'login.subtitle' : 'login.subtitleCollege'),
              style: TextStyle(color: theme.colorScheme.onSurfaceVariant),
            ),
            const SizedBox(height: 24),
            const UpdateNotice(),
            if (college != null) ...[
              CollegeCard(college: college, onChange: _busy ? null : _changeCollege),
              const SizedBox(height: 16),
            ],
            TextField(
              key: const Key('identifier'),
              controller: _identifier,
              decoration: InputDecoration(
                labelText: context.tr(college == null ? 'login.emailOrRoll' : 'login.rollNumber'),
              ),
              enabled: !_busy,
              autocorrect: false,
              enableSuggestions: false,
              keyboardType: TextInputType.emailAddress,
              textInputAction: TextInputAction.next,
              autofillHints: const [AutofillHints.username],
              onChanged: (_) => setState(() {}), // an email needs no college
              onSubmitted: (_) => _passwordFocus.requestFocus(),
            ),
            const SizedBox(height: 16),
            if (college == null && !AuthRepository.isEmail(_identifier.text)) ...[
              CollegeSearch(onPick: _pick),
              const SizedBox(height: 16),
            ],
            PasswordField(
              key: const Key('password'),
              controller: _password,
              focusNode: _passwordFocus,
              label: context.tr('login.password'),
              enabled: !_busy,
              onSubmitted: _submit,
            ),
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: TextButton(
                onPressed: _busy ? null : () => context.go('/login/forgot-password'),
                child: Text(context.tr('forgotPassword.forgotYourPassword')),
              ),
            ),
            if (_error case final error?) ...[const SizedBox(height: 16), Notice(error)],
            const SizedBox(height: 24),
            SubmitButton(
              key: const Key('sign-in'),
              label: context.tr('login.submit'),
              busy: _busy,
              onPressed: _submit,
            ),
            const SizedBox(height: 8),
            TextButton(
              onPressed: _busy ? null : () => context.go('/login/register'),
              child: Text(context.tr('studentRegister.createYourStudentAccount')),
            ),
            TextButton(
              onPressed: _busy ? null : () => context.go('/login/invite'),
              child: Text(context.tr('app.haveInvitation')),
            ),
          ],
        ),
      ),
    );
  }
}
