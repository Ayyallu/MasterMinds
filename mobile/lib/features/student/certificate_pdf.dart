import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show Uint8List;
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;

import '../../core/strings.dart';

typedef ValidCertificate = ({
  String name,
  String skill,
  String college,
  int collegeId,
  bool hasLogo,

  /// The day in the college's time zone.
  DateTime day,
  String number,

  /// The public page that checks it (US-131), for the code.
  String address,
});

// A4 on its side, in points, drawn at 200 dots per inch.
const _size = Size(842, 595);
const _scale = 200 / 72;
const _ink = Color(0xFF111827);
const _soft = Color(0xFF4B5563);
const _accent = Color(0xFF4338CA);

/// The certificate as one page. Flutter draws it as a picture, because the PDF
/// package cannot write Hindi, Urdu or Tamil names correctly. Keep it like the
/// website's (`frontend/lib/certificate.ts`).
Future<Uint8List> certificatePdf(
  ValidCertificate certificate,
  Uint8List? logo,
  Locale locale,
  TextDirection direction,
) async {
  ui.Image? picture;
  if (logo != null) {
    try {
      picture = (await (await ui.instantiateImageCodec(logo)).getNextFrame()).image;
    } on Exception {
      picture = null;
    }
  }
  final recorder = ui.PictureRecorder();
  _draw(Canvas(recorder)..scale(_scale), certificate, picture, locale, direction);
  final drawing = recorder.endRecording();
  final page = await drawing.toImage((_size.width * _scale).round(), (_size.height * _scale).round());
  final data = await page.toByteData(format: ui.ImageByteFormat.png);
  page.dispose();
  drawing.dispose();
  picture?.dispose();
  final document =
      pw.Document(title: '${tr('certificate.docTitle')}: ${certificate.skill}, ${certificate.name}')..addPage(
        pw.Page(
          pageFormat: PdfPageFormat.a4.landscape,
          margin: pw.EdgeInsets.zero,
          build: (_) => pw.Image(pw.MemoryImage(data!.buffer.asUint8List()), fit: pw.BoxFit.fill),
        ),
      );
  return document.save();
}

void _draw(Canvas canvas, ValidCertificate c, ui.Image? logo, Locale locale, TextDirection direction) {
  /// Writes a text of at most two lines, smaller when it is long; returns
  /// where the next one may start.
  double write(
    String text,
    double left,
    double top,
    double width, {
    required double size,
    FontWeight weight = FontWeight.w400,
    Color color = _ink,
    TextAlign align = TextAlign.center,
    double least = .6,
  }) {
    TextPainter painter(double size) => TextPainter(
      text: TextSpan(
        text: text,
        style: TextStyle(color: color, fontSize: size, height: 1.3, fontWeight: weight),
      ),
      locale: locale,
      textDirection: direction,
      textAlign: align,
      maxLines: 2,
    )..layout(minWidth: width, maxWidth: width);

    var used = size;
    var text_ = painter(used);
    while ((text_.computeLineMetrics().length > 1 || text_.didExceedMaxLines) && used > size * least) {
      text_.dispose();
      text_ = painter(used *= .95);
    }
    text_.paint(canvas, Offset(left, top));
    final bottom = top + text_.height;
    text_.dispose();
    return bottom;
  }

  final frame = Paint()
    ..style = PaintingStyle.stroke
    ..color = _accent;
  canvas
    ..drawRect(Offset.zero & _size, Paint()..color = Colors.white)
    ..drawRect((Offset.zero & _size).deflate(26), frame..strokeWidth = 3.4)
    ..drawRect((Offset.zero & _size).deflate(33), frame..strokeWidth = .9);

  const side = 85.0;
  final width = _size.width - 2 * side;
  var y = 108.0;
  if (logo != null) {
    y = 57;
    final scale = [62 / logo.height, 170 / logo.width].reduce((a, b) => a < b ? a : b);
    final box = Rect.fromCenter(
      center: Offset(_size.width / 2, y + 31),
      width: logo.width * scale,
      height: logo.height * scale,
    );
    paintImage(
      canvas: canvas,
      rect: box,
      image: logo,
      fit: BoxFit.contain,
      filterQuality: FilterQuality.medium,
    );
    y += 68;
  }
  y = write(c.college, side, y, width, size: 21, weight: FontWeight.w600);
  y = write(
    tr('certificate.docTitle'),
    side,
    y + 12,
    width,
    size: 40,
    weight: FontWeight.w700,
    color: _accent,
  );
  y = write(tr('certificate.docCertifies'), side, y + 10, width, size: 14, color: _soft);
  y = write(c.name, side, y + 5, width, size: 34, weight: FontWeight.w700);
  y = write(tr('certificate.docPassed'), side, y + 7, width, size: 14, color: _soft);
  write(c.skill, side, y + 5, width, size: 25, weight: FontWeight.w600);

  // The code stays on the right, the text beside it starts where reading does.
  const edge = 57.0;
  const code = 85.0;
  final corner = Offset(_size.width - edge - code, _size.height - edge - code);
  for (final bar in pw.Barcode.qrCode().make(c.address, width: code, height: code)) {
    if (bar is pw.BarcodeBar && bar.black) {
      canvas.drawRect(
        Rect.fromLTWH(corner.dx + bar.left, corner.dy + bar.top, bar.width, bar.height),
        Paint()
          ..color = Colors.black
          ..isAntiAlias = false,
      );
    }
  }
  final beside = corner.dx - edge - 28;
  final day = DateFormat.yMMMMd(locale.languageCode).format(c.day);
  final site = c.address.split('?').first.replaceFirst(RegExp('^https?://'), '');
  y = write(
    tr('certificate.docIssued', {'college': c.college, 'date': day}),
    edge,
    _size.height - 142,
    beside,
    size: 14,
    align: TextAlign.start,
    least: .85,
  );
  y = write(
    '${tr('certificate.number')}: \u2066${c.number}\u2069',
    edge,
    y + 5,
    beside,
    size: 14,
    weight: FontWeight.w600,
    align: TextAlign.start,
  );
  write(
    tr('certificate.docCheck', {'site': '\u2066$site\u2069'}),
    edge,
    y + 3,
    beside,
    size: 11.5,
    color: _soft,
    align: TextAlign.start,
  );
}
