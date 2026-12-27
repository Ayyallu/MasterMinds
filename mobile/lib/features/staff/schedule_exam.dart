import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import 'exams.dart';

/// Start and end as wall-clock times of a time zone (US-85).
class ScheduleDialog extends StatefulWidget {
  const ScheduleDialog({super.key, required this.exam, required this.zone, required this.send});
  final ExamDetail exam;
  final String zone;
  final Future<void> Function(Map<String, Object?> body) send;

  @override
  State<ScheduleDialog> createState() => _ScheduleDialogState();
}

class _ScheduleDialogState extends State<ScheduleDialog> {
  late String _zone = knownZones.containsKey(widget.zone) ? widget.zone : 'UTC';

  // Wall-clock values, kept when the zone changes; UTC only as a container.
  late DateTime? _start = _wall(widget.exam.startAt);
  late DateTime? _end = _wall(widget.exam.endAt);

  DateTime? _wall(DateTime? time) {
    if (time == null) return null;
    final t = tz.TZDateTime.from(time, knownZones[_zone]!);
    return DateTime.utc(t.year, t.month, t.day, t.hour, t.minute);
  }

  DateTime _instant(DateTime wall) =>
      tz.TZDateTime(knownZones[_zone]!, wall.year, wall.month, wall.day, wall.hour, wall.minute).toUtc();

  Future<DateTime?> _pick(DateTime? value) async {
    final now = _wall(DateTime.now())!;
    final today = DateTime.utc(now.year, now.month, now.day);
    final initial = value ?? now;
    final day = await showDatePicker(
      context: context,
      initialDate: initial.isBefore(today) ? today : initial,
      firstDate: today,
      lastDate: DateTime.utc(now.year + 3),
    );
    if (day == null || !mounted) return null;
    final time = await showTimePicker(
      context: context,
      initialTime: value == null ? const TimeOfDay(hour: 9, minute: 0) : TimeOfDay.fromDateTime(value),
    );
    return time == null ? null : DateTime.utc(day.year, day.month, day.day, time.hour, time.minute);
  }

  Future<void> _pickStart() async {
    final start = await _pick(_start);
    if (start == null || !mounted) return;
    setState(() {
      // The end keeps its distance; the first time it is the exam's length.
      final length = _start != null && _end != null && _end!.isAfter(_start!)
          ? _end!.difference(_start!)
          : Duration(minutes: widget.exam.minutes);
      _start = start;
      _end = start.add(length);
    });
  }

  Future<void> _pickEnd() async {
    final end = await _pick(_end ?? _start);
    if (end != null && mounted) setState(() => _end = end);
  }

  Future<void> _pickZone() async {
    final zone = await pickOne(
      context,
      title: tr('adminExamsExamId.timeZone'),
      items: knownZones.keys.toList()..sort(),
      label: (zone) => zone,
    );
    if (zone != null && mounted) setState(() => _zone = zone);
  }

  @override
  Widget build(BuildContext context) {
    final language = Localizations.localeOf(context).languageCode;
    String? show(DateTime? wall) =>
        wall == null ? null : joinParts(context, [showDay(language, wall), showClock(language, wall)], ' ');
    return FormDialog(
      title: context.tr('adminExamsExamId.scheduleExam'),
      confirm: context.tr('adminExamsExamId.schedule'),
      check: () {
        if (_start == null || _end == null) return tr('app.chooseTimes');
        return _instant(_end!).isAfter(_instant(_start!)) ? null : tr('app.endAfterStart');
      },
      send: () => widget.send({
        'start_at': _instant(_start!).toIso8601String(),
        'end_at': _instant(_end!).toIso8601String(),
        'timezone': _zone,
      }),
      children: [
        PickField(label: context.tr('adminExamsExamId.timeZone'), value: _zone, onTap: _pickZone),
        Text(context.tr('app.zoneTimes'), style: mutedText(context)),
        PickField(
          label: context.tr('adminExamsExamId.start'),
          value: show(_start),
          icon: Icons.calendar_today_outlined,
          onTap: _pickStart,
        ),
        PickField(
          label: context.tr('adminExamsExamId.end'),
          value: show(_end),
          icon: Icons.calendar_today_outlined,
          onTap: _pickEnd,
        ),
      ],
    );
  }
}
