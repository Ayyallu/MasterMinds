import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';

/// Actions on the rows of a page: one at a time, a message at the end, and
/// the list is loaded again also after a refusal, because another person may
/// have been faster.
mixin PageActions<W extends ConsumerStatefulWidget> on ConsumerState<W> {
  /// What is running, such as the id of a row.
  Object? busy;

  /// Loads again what an action may have changed.
  void reload();

  SessionApi get api => ref.read(sessionApiProvider);

  /// The answer, or null when it was refused.
  Future<T?> act<T>(Object id, Future<T> Function() request, {String? done}) async {
    setState(() => busy = id);
    try {
      final answer = await request();
      _ended(done);
      return answer;
    } on ApiException catch (e) {
      _ended(e.message, isError: true);
      return null;
    }
  }

  /// After a dialog that sent something itself. Whether it was done.
  bool sent(Sent? result, {String? done}) {
    if (result == null) return false;
    _ended(result.error?.message ?? done, isError: result.error != null);
    return result.error == null;
  }

  void _ended(String? message, {bool isError = false}) {
    if (!mounted) return;
    setState(() => busy = null);
    if (message != null) showMessage(context, isError ? message : tr(message), isError: isError);
    reload();
  }
}
