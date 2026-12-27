import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:file_selector/file_selector.dart';
import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';
import 'package:path_provider/path_provider.dart';
import 'package:printing/printing.dart';
import 'package:share_plus/share_plus.dart';

/// What may be chosen for an upload.
enum FileKind {
  /// PDF or plain text.
  syllabus(['pdf', 'txt', 'md'], ['application/pdf', 'text/plain', 'text/markdown'], [
    'com.adobe.pdf',
    'public.plain-text',
  ]),

  /// A table. Many phones call it plain text or an Excel file.
  csv(
    ['csv', 'txt'],
    ['text/csv', 'text/comma-separated-values', 'text/plain', 'application/csv', 'application/vnd.ms-excel'],
    ['public.comma-separated-values-text', 'public.plain-text'],
  ),

  /// A logo.
  picture(['png', 'jpg', 'jpeg', 'webp'], ['image/png', 'image/jpeg', 'image/webp'], [
    'public.png',
    'public.jpeg',
    'org.webmproject.webp',
  ]);

  const FileKind(this.extensions, this.mimeTypes, this.appleTypes);
  final List<String> extensions;
  final List<String> mimeTypes;
  final List<String> appleTypes;
}

/// [bytes] is null for a file above the limit, which is then not read.
typedef PickedFile = ({String name, Uint8List? bytes});

/// Files that go out of the app or come in (US-90, US-91).
abstract interface class PhoneFiles {
  /// Opens the phone's share menu. [from] is where it points to on a tablet.
  Future<void> share(String name, String mimeType, Uint8List bytes, {Rect? from});

  /// Opens the phone's print screen, which can also save a PDF.
  Future<void> printPdf(String name, Uint8List pdf);

  Future<PickedFile?> pick(FileKind kind, {required int maxBytes});

  /// Deletes the copies made for sharing. They hold marks and names.
  Future<void> clean();
}

final phoneFilesProvider = Provider<PhoneFiles>((_) => SystemFiles());

class SystemFiles implements PhoneFiles {
  /// The app that got the file may read it shortly after the menu has closed.
  static const _keep = Duration(minutes: 2);
  Timer? _timer;

  // `share_plus` is where the plugin puts its own copy on Android.
  Future<List<Directory>> _folders() async {
    final root = (await getTemporaryDirectory()).path;
    return [Directory('$root/shared'), Directory('$root/share_plus')];
  }

  @override
  Future<void> share(String name, String mimeType, Uint8List bytes, {Rect? from}) async {
    if (kIsWeb) {
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile.fromData(bytes, mimeType: mimeType, name: name)],
          fileNameOverrides: [name],
        ),
      );
      return;
    }
    _timer?.cancel();
    await clean();
    final folder = await (await _folders()).first.create(recursive: true);
    final file = File('${folder.path}/$name');
    try {
      await file.writeAsBytes(bytes, flush: true);
      await SharePlus.instance.share(
        ShareParams(
          files: [XFile(file.path, mimeType: mimeType)],
          sharePositionOrigin: from,
        ),
      );
    } finally {
      _timer = Timer(_keep, () => unawaited(clean()));
    }
  }

  @override
  Future<void> printPdf(String name, Uint8List pdf) =>
      Printing.layoutPdf(name: name, dynamicLayout: false, onLayout: (_) => pdf);

  @override
  Future<PickedFile?> pick(FileKind kind, {required int maxBytes}) async {
    final file = await openFile(
      acceptedTypeGroups: [
        XTypeGroup(
          extensions: kind.extensions,
          mimeTypes: kind.mimeTypes,
          uniformTypeIdentifiers: kind.appleTypes,
        ),
      ],
    );
    if (file == null) return null;
    try {
      return (name: file.name, bytes: await file.length() > maxBytes ? null : await file.readAsBytes());
    } finally {
      await _deleteCopy(file.path);
    }
  }

  /// The phone gives the app a copy of the chosen file in a temporary folder.
  Future<void> _deleteCopy(String path) async {
    if (kIsWeb) return;
    try {
      final copy = File(path).resolveSymbolicLinksSync();
      final temporary = [
        await getTemporaryDirectory(),
        Directory.systemTemp,
      ].map((folder) => folder.resolveSymbolicLinksSync());
      if (temporary.any((folder) => copy.startsWith('$folder/'))) await File(copy).delete();
    } on Exception {
      /* the phone empties the folder itself */
    }
  }

  @override
  Future<void> clean() async {
    if (kIsWeb) return;
    try {
      for (final folder in await _folders()) {
        if (folder.existsSync()) await folder.delete(recursive: true);
      }
    } on Exception {
      /* tried again at the next start */
    }
  }
}
