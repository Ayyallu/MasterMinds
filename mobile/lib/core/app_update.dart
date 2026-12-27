import 'package:flutter/foundation.dart' show defaultTargetPlatform;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../features/auth/session.dart' show authRepositoryProvider;
import 'api_client.dart';
import 'strings.dart';
import 'widgets.dart';

/// Whether this version is older than the server still supports, and where to
/// get a newer one (US-103). Asked once per start of the app; without an
/// answer nobody is stopped.
final appUpdateProvider = FutureProvider<({Uri? store})?>((ref) async {
  final json = await ref.watch(authRepositoryProvider).supportedApp();
  if (json case {'min_version': final String oldest} when isOlder(appVersion, oldest)) {
    final url = json[defaultTargetPlatform == TargetPlatform.iOS ? 'ios_url' : 'android_url'];
    final store = url is String ? Uri.tryParse(url) : null;
    return (store: store?.scheme == 'https' ? store : null);
  }
  return null;
});

/// Compares versions such as 1.10.0 and 1.9.2 by their numbers.
bool isOlder(String version, String than) {
  List<int>? numbers(String v) =>
      RegExp(r'^\d{1,6}\.\d{1,6}\.\d{1,6}$').hasMatch(v) ? v.split('.').map(int.parse).toList() : null;
  final a = numbers(version), b = numbers(than);
  if (a == null || b == null) return false;
  for (var i = 0; i < 3; i++) {
    if (a[i] != b[i]) return a[i] < b[i];
  }
  return false;
}

/// Asks to update; nothing when this version is fine.
class UpdateNotice extends ConsumerWidget {
  const UpdateNotice({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => switch (ref.watch(appUpdateProvider).value) {
    null => const SizedBox.shrink(),
    (:final store) => Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 12,
        children: [
          Notice(context.tr('app.tooOld')),
          if (store != null)
            FilledButton(
              onPressed: () => openAddress(context, ref, store),
              child: Text(context.tr('app.update')),
            ),
        ],
      ),
    ),
  };
}
