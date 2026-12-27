import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';

/// A name for a file from a title, in plain letters.
String fileName(String title, String ending) {
  final plain = title.toLowerCase().replaceAll(RegExp('[^a-z0-9]+'), '-').replaceAll(RegExp(r'^-|-$'), '');
  return '${plain.isEmpty ? 'exam' : plain}$ending';
}

/// Loads a file and opens the phone's share menu with it.
Future<void> shareFile(
  BuildContext context,
  WidgetRef ref, {
  required String path,
  required String name,
  String mimeType = 'text/csv',
  Map<String, String>? query,
}) => openFileScreen(context, () async {
  final screen = Offset.zero & MediaQuery.sizeOf(context);
  final files = ref.read(phoneFilesProvider);
  final bytes = await ref.read(sessionApiProvider).download(path, query: query);
  await files.share(name, mimeType, bytes, from: Rect.fromCenter(center: screen.center, width: 1, height: 1));
});

/// Runs [open] and says why it failed.
Future<void> openFileScreen(BuildContext context, Future<void> Function() open) async {
  try {
    await open();
  } on ApiException catch (e) {
    if (context.mounted) showMessage(context, e.message, isError: true);
  } on Exception {
    if (context.mounted) showMessage(context, tr('app.fileFailed'), isError: true);
  }
}
