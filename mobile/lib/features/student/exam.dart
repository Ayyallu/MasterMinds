import '../../core/api_client.dart';
import '../../core/strings.dart';

/// Whose list it is: one person's list can never be shown to another.
typedef Student = ({int userId, int collegeId});

/// One row of `GET /student/exams`. Only what the screens show is kept.
class StudentExam {
  const StudentExam({
    required this.id,
    required this.collegeId,
    required this.title,
    required this.course,
    required this.status,
    required this.durationMinutes,
    required this.attemptLimit,
    required this.published,
    required this.canStart,
    required this.attempts,
    this.type,
    this.startAt,
    this.endAt,
    this.entryClosed = false,
    this.practice = false,
    this.aiMarking = false,
    this.timeZone,
    this.passPercent,
  });

  final int id;
  final int collegeId;
  final String title;

  /// "CS301 Operating Systems", else the offering's name, else empty.
  final String course;
  final String? type;
  final String status;
  final DateTime? startAt;
  final DateTime? endAt;
  final int durationMinutes;
  final int attemptLimit;
  final bool published;
  final bool canStart;

  /// The exam is open, but new attempts are no longer let in.
  final bool entryClosed;
  final List<ExamAttempt> attempts;

  /// US-106: a practice test (unmarked, take it again, answers shown after submit).
  final bool practice;

  /// US-113: AI may suggest marks for the written answers of this exam.
  final bool aiMarking;

  /// The zone the college planned it in, such as "Asia/Kolkata".
  final String? timeZone;

  /// US-130: what a skill test needs to pass.
  final int? passPercent;

  ExamAttempt? get inProgress => attempts.where((a) => a.isOpen).firstOrNull;
  Iterable<ExamAttempt> get finished => attempts.where((a) => !a.isOpen);
  bool get isUpcoming => status == 'live' || status == 'scheduled';
  bool get isWaiting => !published && finished.isNotEmpty;

  factory StudentExam.fromJson(Map<String, Object?> j) => StudentExam(
    id: j['id']! as int,
    collegeId: j['institution_id']! as int,
    title: j['title']! as String,
    course: j['course_code'] != null
        ? '${j['course_code']} ${j['course_name'] ?? ''}'.trim()
        : j['offering_name'] as String? ?? '',
    type: j['exam_type'] as String?,
    status: j['status']! as String,
    startAt: _time(j['start_at']),
    endAt: _time(j['end_at']),
    durationMinutes: j['duration_minutes']! as int,
    attemptLimit: j['attempt_limit']! as int,
    published: j['results_published']! as bool,
    canStart: j['can_start']! as bool,
    entryClosed: j['entry_closed'] as bool? ?? false,
    practice: j['practice'] as bool? ?? false,
    aiMarking: j['ai_marking'] as bool? ?? false,
    timeZone: j['time_zone'] as String?,
    passPercent: j['pass_percent'] as int?,
    attempts: [
      for (final a in (j['attempts']! as List<Object?>).cast<Map<String, Object?>>()) ExamAttempt.fromJson(a),
    ],
  );

  StudentExam withAttempt(ExamAttempt attempt) => StudentExam(
    id: id,
    collegeId: collegeId,
    title: title,
    course: course,
    type: type,
    status: status,
    startAt: startAt,
    endAt: endAt,
    durationMinutes: durationMinutes,
    attemptLimit: attemptLimit,
    published: published,
    canStart: false,
    entryClosed: entryClosed,
    practice: practice,
    aiMarking: aiMarking,
    timeZone: timeZone,
    passPercent: passPercent,
    attempts: [...attempts, attempt],
  );

  /// The same shape as the API's, so [StudentExam.fromJson] reads it back.
  Map<String, Object?> toJson() => {
    'id': id,
    'institution_id': collegeId,
    'title': title,
    'offering_name': course,
    'exam_type': type,
    'status': status,
    'start_at': startAt?.toUtc().toIso8601String(),
    'end_at': endAt?.toUtc().toIso8601String(),
    'duration_minutes': durationMinutes,
    'attempt_limit': attemptLimit,
    'results_published': published,
    'can_start': canStart,
    'entry_closed': entryClosed,
    'practice': practice,
    'ai_marking': aiMarking,
    'time_zone': timeZone,
    'pass_percent': passPercent,
    'attempts': [for (final a in attempts) a.toJson()],
  };

  /// Throws an [ApiException] when the answer has an unexpected shape.
  static List<StudentExam> parseList(Object? json) {
    try {
      return [for (final e in json! as List<Object?>) StudentExam.fromJson(e! as Map<String, Object?>)];
    } on Object {
      throw ApiException(0, tr('app.serverError'));
    }
  }
}

class ExamAttempt {
  const ExamAttempt({required this.id, required this.number, required this.status, this.marks, this.total});

  final int id;
  final int number;
  final String status;
  final num? marks;
  final num? total;

  bool get isOpen => status == 'in_progress';

  factory ExamAttempt.fromJson(Map<String, Object?> j) => ExamAttempt(
    id: j['id']! as int,
    number: j['attempt_no']! as int,
    status: j['status']! as String,
    marks: j['awarded_marks'] as num?,
    total: j['total_marks'] as num?,
  );

  Map<String, Object?> toJson() => {
    'id': id,
    'attempt_no': number,
    'status': status,
    'awarded_marks': marks,
    'total_marks': total,
  };
}

/// The server's times are UTC, also when one comes without a zone.
DateTime? _time(Object? value) {
  if (value == null) return null;
  final time = DateTime.parse(value as String);
  return time.isUtc
      ? time
      : DateTime.utc(time.year, time.month, time.day, time.hour, time.minute, time.second);
}

/// 7.0 is shown as 7, 7.25 as 7.25.
String showMarks(num value) => value == value.roundToDouble() ? '${value.round()}' : '$value';
