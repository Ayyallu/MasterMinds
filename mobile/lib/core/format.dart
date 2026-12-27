import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';
import 'package:timezone/data/latest.dart' as zones;
import 'package:timezone/timezone.dart' as tz;

import 'strings.dart';

/// In the phone's time zone, with its name.
String showTime(BuildContext context, DateTime time) =>
    showTimeIn(Localizations.localeOf(context).languageCode, time);

String showTimeIn(String language, DateTime time) {
  final local = time.toLocal();
  return _join(language == 'ur', [
    showDay(language, local),
    '${showClock(language, local)} ${local.timeZoneName}',
  ], ' ');
}

/// The fields of [time] as they are: convert it to the wanted zone first.
String showDay(String language, DateTime time) => DateFormat.yMMMEd(language).format(time);

/// Clock and zone read left to right in every language.
String showClock(String language, DateTime time) =>
    DateFormat.jm(language == 'ur' ? 'en' : language).format(time);

/// Joins texts that may be in different scripts. In a right-to-left language
/// each keeps its own direction, else numbers and names change places.
String joinParts(BuildContext context, List<String> parts, [String separator = ' · ']) =>
    _join(Directionality.of(context) == TextDirection.rtl, parts, separator);

String _join(bool rightToLeft, List<String> parts, String separator) =>
    rightToLeft ? parts.map((p) => '\u2068$p\u2069').join(separator) : parts.join(separator);

/// The time zones the app knows, by name.
final Map<String, tz.Location> knownZones = () {
  zones.initializeTimeZones();
  return {...tz.timeZoneDatabase.locations, 'UTC': tz.UTC};
}();

/// In the exam's own time zone, and also in the phone's when that differs.
String showTimeInZone(BuildContext context, DateTime time, String zone) {
  final place = knownZones[zone];
  if (place == null) return showTime(context, time);
  final there = tz.TZDateTime.from(time, place);
  final language = Localizations.localeOf(context).languageCode;
  final text = '${joinParts(context, [showDay(language, there), showClock(language, there)], ' ')}\n$zone';
  if (there.timeZoneOffset == time.toLocal().timeZoneOffset) return text;
  return '$text\n${context.tr('app.yourTime', {'when': showTime(context, time)})}';
}

/// 12.5 as it is, 10.0 as 10.
String showNumber(num value) => value == value.roundToDouble() ? '${value.round()}' : '$value';
