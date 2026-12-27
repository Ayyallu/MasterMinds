import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show Uint8List;
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;
import 'package:timezone/timezone.dart' as tz;

import '../../core/format.dart';
import '../../core/strings.dart';
import 'results.dart';

/// The mark sheet as pages for the printer (US-90).
///
/// The pages are drawn by Flutter and put into the PDF as pictures, because
/// the PDF package cannot write Hindi, Urdu or Tamil names correctly.
Future<Uint8List> markSheetPdf(BuildContext context, ExamReport report, MarkSheet sheet) async {
  final painter = _SheetPainter(report, sheet, Localizations.localeOf(context), Directionality.of(context));
  final document = pw.Document(title: report.title);
  for (final page in await painter.pages()) {
    document.addPage(
      pw.Page(
        pageFormat: PdfPageFormat.a4,
        margin: pw.EdgeInsets.zero,
        build: (_) => pw.Image(pw.MemoryImage(page), fit: pw.BoxFit.fill),
      ),
    );
  }
  return document.save();
}

class _SheetPainter {
  _SheetPainter(this.report, this.sheet, this.locale, this.direction);
  final ExamReport report;
  final MarkSheet sheet;
  final Locale locale;
  final TextDirection direction;

  // A4 in points, drawn at 200 dots per inch.
  static const _size = Size(595, 842);
  static const _scale = 200 / 72;
  static const _margin = 40.0;
  static const _bottom = 842 - _margin;
  static const _padding = 5.0;

  // Number, roll number, name, marks, remarks.
  static const _widths = [40.0, 100.0, 195.0, 60.0, 120.0];

  final List<ui.Picture> _done = [];
  late ui.PictureRecorder _recorder;
  late Canvas _canvas;
  double _y = 0;

  Future<List<Uint8List>> pages() async {
    _newPage();
    _heading();
    _table();
    _ending();
    _done.add(_recorder.endRecording());
    final images = <Uint8List>[];
    for (final picture in _done) {
      final image = await picture.toImage((_size.width * _scale).round(), (_size.height * _scale).round());
      final data = await image.toByteData(format: ui.ImageByteFormat.png);
      images.add(data!.buffer.asUint8List());
      image.dispose();
      picture.dispose();
    }
    return images;
  }

  void _newPage() {
    if (_y > 0) _done.add(_recorder.endRecording());
    _recorder = ui.PictureRecorder();
    _canvas = Canvas(_recorder)
      ..scale(_scale)
      ..drawRect(Offset.zero & _size, Paint()..color = Colors.white);
    _y = _margin;
  }

  TextPainter _text(String text, double width, {double size = 10, bool bold = false, TextAlign? align}) =>
      TextPainter(
        text: TextSpan(
          text: text,
          style: TextStyle(
            color: Colors.black,
            fontSize: size,
            height: 1.25,
            fontWeight: bold ? FontWeight.w700 : FontWeight.w400,
          ),
        ),
        locale: locale,
        textDirection: direction,
        textAlign: align ?? TextAlign.start,
      )..layout(minWidth: width, maxWidth: width);

  void _line(String text, {double size = 10, bool bold = false, TextAlign? align, double space = 4}) {
    final painter = _text(text, _size.width - 2 * _margin, size: size, bold: bold, align: align);
    painter.paint(_canvas, Offset(_margin, _y));
    _y += painter.height + space;
  }

  void _heading() {
    if (sheet.college.isNotEmpty) _line(sheet.college, size: 16, bold: true, align: TextAlign.center);
    _line(tr('marksheet.title'), size: 13, bold: true, align: TextAlign.center, space: 12);
    final facts = {
      'marksheet.exam': report.title,
      if (sheet.course.isNotEmpty) 'marksheet.course': sheet.course,
      'marksheet.section': ?sheet.offering,
      'marksheet.examType': ?sheet.examType,
      'marksheet.date': ?_date(),
      'marksheet.maxMarks': '${sheet.total ?? '-'}',
    };
    for (final MapEntry(:key, :value) in facts.entries) {
      _line('${tr(key)}: $value', size: 10.5, space: 2);
    }
    // Nobody should hand in marks that can still change.
    if (!report.published) _line(tr('marksheet.draft'), bold: true, space: 2);
    _y += 10;
  }

