import 'dart:convert';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import 'question_image.dart';

/// `GET /attempts/{id}`: the questions in this student's order, never keys.
class Attempt {
  const Attempt({
    required this.id,
    required this.examId,
    required this.number,
    required this.status,
    required this.deadline,
    required this.secondsLeft,
    required this.questions,
    this.practice = false,
  });

  final int id;
  final int examId;

  /// US-106: a practice attempt, whose result opens straight after submitting.
  final bool practice;
  final int number;
  final String status;
  final DateTime? deadline;
  final int secondsLeft;
  final List<Question> questions;

  bool get isOpen => status == 'in_progress';

  factory Attempt.fromJson(Map<String, Object?> j) => Attempt(
    id: j['id']! as int,
    examId: j['exam_id']! as int,
    practice: j['practice'] as bool? ?? false,
    number: j['attempt_no']! as int,
    status: j['status']! as String,
    deadline: DateTime.tryParse(j['deadline_at'] as String? ?? ''),
    secondsLeft: j['seconds_remaining']! as int,
    questions: [
      for (final q in j['questions']! as List<Object?>) Question.fromJson(q! as Map<String, Object?>),
    ],
  );

  /// Throws an [ApiException] when the answer has an unexpected shape.
  static Attempt parse(Object? json) {
    try {
      return Attempt.fromJson(json! as Map<String, Object?>);
    } on Object {
      throw ApiException(0, tr('app.serverError'));
    }
  }

  Map<String, Object?> toJson() => {
    'id': id,
    'exam_id': examId,
    'practice': practice,
    'attempt_no': number,
    'status': status,
    'deadline_at': deadline?.toIso8601String(),
    'seconds_remaining': secondsLeft,
    'questions': [for (final q in questions) q.toJson()],
  };
}

class Question {
  const Question({
    required this.id,
    required this.type,
    required this.text,
    required this.marks,
    required this.options,
    this.answer,
    this.image,
  });

  /// The id of the question's version.
  final int id;
  final String type;
  final String text;
  final num marks;
  final List<({int id, String text, QuestionImageRef? image})> options;
  final Answer? answer;

  /// US-12: an image shown with the question.
  final QuestionImageRef? image;

  bool get isNumber => type == 'numerical';
  bool get allowsSeveral => type == 'multi_mcq';

  /// US-11: answered in words; the longest answer the server takes, else null.
  int? get textLimit => textLimits[type];

  factory Question.fromJson(Map<String, Object?> j) => Question(
    id: j['question_version_id']! as int,
    type: j['type']! as String,
    text: j['text']! as String,
    marks: j['marks']! as num,
    options: [
      for (final o in (j['options']! as List<Object?>).cast<Map<String, Object?>>())
        (id: o['id']! as int, text: o['text']! as String, image: QuestionImageRef.fromJson(o['image'])),
    ],
    answer: j['answer'] == null ? null : Answer.fromJson(j['answer']! as Map<String, Object?>),
    image: QuestionImageRef.fromJson(j['image']),
  );

  Map<String, Object?> toJson() => {
    'question_version_id': id,
    'type': type,
    'text': text,
    'marks': marks,
    'options': [
      for (final o in options) {'id': o.id, 'text': o.text, 'image': ?o.image?.toJson()},
    ],
    'answer': answer?.toJson(),
    'image': ?image?.toJson(),
  };
}

/// US-11: characters a student may write, as `ANSWER_TEXT_LIMITS` in
/// `backend/app/models.py`.
const textLimits = {'short_answer': 1000, 'essay': 10000};

/// Chosen options, a typed number or written words; equal when the server
/// would store the same.
class Answer {
  const Answer.options(List<int> this.options) : number = null, text = null;
  const Answer.number(String this.number) : options = null, text = null;
  const Answer.text(String this.text) : options = null, number = null;

  final List<int>? options;
  final String? number;
  final String? text;

  bool get isEmpty =>
      (options?.isEmpty ?? true) && (number?.trim().isEmpty ?? true) && (text?.trim().isEmpty ?? true);

  /// A half-typed number stays on the phone: the server would refuse it.
  bool get isComplete => number == null || number!.trim().isEmpty || isExamNumber(number!);

  factory Answer.fromJson(Map<String, Object?> j) => switch (j) {
    {'text': final String text} => Answer.text(text),
    {'numerical_value': final String number} => Answer.number(number),
    _ => Answer.options((j['selected_option_ids'] as List<Object?>? ?? const []).cast<int>().toList()),
  };

  Map<String, Object?> toJson() => text != null
      ? {'text': text}
      : number != null
      ? {'numerical_value': number}
      : {'selected_option_ids': options};

  @override
  bool operator ==(Object other) => other is Answer && jsonEncode(toJson()) == jsonEncode(other.toJson());

  @override
  int get hashCode => jsonEncode(toJson()).hashCode;
}

/// A number that the server accepts, such as "3", "-0.5" or "1e3". The limits
/// are those of `parse_bounded` in `backend/app/numbers.py`.
bool isExamNumber(String typed) {
  final text = typed.trim();
  final m = RegExp(r'^[-+]?(?:(\d+)(?:\.(\d*))?|\.(\d+))(?:[eE]([-+]?\d+))?$').firstMatch(text);
  if (m == null || text.length > 40) return false;
  final whole = m[1] ?? '';
  final first = (whole + (m[2] ?? m[3] ?? '')).indexOf(RegExp('[1-9]'));
  if (first < 0) return true; // zero
  final power = whole.length - 1 - first + (double.parse(m[4] ?? '0'));
  return power.abs() <= 30;
}
