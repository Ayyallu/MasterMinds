import 'dart:ui' as ui;

import 'package:flutter/foundation.dart' show Uint8List;
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';
import 'package:pdf/pdf.dart';
import 'package:pdf/widgets.dart' as pw;
import 'package:timezone/timezone.dart' as tz;

import '../../core/format.dart';
import '../../core/strings.dart';
import 'courses.dart';
import 'results.dart';

/// The mark sheet as pages for the printer (US-90).
///
/// The pages are drawn by Flutter and put into the PDF as pictures, because
/// the PDF package cannot write Hindi, Urdu or Tamil names correctly.
Future<Uint8List> markSheetPdf(BuildContext context, ExamReport report, MarkSheet sheet) => _pdf(
  report.title,
  _ExamSheet(report, sheet, Localizations.localeOf(context), Directionality.of(context)),
);

/// The internal marks of a course offering as pages for the printer (US-107),
/// with the same numbers as the CSV. [logo] is the college's, if it has one.
Future<Uint8List> internalMarkSheetPdf(BuildContext context, InternalMarkSheet sheet, Uint8List? logo) async {
  final (locale, direction) = (Localizations.localeOf(context), Directionality.of(context));
  ui.Image? picture;
  if (logo != null) {
    try {
      final frame = await (await ui.instantiateImageCodec(logo)).getNextFrame();
      picture = frame.image;
    } on Exception {
      picture = null;
    }
  }
  final painter = _InternalSheet(sheet, picture, locale, direction);
  try {
    return await _pdf(sheet.offering, painter);
  } finally {
    picture?.dispose();
  }
}

/// One exam's cell on the printed internal marks sheet: the weighted
/// contribution, as in the CSV, with a short mark where the better
/// supplementary result counts (US-108).
String internalSheetCell(MarkCell cell) => switch (cell.state) {
  'scored' when cell.supplementary != null => '${cell.weighted} ${tr('internalSheet.supplementaryShort')}',
  'scored' => cell.weighted,
  'absent' => tr('marksheet.absentShort'),
  _ => tr('marksheet.notScored'),
};

/// The footnote naming the supplementary exams whose results count on the
/// sheet, or null when none does (US-108).
String? internalSheetSupplementaryNote(InternalMarks marks) {
  final titles = {
    for (final r in marks.rows)
      for (final c in r.exams)
        if (c.supplementary case final s?) s.title,
  };
  return titles.isEmpty ? null : tr('internalSheet.supplementaryNote', {'v': titles.join('; ')});
}

