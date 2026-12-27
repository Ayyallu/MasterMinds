import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

/// In the phone's time zone, with its name.
String showTime(BuildContext context, DateTime time) =>
    showTimeIn(Localizations.localeOf(context).languageCode, time);

String showTimeIn(String language, DateTime time) {
  final local = time.toLocal();
  final date = DateFormat.yMMMEd(language).format(local);
  // Clock and zone read left to right in every language.
  final clock = DateFormat.jm(language == 'ur' ? 'en' : language).format(local);
  return _join(language == 'ur', [date, '$clock ${local.timeZoneName}'], ' ');
}

/// Joins texts that may be in different scripts. In a right-to-left language
/// each keeps its own direction, else numbers and names change places.
String joinParts(BuildContext context, List<String> parts, [String separator = ' · ']) =>
    _join(Directionality.of(context) == TextDirection.rtl, parts, separator);

String _join(bool rightToLeft, List<String> parts, String separator) =>
    rightToLeft ? parts.map((p) => '\u2068$p\u2069').join(separator) : parts.join(separator);