  /// The day of the exam where the college is.
  String? _date() {
    final start = sheet.start;
    if (start == null) return null;
    final zone = knownZones[sheet.zone];
    return DateFormat.yMMMd(locale.languageCode)
        .format(zone == null ? start.toLocal() : tz.TZDateTime.from(start, zone));
  }

  void _table() {
    if (sheet.lines.isEmpty) {
      _line(tr('marksheet.empty'));
      return;
    }
    final head = [
      for (final key in const ['sno', 'rollNo', 'name', 'marks', 'remarks']) tr(_columnTexts[key]!), //
    ];
    _row(head, bold: true);
    for (final (i, line) in sheet.lines.indexed) {
      final cells = [
        '${i + 1}',
        line.rollNumber ?? '-',
        line.name,
        line.status == 'absent' ? tr('marksheet.absentShort') : '${line.marks ?? '-'}',
        switch (line.status) {
          'absent' => tr(report.held ? 'marksheet.absent' : 'marksheet.notStarted'),
          'not_scored' => tr('marksheet.notScored'),
          'writing' => tr('marksheet.writing'),
          _ => '',
        },
      ];
      if (_y + _height(cells) > _bottom) {
        _newPage();
        _row(head, bold: true);
      }
      _row(cells);
    }
  }

  static const _columnTexts = {
    'sno': 'marksheet.sno',
    'rollNo': 'marksheet.rollNo',
    'name': 'marksheet.name',
    'marks': 'marksheet.marks',
    'remarks': 'marksheet.remarks',
  };

  List<TextPainter> _cells(List<String> texts, bool bold) => [
    for (final (i, text) in texts.indexed) _text(text, _widths[i] - 2 * _padding, bold: bold),
  ];

  double _heightOf(List<TextPainter> cells) =>
      cells.map((c) => c.height).reduce((a, b) => a > b ? a : b) + 2 * _padding;

  double _height(List<String> texts) => _heightOf(_cells(texts, false));

  void _row(List<String> texts, {bool bold = false}) {
    final cells = _cells(texts, bold);
    final height = _heightOf(cells);
    final border = Paint()
      ..style = PaintingStyle.stroke
      ..strokeWidth = .6;
    var x = _margin;
    for (final (i, cell) in cells.indexed) {
      final width = _widths[i];
      // The first column is on the right in Urdu.
      final left = direction == TextDirection.rtl ? _size.width - x - width : x;
      _canvas.drawRect(Rect.fromLTWH(left, _y, width, height), border);
      cell.paint(_canvas, Offset(left + _padding, _y + _padding));
      x += width;
    }
    _y += height;
  }

  void _ending() {
    const needed = 90.0;
    if (_y + needed > _bottom) _newPage();
    final absent = sheet.lines.where((l) => l.status == 'absent').length;
    _y += 10;
    _line(
      tr('marksheet.summary', {
        'total': '${sheet.lines.length}',
        'present': '${sheet.lines.length - absent}',
        'absent': '$absent',
      }),
    );
    _y += 44;
    const width = 220.0;
    final right = _size.width - _margin - width;
    final (first, second) = direction == TextDirection.rtl ? (right, _margin) : (_margin, right);
    for (final (x, text) in [(first, tr('marksheet.examiner')), (second, tr('marksheet.hod'))]) {
      _canvas.drawLine(Offset(x, _y), Offset(x + width, _y), Paint()..strokeWidth = .6);
      _text(text, width).paint(_canvas, Offset(x, _y + 4));
    }
  }
}
