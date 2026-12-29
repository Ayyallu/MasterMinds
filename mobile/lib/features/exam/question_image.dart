import 'dart:async';
import 'dart:typed_data';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/strings.dart';
import '../auth/session.dart';

/// US-12: the image of a question or an option, as the API sends it. The
/// file itself is private: [url] is fetched with the session.
class QuestionImageRef {
  const QuestionImageRef({required this.id, required this.url, required this.alt});

  final int id;
  final String url;
  final String alt;

  static QuestionImageRef? fromJson(Object? json) => switch (json) {
    {'id': final int id, 'url': final String url} => QuestionImageRef(
      id: id,
      url: url,
      alt: (json as Map<String, Object?>)['alt'] as String? ?? '',
    ),
    _ => null,
  };

  Map<String, Object?> toJson() => {'id': id, 'url': url, 'alt': alt};
}

/// The bytes of an image, kept for 5 minutes after the last screen that
/// showed it, so moving between questions does not load it again.
final questionImageProvider = FutureProvider.autoDispose.family<Uint8List, String>((ref, url) async {
  final bytes = await ref.watch(sessionApiProvider).download(url);
  final link = ref.keepAlive();
  final timer = Timer(const Duration(minutes: 5), link.close);
  ref.onDispose(timer.cancel);
  return bytes;
});

/// Shows [image] with its alt text for screen readers and, with [zoom], a
/// button that opens it full screen, where it can be pinched to zoom. Inside
/// an option that is one tappable tile, [zoom] is off: the tile is one button.
class QuestionImageView extends ConsumerWidget {
  const QuestionImageView(this.image, {super.key, this.maxHeight = 280, this.zoom = true});
  final QuestionImageRef image;
  final double maxHeight;
  final bool zoom;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final scheme = Theme.of(context).colorScheme;
    final state = ref.watch(questionImageProvider(image.url));
    return switch (state) {
      AsyncData(:final value) => Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          ConstrainedBox(
            constraints: BoxConstraints(maxHeight: maxHeight),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(8),
              child: Image.memory(
                value,
                fit: BoxFit.contain,
                semanticLabel: image.alt,
                gaplessPlayback: true,
              ),
            ),
          ),
          if (zoom)
            TextButton.icon(
              onPressed: () => showZoomedImage(context, image, value),
              icon: const Icon(Icons.zoom_in),
              label: Text(context.tr('app.zoomImage')),
            ),
        ],
      ),
      AsyncError() => Semantics(
        label: image.alt,
        image: true,
        child: ExcludeSemantics(
          child: Text(
            context.tr('questionImage.couldNotLoad', {'alt': image.alt}),
            style: TextStyle(color: scheme.onSurfaceVariant),
          ),
        ),
      ),
      _ => Semantics(
        label: image.alt,
        image: true,
        child: const SizedBox(height: 120, child: Center(child: CircularProgressIndicator())),
      ),
    };
  }
}

/// A zoom button for an image shown inside a tappable tile (an option).
class QuestionImageZoomButton extends ConsumerWidget {
  const QuestionImageZoomButton(this.image, {super.key});
  final QuestionImageRef image;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final bytes = ref.watch(questionImageProvider(image.url)).value;
    return IconButton(
      tooltip: context.tr('app.zoomImage'),
      icon: const Icon(Icons.zoom_in),
      onPressed: bytes == null ? null : () => showZoomedImage(context, image, bytes),
    );
  }
}

/// [tile] with a zoom button beside it when the option has an image.
Widget withZoomButton(QuestionImageRef? image, Widget tile) => image == null
    ? tile
    : Row(
        children: [
          Expanded(child: tile),
          QuestionImageZoomButton(image),
        ],
      );

/// The image full screen; it can be pinched to zoom.
Future<void> showZoomedImage(BuildContext context, QuestionImageRef image, Uint8List bytes) =>
    showDialog<void>(
      context: context,
      builder: (context) => Dialog.fullscreen(
        child: Scaffold(
          appBar: AppBar(
            title: Text(image.alt, maxLines: 2, overflow: TextOverflow.ellipsis),
            leading: IconButton(
              tooltip: MaterialLocalizations.of(context).closeButtonTooltip,
              icon: const Icon(Icons.close),
              onPressed: () => Navigator.pop(context),
            ),
          ),
          body: InteractiveViewer(
            maxScale: 6,
            child: Center(
              child: Image.memory(bytes, fit: BoxFit.contain, semanticLabel: image.alt),
            ),
          ),
        ),
      ),
    );
