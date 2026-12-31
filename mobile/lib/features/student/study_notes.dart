import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../auth/session.dart';
import 'exam.dart';

/// When an exam was, as it went into the person's own calendar.
typedef Planned = ({DateTime start, DateTime end});
typedef StudyNotes = ({bool demoDone, Map<int, Planned> added});

/// What the app remembers for one person on this phone: the demo (US-127) and
/// the exams they put into their own calendar (US-128). Another person's
/// notes replace them.
final studyNotesProvider = NotifierProvider.family<StudyNotesController, StudyNotes, int>(
  StudyNotesController.new,
);

class StudyNotesController extends Notifier<StudyNotes> {
  StudyNotesController(this.userId);
  final int userId;

  @override
  StudyNotes build() {
    try {
      final j = jsonDecode(ref.read(settingsProvider).studyNotes ?? '') as Map<String, Object?>;
      if (j['user'] == userId) {
        return (
          demoDone: j['demo'] == true,
          added: {
            for (final MapEntry(:key, :value) in (j['added']! as Map<String, Object?>).entries)
              int.parse(key): (
                start: DateTime.parse((value! as List<Object?>)[0]! as String),
                end: DateTime.parse((value as List<Object?>)[1]! as String),
              ),
          },
        );
      }
    } on Object {
      /* nothing yet, or written by another version */
    }
    return (demoDone: false, added: const {});
  }

  Future<void> demoFinished() => _save((demoDone: true, added: state.added));

  Future<void> addedToCalendar(StudentExam exam) => _save((
    demoDone: state.demoDone,
    added: {...state.added, exam.id: (start: exam.startAt!, end: exam.endAt!)},
  ));

  Future<void> _save(StudyNotes notes) {
    state = notes;
    return ref
        .read(settingsProvider)
        .setStudyNotes(
          jsonEncode({
            'user': userId,
            'demo': notes.demoDone,
            'added': {
              for (final MapEntry(:key, :value) in notes.added.entries)
                '$key': [value.start.toUtc().toIso8601String(), value.end.toUtc().toIso8601String()],
            },
          }),
        );
  }
}

/// Scheduled or open, so its times can go into a calendar.
bool canAddToCalendar(StudentExam e) => e.isUpcoming && e.startAt != null && e.endAt != null;

/// Added on this phone, and then planned for another time.
bool wasMoved(StudentExam e, StudyNotes notes) {
  final added = notes.added[e.id];
  return added != null &&
      canAddToCalendar(e) &&
      !(added.start.isAtSameMomentAs(e.startAt!) && added.end.isAtSameMomentAs(e.endAt!));
}