Future<Uint8List> _pdf(String title, _Sheet painter) async {
  final document = pw.Document(title: title);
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

// A4 in points, drawn at 200 dots per inch.
const _size = Size(595, 842);
const _scale = 200 / 72;
const _margin = 40.0;
const _bottom = 842 - _margin;
const _padding = 5.0;

/// Draws A4 pages: lines of text, table rows that move to a new page when
/// full, and signature lines.
abstract class _Sheet {
  _Sheet(this.locale, this.direction);
  final Locale locale;
  final TextDirection direction;

  /// The width of each table column.
  List<double> get _widths;

  /// Draws everything, calling [_newPage] when a page is full.
  void _draw();

  final List<ui.Picture> _done = [];
  late ui.PictureRecorder _recorder;
  late Canvas _canvas;
  double _y = 0;

  Future<List<Uint8List>> pages() async {
    _newPage();
    _draw();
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

  /// Signature lines side by side, the first on the right in Urdu.
  void _signatures(String first, String second) {
    const width = 220.0;
    final right = _size.width - _margin - width;
    final (a, b) = direction == TextDirection.rtl ? (right, _margin) : (_margin, right);
    for (final (x, text) in [(a, first), (b, second)]) {
      _canvas.drawLine(Offset(x, _y), Offset(x + width, _y), Paint()..strokeWidth = .6);
      _text(text, width).paint(_canvas, Offset(x, _y + 4));
    }
  }
}

class _ExamSheet extends _Sheet {
  _ExamSheet(this.report, this.sheet, super.locale, super.direction);
  final ExamReport report;
  final MarkSheet sheet;

  // Number, roll number, name, marks, remarks.
  @override
  final List<double> _widths = const [40, 100, 195, 60, 120];

  @override
  void _draw() {
    _heading();
    _table();
    _ending();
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
    _signatures(tr('marksheet.examiner'), tr('marksheet.hod'));
  }
}

class _InternalSheet extends _Sheet {
  _InternalSheet(this.sheet, this.logo, super.locale, super.direction)
    : _widths = _columns(sheet.marks.exams.length);
  final InternalMarkSheet sheet;
  final ui.Image? logo;

  @override
  final List<double> _widths;

  /// Number, roll number, name, one column per counted exam, total.
  static List<double> _columns(int exams) {
    const free = 515.0 - 30 - 80 - 55;
    final exam = exams == 0 ? 0.0 : (free - 100) / exams;
    final width = exam.clamp(36.0, 70.0);
    return [30, 80, free - exams * width, for (var i = 0; i < exams; i++) width, 55];
  }

  @override
  void _draw() {
    _heading();
    _table();
    _ending();
  }

  void _heading() {
    if (logo case final image?) {
      const height = 48.0;
      final width = image.width * height / image.height;
      final box = Rect.fromLTWH((_size.width - width) / 2, _y, width, height);
      paintImage(canvas: _canvas, rect: box, image: image, fit: BoxFit.contain);
      _y += height + 6;
    }
    if (sheet.college.isNotEmpty) _line(sheet.college, size: 16, bold: true, align: TextAlign.center);
    _line(tr('internalSheet.title'), size: 13, bold: true, align: TextAlign.center, space: 6);
    // Marks that can still change are said to be so on the paper itself.
    if (sheet.provisional) {
      _line(tr('internalSheet.provisional'), size: 12, bold: true, align: TextAlign.center, space: 2);
      _line(tr('internalSheet.provisionalWhy'), size: 9, align: TextAlign.center);
    }
    _y += 6;
    final facts = {
      if (sheet.course.isNotEmpty) 'marksheet.course': sheet.course,
      'marksheet.section': sheet.offering,
      'internalSheet.term': ?sheet.term,
      if (sheet.sections.isNotEmpty) 'internalSheet.sections': sheet.sections.join(', '),
      'internalSheet.department': ?sheet.department,
      if (sheet.faculty.isNotEmpty) 'internalSheet.faculty': sheet.faculty.join(', '),
      'internalSheet.maxMarks': sheet.marks.max,
      'internalSheet.printedOn': ?_date(),
    };
    for (final MapEntry(:key, :value) in facts.entries) {
      _line('${tr(key)}: $value', size: 10.5, space: 2);
    }
    _y += 10;
  }

  /// The day it was printed, where the college is.
  String? _date() {
    final at = sheet.printedAt;
    if (at == null) return null;
    final zone = knownZones[sheet.zone];
    return DateFormat.yMMMd(locale.languageCode)
        .format(zone == null ? at.toLocal() : tz.TZDateTime.from(at, zone));
  }

  void _table() {
    final marks = sheet.marks;
    if (marks.rows.isEmpty) {
      _line(tr('internalMarks.noStudentsAreRegisteredIn'));
      return;
    }
    final head = [
      tr('marksheet.sno'),
      tr('marksheet.rollNo'),
      tr('marksheet.name'),
      for (final e in marks.exams)
        tr('internalSheet.examColumn', {'exam': '${e.type} ${e.title}', 'weightage': e.weightage}),
      tr('internalSheet.total', {'internal_max': marks.max}),
    ];
    _row(head, bold: true);
    for (final (i, row) in marks.rows.indexed) {
      final cells = [
        '${i + 1}',
        row.rollNumber ?? '-',
        row.name,
        for (final c in row.exams) internalSheetCell(c),
        row.total,
      ];
      if (_y + _height(cells) > _bottom) {
        _newPage();
        _row(head, bold: true);
      }
      _row(cells);
    }
  }

  void _ending() {
    const needed = 110.0;
    if (_y + needed > _bottom) _newPage();
    _y += 10;
    _line(tr('internalSheet.legend'), size: 9);
    if (internalSheetSupplementaryNote(sheet.marks) case final note?) _line(note, size: 9);
    if (sheet.marks.notCounted.isNotEmpty) {
      _line(tr('internalMarks.notCountedYet', {'v': sheet.marks.notCounted.join('; ')}), size: 9);
    }
    _y += 44;
    _signatures(tr('internalSheet.facultySign'), tr('marksheet.hod'));
  }
}
