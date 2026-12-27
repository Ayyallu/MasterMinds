import 'dart:async';

import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'auth_repository.dart';
import 'college_picker.dart';
import 'models.dart';
import 'session.dart';

/// One sign-in form for everyone (US-66, as US-47 and US-48 on the website):
/// an email, or a roll number together with a college.
class LoginScreen extends ConsumerStatefulWidget {
  const LoginScreen({super.key});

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
  bool _showPassword = false;

  @override
  void initState() {
    super.initState();
    if (ref.read(sessionProvider) case SignedOut(:final notice)) _error = notice;
    _college = ref.read(settingsProvider).lastCollege;
    if (_college case final college?) unawaited(_check(college));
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

  void _pick(College college) {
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
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: Text(
                'MasterMinds',
                style: theme.textTheme.titleMedium?.copyWith(color: theme.colorScheme.primary),
              ),
            ),
            const SizedBox(height: 8),
            Semantics(header: true, child: Text(tr('login.title'), style: theme.textTheme.headlineMedium)),
            const SizedBox(height: 4),
            Text(
              tr(college == null ? 'login.subtitle' : 'login.subtitleCollege'),
              style: TextStyle(color: theme.colorScheme.onSurfaceVariant),
            ),
            const SizedBox(height: 24),
            if (college != null) ...[
              CollegeCard(college: college, onChange: _busy ? null : _changeCollege),
              const SizedBox(height: 16),
            ],
            TextField(
              key: const Key('identifier'),
              controller: _identifier,
              decoration: InputDecoration(
                labelText: tr(college == null ? 'login.emailOrRoll' : 'login.rollNumber'),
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
            TextField(
              key: const Key('password'),
              controller: _password,
              focusNode: _passwordFocus,
              decoration: InputDecoration(
                labelText: tr('login.password'),
                suffixIcon: IconButton(
                  tooltip: tr(_showPassword ? 'app.hidePassword' : 'app.showPassword'),
                  icon: Icon(_showPassword ? Icons.visibility_off_outlined : Icons.visibility_outlined),
                  onPressed: () => setState(() => _showPassword = !_showPassword),
                ),
              ),
              enabled: !_busy,
              obscureText: !_showPassword,
              autocorrect: false,
              enableSuggestions: false,
              textInputAction: TextInputAction.done,
              autofillHints: const [AutofillHints.password],
              onSubmitted: (_) => _submit(),
            ),
            if (_error case final error?) ...[const SizedBox(height: 16), Notice(error)],
            const SizedBox(height: 24),
            FilledButton(
              key: const Key('sign-in'),
              onPressed: _busy ? null : _submit,
              child: _busy
                  ? SizedBox.square(
                      dimension: 22,
                      child: CircularProgressIndicator(strokeWidth: 2.5, semanticsLabel: tr('app.loading')),
                    )
                  : Text(tr('login.submit')),
            ),
          ],
        ),
      ),
    );
  }
}
