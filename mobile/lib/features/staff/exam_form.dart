import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exams.dart';
import 'labels.dart';
import 'questions.dart';
import 'staff.dart';

const examTypes = [
  'CIA-1',
  'CIA-2',
  'Mid-semester',
  'End-semester',
  'Quiz',
  'Practical',
  practiceType,
  supplementary,
  skillTest,
];

/// US-106: practice tests never count, so their weightage is always 0.
const practiceType = 'Practice';

/// US-108: for students absent from, or below the pass mark in, a held exam.
const supplementary = 'Supplementary';

/// US-130: gives a certificate to who passes, and never counts either.
const skillTest = 'Skill test';
const _held = {'closed', 'results_pending', 'published', 'archived'};

/// A new exam, or a draft to change (US-84).
class ExamForm extends ConsumerWidget {
  const ExamForm({super.key, required this.session, this.examId});
  final SignedInStaff session;
  final int? examId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final id = examId;
    if (id == null) return _Form(staff: session.staff);
    final provider = examDetailProvider((staff: session.staff, id: id));
    final state = ref.watch(provider);
    if (state.value case final exam?) return _Form(staff: session.staff, exam: exam);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('examForm.editDraftExam'))),
      body: PageList(
        onRefresh: () async => ref.invalidate(provider),
        children: [
          if (state.error case final error? when !state.isLoading) ...[
            Notice(error is ApiException ? error.message : context.tr('app.serverError')),
            FilledButton(onPressed: () => ref.invalidate(provider), child: Text(context.tr('app.retry'))),
          ] else
            const PageLoading(),
        ],
      ),
    );
  }
}

class _Rule {
  _Rule({String count = '5', this.type, this.difficulty, this.bloom, this.outcome, this.topicId, this.topic})
    : count = TextEditingController(text: count);

  _Rule.fromJson(Map<String, Object?> j)
    : count = TextEditingController(text: j['count'] as String? ?? ''),
      type = j['type'] as String?,
      difficulty = j['difficulty'] as String?,
      bloom = j['bloom'] as String?,
      outcome = j['outcome'] as int?,
      topicId = j['topic'] as int?,
      topic = j['topic_name'] as String?;

  final TextEditingController count;
  String? type;
  String? difficulty;
  String? bloom;
  int? outcome;

  /// Set by other clients; kept as it is.
  final int? topicId;

  /// US-15: as written on the questions.
  String? topic;

  Map<String, Object?> toJson() => {
    'count': count.text,
    'type': type,
    'difficulty': difficulty,
    'bloom': bloom,
    'outcome': outcome,
    'topic': topicId,
    'topic_name': topic,
  };
}

class _Form extends ConsumerStatefulWidget {
  const _Form({required this.staff, this.exam});
  final Staff staff;
  final ExamDetail? exam;

  @override
  ConsumerState<_Form> createState() => _FormState();
}

class _FormState extends ConsumerState<_Form> {
  final _title = TextEditingController();
  final _weightage = TextEditingController();
  final _minutes = TextEditingController();
  final _attempts = TextEditingController();
  final _lateEntry = TextEditingController();
  final _passMark = TextEditingController();
  final _skill = TextEditingController();
  final _passPercent = TextEditingController();
  int? _offering;
  int? _original;
  String? _type;
  bool _afterClose = false;
  bool _randomize = true;
  bool _negative = false;
  List<_Rule> _rules = [];

  /// US-115: questions chosen on the website. The server keeps them when they
  /// are not sent, unless the course changes.
  late final int _chosenBefore = widget.exam?.chosen ?? 0;

  bool _keepsChosen(List<Offering> offerings) =>
      _chosenBefore > 0 &&
      (_offering == widget.exam?.offeringId ||
          _chosen(offerings)?.courseId ==
              offerings.where((o) => o.id == widget.exam?.offeringId).firstOrNull?.courseId);

  /// The entries before anything was typed.
  late final Map<String, Object?> _first = _start(widget.exam);
  bool _restored = false;

  String get _name => widget.exam == null ? 'exam.new.${widget.staff.collegeId}' : 'exam.${widget.exam!.id}';

  @override
  void initState() {
    super.initState();
    _fill(_first);
    final saved = ref.read(userStoreProvider).form(widget.staff.userId, _name);
    // Not when the exam was changed elsewhere in the meantime.
    if (saved == null || jsonEncode(saved['from']) != jsonEncode(_first)) return;
    try {
      _fill(saved['entries']! as Map<String, Object?>);
      _restored = true;
    } on Object {
      _fill(_first); // written by another version
    }
  }

  @override
  void dispose() {
    for (final c in [
      _title,
      _weightage,
      _minutes,
      _attempts,
      _lateEntry,
      _passMark,
      _skill,
      _passPercent,
      ..._rules.map((r) => r.count),
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  static Map<String, Object?> _start(ExamDetail? e) => {
    'title': e?.title ?? '',
    'offering': e?.offeringId,
    'type': e?.type,
    'weightage': e?.weightage == null ? '' : showNumber(e!.weightage!),
    'original': e?.originalId,
    'pass_mark': e?.passMark == null ? '' : showNumber(e!.passMark!),
    'skill': e?.skill ?? '',
    'pass_percent': '${e?.passPercent ?? ''}',
    'minutes': '${e?.minutes ?? 60}',
    'attempts': '${e?.attempts ?? 1}',
    'late': '${e?.lateEntry ?? 0}',
    'after_close': e?.releasedAfterClose ?? false,
    'randomize': e?.randomize ?? true,
    'negative': e?.negativeMarking ?? false,
    'rules': [
      if (e == null || (e.rules.isEmpty && e.chosen == 0))
        _Rule(count: '10').toJson()
      else
        for (final r in e.rules)
          _Rule(
            count: '${r.count}',
            type: r.type,
            difficulty: r.difficulty,
            bloom: r.bloom,
            outcome: r.outcomeId,
            topicId: r.topicId,
            topic: r.topic,
          ).toJson(),
    ],
  };

  void _fill(Map<String, Object?> j) {
    _title.text = j['title']! as String;
    _offering = j['offering'] as int?;
    _type = j['type'] as String?;
    _weightage.text = j['weightage']! as String;
    _original = j['original'] as int?;
    _passMark.text = j['pass_mark']! as String;
    // Not in entries that an older version of the app kept.
    _skill.text = j['skill'] as String? ?? '';
    _passPercent.text = j['pass_percent'] as String? ?? '';
    _minutes.text = j['minutes']! as String;
    _attempts.text = j['attempts']! as String;
    _lateEntry.text = j['late']! as String;
    _afterClose = j['after_close']! as bool;
    _randomize = j['randomize']! as bool;
    _negative = j['negative']! as bool;
    _rules = [for (final r in j['rules']! as List<Object?>) _Rule.fromJson(r! as Map<String, Object?>)];
  }

  Map<String, Object?> _entries() => {
    'title': _title.text,
    'offering': _offering,
    'type': _type,
    'weightage': _weightage.text,
    'original': _original,
    'pass_mark': _passMark.text,
    'skill': _skill.text,
    'pass_percent': _passPercent.text,
    'minutes': _minutes.text,
    'attempts': _attempts.text,
    'late': _lateEntry.text,
    'after_close': _afterClose,
    'randomize': _randomize,
    'negative': _negative,
    'rules': [for (final r in _rules) r.toJson()],
  };

  /// Every change goes to the phone at once: it may close the app any time.
  void _change([VoidCallback? change]) {
    setState(change ?? () {});
    final entries = _entries();
    ref
        .read(userStoreProvider)
        .saveForm(
          widget.staff.userId,
          _name,
          jsonEncode(entries) == jsonEncode(_first) ? null : {'from': _first, 'entries': entries},
        );
  }

  void _startAgain() {
    ref.read(userStoreProvider).saveForm(widget.staff.userId, _name, null);
    setState(() {
      _fill(_first);
      _restored = false;
    });
  }

  Offering? _chosen(List<Offering> offerings) => offerings.where((o) => o.id == _offering).firstOrNull;

  void _chooseOffering(int? id, List<Offering> offerings) {
    final before = _chosen(offerings)?.courseId;
    _change(() {
      _offering = id;
      // Outcomes belong to one course.
      if (_chosen(offerings)?.courseId != before) {
        for (final rule in _rules) {
          rule
            ..outcome = null
            ..topic = null;
        }
      }
    });
  }

  /// With a point, also when the phone's keyboard has a comma.
  num? get _weight {
    final text = _weightage.text.trim().replaceAll(',', '.');
    return RegExp(r'^\d{1,3}(\.\d{1,2})?$').hasMatch(text) ? num.parse(text) : null;
  }

  bool get _neverCounts => _type == practiceType || _type == skillTest;

  num? get _pass {
    final text = _passMark.text.trim().replaceAll(',', '.');
    return RegExp(r'^\d{1,5}(\.\d{1,2})?$').hasMatch(text) ? num.parse(text) : null;
  }

  /// The held, regular exams of the chosen offering, which can be supplemented.
  List<StaffExam> _originals(List<StaffExam> exams) => [
    for (final e in exams)
      if (e.offeringId == _offering &&
          _held.contains(e.status) &&
          e.type != supplementary &&
          e.type != practiceType &&
          e.type != skillTest &&
          e.originalId == null)
        e,
  ];

  String? _check() {
    if (_title.text.trim().isEmpty) return tr('app.titleRequired');
    if (_offering == null) return tr('examForm.selectACourseOfferingBefore');
    if (_type == null) return tr('examForm.chooseAnExamType');
    if (_type == supplementary) {
      final exams = ref.read(staffExamsProvider(widget.staff)).value ?? const <StaffExam>[];
      final original = _originals(exams).where((e) => e.id == _original).firstOrNull;
      if (original == null) return tr('examForm.chooseTheOriginalExam');
      final pass = _pass;
      final total = original.totalMarks ?? 0;
      if (pass == null || pass > total) return tr('examForm.enterAPassMarkBetween', {'total': '$total'});
    } else {
      final weight = _neverCounts ? 0 : _weight;
      if (weight == null || weight > 100) return tr('examForm.enterAWeightageBetween0');
      if (_type == skillTest) {
        if (_skill.text.trim().isEmpty) return tr('examForm.nameTheSkill');
        final percent = int.tryParse(_passPercent.text.trim());
        if (percent == null || percent < 1 || percent > 100) return tr('examForm.enterAPassPercent');
      }
    }
    if (_rules.isEmpty && !_keepsChosen(ref.read(offeringsProvider(widget.staff)).value ?? const [])) {
      return tr('examChoice.chooseOrAddRule');
    }
    return wholeNumberProblem(tr('examForm.durationMin'), _minutes.text) ??
        wholeNumberProblem(tr('examForm.attemptLimit'), _attempts.text) ??
        wholeNumberProblem(tr('examForm.lateEntryMin'), _lateEntry.text, min: 0, max: 1440) ??
        [
          for (final (i, rule) in _rules.indexed)
            wholeNumberProblem(tr('app.rule', {'n': '${i + 1}'}), rule.count.text),
        ].nonNulls.firstOrNull;
  }

  Future<void> _send() async {
    final body = {
      'title': _title.text.trim(),
      'course_offering_id': _offering,
      'exam_type': _type,
      'weightage': _type == supplementary ? null : (_neverCounts ? 0 : _weight),
      if (_type == skillTest) ...{
        'skill_name': _skill.text.trim(),
        'pass_percent': int.parse(_passPercent.text.trim()),
      },
      if (_type == supplementary) ...{'original_exam_id': _original, 'pass_mark': _pass},
      'duration_minutes': int.parse(_minutes.text),
      'attempt_limit': int.parse(_attempts.text),
      'late_entry_minutes': int.parse(_lateEntry.text),
      'randomize': _randomize,
      'negative_marking': _negative,
      'result_release_rule': _afterClose ? 'after_close' : 'manual',
      // Left out for a new exam: the server uses the college's time zone.
      'timezone': ?widget.exam?.zone,
      'distribution': [
        for (final r in _rules)
          {
            'count': int.parse(r.count.text),
            'type': ?r.type,
            'difficulty': ?r.difficulty,
            'topic_id': ?r.topicId,
            'topic': ?r.topic,
            'bloom_level': ?r.bloom,
            'co_id': ?r.outcome,
          },
      ],
    };
    final api = ref.read(sessionApiProvider);
    final path = '/institutions/${widget.staff.collegeId}/exams';
    final exam = widget.exam;
    final answer = exam == null
        ? await api.post(path, body: body)
        : await api.put('$path/${exam.id}', body: body);
    ref.read(userStoreProvider).saveForm(widget.staff.userId, _name, null);
    if (!mounted) return;
    ref
      ..invalidate(staffExamsProvider(widget.staff))
      ..invalidate(dashboardProvider(widget.staff));
    showMessage(context, tr('app.examSaved'));
    if (exam != null) {
      context.pop();
    } else {
      context.pushReplacement('/staff/exams/${readJson(answer, (j) => j['id']! as int)}');
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(offeringsProvider(widget.staff));
    final offerings = state.value ?? const <Offering>[];
    final courseId = _chosen(offerings)?.courseId;
    final outcomes = courseId == null
        ? const <Outcome>[]
        : ref.watch(outcomesProvider((staff: widget.staff, courseId: courseId))).value ?? const <Outcome>[];
    final topics = courseId == null
        ? const <ExamTopic>[]
        : ref
                  .watch(
                    examTopicsProvider((
                      staff: widget.staff,
                      offeringId: _offering!,
                      practice: _type == practiceType,
                    )),
                  )
                  .value ??
              const <ExamTopic>[];
    final total = _rules.fold(0, (n, r) => n + (int.tryParse(r.count.text) ?? 0));
    final isSupplementary = _type == supplementary;
    final exams = isSupplementary ? ref.watch(staffExamsProvider(widget.staff)) : null;
    final originals = _originals(exams?.value ?? const []);
    final original = originals.where((e) => e.id == _original).firstOrNull;
    final late = int.tryParse(_lateEntry.text) ?? 0;
    return FormPage(
      title: context.tr(widget.exam == null ? 'examForm.createExam' : 'examForm.editDraftExam'),
      confirm: context.tr(widget.exam == null ? 'examForm.createDraft' : 'examForm.saveChanges'),
      check: _check,
      send: _send,
      children: [
        if (_restored)
          InfoCard(
            title: context.tr('app.entriesBack'),
            lines: const [],
            action: OutlinedButton(onPressed: _startAgain, child: Text(context.tr('app.startAgain'))),
          ),
        if (widget.exam?.sentBackBecause case final reason?)
          Notice('${context.tr('reviewReason.examSentBack')} $reason', isError: false),
        TextField(
          controller: _title,
          onChanged: (_) => _change(),
          maxLength: 255,
          textCapitalization: TextCapitalization.sentences,
          decoration: InputDecoration(
            labelText: context.tr('examForm.examTitle'),
            hintText: context.tr('examForm.eGCs301Cia1'),
            counterText: '',
          ),
        ),
        if (state.error case final error? when !state.isLoading) ...[
          Notice(error is ApiException ? error.message : context.tr('examForm.couldNotLoadCourseOfferings')),
          OutlinedButton(
            onPressed: () => ref.invalidate(offeringsProvider(widget.staff)),
            child: Text(context.tr('app.retry')),
          ),
        ] else if (state.hasValue && offerings.isEmpty)
          Notice(context.tr('examForm.noCourseOfferingsAreAvailable'), isError: false)
        else
          ChoiceField<int>(
            label: context.tr('examForm.courseOffering'),
            value: _offering,
            options: [
              for (final o in offerings)
                (
                  o.id,
                  joinParts(context, [o.name, if (o.details.isNotEmpty) o.details]) +
                      context.tr('examForm.student', {'registered_count': '${o.students}'}),
                ),
            ],
            onChanged: state.hasValue ? (id) => _chooseOffering(id, offerings) : null,
          ),
        ChoiceField<String>(
          label: context.tr('examForm.examType'),
          value: _type,
          options: [for (final type in examTypes) (type, type)],
          onChanged: (type) => _change(() {
            _type = type;
            if (type == practiceType) {
              _weightage.text = '0';
              // US-11 and US-133: practice tests use only the four objective types, never hard ones.
              for (final rule in _rules) {
                if (writtenTypeTexts.containsKey(rule.type)) rule.type = null;
                if (rule.difficulty == 'hard') rule.difficulty = null;
              }
            }
          }),
        ),
        if (_type == practiceType) ...[
          Text(context.tr('examForm.practiceNeverCounts'), style: mutedText(context)),
          Notice(context.tr('examForm.practiceNote'), isError: false),
        ] else if (_type == skillTest) ...[
          Text(context.tr('examForm.skillNeverCounts'), style: mutedText(context)),
          TextField(
            controller: _skill,
            onChanged: (_) => _change(),
            maxLength: 120,
            textCapitalization: TextCapitalization.sentences,
            decoration: InputDecoration(
              labelText: context.tr('examForm.skillName'),
              helperText: context.tr('examForm.skillHint'),
              helperMaxLines: 3,
              counterText: '',
            ),
          ),
          NumberField(
            label: context.tr('examForm.passPercent'),
            controller: _passPercent,
            onChanged: (_) => _change(),
          ),
        ] else if (!isSupplementary)
          NumberField(
            label: context.tr('examForm.weightage'),
            helper: context.tr('examForm.shareOfTheCoursesFinal'),
            controller: _weightage,
            decimal: true,
            onChanged: (_) => _change(),
          )
        else ...[
          Text(context.tr('examForm.onlyStudentsAbsentOrBelow'), style: mutedText(context)),
          if (exams?.error case final error? when !exams!.isLoading) ...[
            Notice(error is ApiException ? error.message : context.tr('app.serverError')),
            OutlinedButton(
              onPressed: () => ref.invalidate(staffExamsProvider(widget.staff)),
              child: Text(context.tr('app.retry')),
            ),
          ] else if (exams?.hasValue == true && originals.isEmpty)
            Notice(context.tr('examForm.noHeldExamToSupplement'), isError: false)
          else
            ChoiceField<int>(
              label: context.tr('examForm.originalExam'),
              value: originals.any((e) => e.id == _original) ? _original : null,
              options: [
                for (final e in originals) (e.id, joinParts(context, [?e.type, e.title])),
              ],
              onChanged: exams?.hasValue == true ? (id) => _change(() => _original = id) : null,
            ),
          NumberField(
            label: context.tr('examForm.passMark'),
            helper: original == null
                ? null
                : context.tr('examForm.inMarksOfTheOriginal', {'total': '${original.totalMarks ?? 0}'}),
            controller: _passMark,
            decimal: true,
            onChanged: (_) => _change(),
          ),
        ],
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            Expanded(
              child: NumberField(
                label: context.tr('examForm.durationMin'),
                controller: _minutes,
                onChanged: (_) => _change(),
              ),
            ),
            // A practice test can be taken again as often as the window allows.
            if (_type != practiceType)
              Expanded(
                child: NumberField(
                  label: context.tr('examForm.attemptLimit'),
                  controller: _attempts,
                  onChanged: (_) => _change(),
                ),
              ),
          ],
        ),
        NumberField(
          label: context.tr('examForm.lateEntryMin'),
          helper: late > 0
              ? context.tr('examForm.studentsCannotStartMoreThan', {'lateEntry': '$late'})
              : context.tr('examForm.n0StudentsCanStartAny'),
          controller: _lateEntry,
          onChanged: (_) => _change(),
        ),
        Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 6,
          children: [
            ChoiceField<bool>(
              label: context.tr('examForm.resultRelease'),
              value: _afterClose,
              options: [
                (false, context.tr('examForm.manual')),
                (true, context.tr('examForm.automaticAfterClose')),
              ],
              onChanged: (value) => _change(() => _afterClose = value ?? false),
            ),
            Text(
              context.tr(
                _afterClose
                    ? 'examForm.scoredAndPublishedAutomaticallyWhen'
                    : 'examForm.anInstitutionAdminPublishesResults',
              ),
              style: mutedText(context),
            ),
          ],
        ),
        Card(
          child: Column(
            children: [
              SwitchListTile(
                title: Text(context.tr('examForm.randomizePerStudent')),
                value: _randomize,
                onChanged: (value) => _change(() => _randomize = value),
              ),
              SwitchListTile(
                title: Text(context.tr('examForm.negativeMarking')),
                value: _negative,
                onChanged: (value) => _change(() => _negative = value),
              ),
            ],
          ),
        ),
        if (_keepsChosen(offerings))
          InfoCard(
            title: context.tr('examChoice.chosenCount', {'n': '$_chosenBefore'}),
            lines: [Text(context.tr('app.chosenOnWebsite'))],
          ),
        PageHeading(context.tr('examForm.blueprintQuestion', {'totalQuestions': '$total'})),
        Text(context.tr('examForm.eachRuleDrawsApprovedQuestions'), style: mutedText(context)),
        for (final (i, rule) in _rules.indexed) _ruleCard(context, i, rule, outcomes, topics),
        OutlinedButton.icon(
          onPressed: () => _change(() => _rules.add(_Rule())),
          icon: const Icon(Icons.add),
          label: Text(context.tr('examForm.addRule')),
        ),
      ],
    );
  }

  Widget _ruleCard(BuildContext context, int i, _Rule rule, List<Outcome> outcomes, List<ExamTopic> topics) =>
      InfoCard(
        key: ObjectKey(rule),
        title: context.tr('app.rule', {'n': '${i + 1}'}),
        menu: _rules.length < 2 && _chosenBefore == 0
            ? null
            : IconButton(
                tooltip: context.tr('examForm.removeRule'),
                icon: const Icon(Icons.close),
                onPressed: () => _change(() => _rules.removeAt(i)),
              ),
        lines: [
          const SizedBox(height: 4),
          NumberField(
            label: context.tr('app.numberOfQuestions'),
            controller: rule.count,
            onChanged: (_) => _change(),
          ),
          const SizedBox(height: 4),
          ChoiceField<String>(
            label: context.tr('questionForm.type'),
            value: rule.type,
            none: context.tr('examForm.anyType'),
            options: choices(context, _type == practiceType ? typeTexts : allTypeTexts),
            onChanged: (value) => _change(() => rule.type = value),
          ),
          const SizedBox(height: 4),
          ChoiceField<String>(
            label: context.tr('questionForm.difficulty'),
            value: rule.difficulty,
            none: context.tr('examForm.anyLevel'),
            options: [
              for (final c in choices(context, difficultyTexts))
                if (c.$1 != 'hard' || _type != practiceType) c,
            ],
            onChanged: (value) => _change(() => rule.difficulty = value),
          ),
          const SizedBox(height: 4),
          ChoiceField<String>(
            label: context.tr('questionForm.bloomsLevel'),
            value: rule.bloom,
            none: context.tr('examForm.anyBloomsLevel'),
            options: choices(context, bloomTexts),
            onChanged: (value) => _change(() => rule.bloom = value),
          ),
          if (outcomes.isNotEmpty) ...[
            const SizedBox(height: 4),
            ChoiceField<int>(
              label: context.tr('questionForm.courseOutcome'),
              value: rule.outcome,
              none: context.tr('examForm.anyOutcome'),
              options: [for (final o in outcomes) (o.id, '${o.code} ${o.description}')],
              onChanged: (value) => _change(() => rule.outcome = value),
            ),
          ],
          if (topics.isNotEmpty || rule.topic != null) ...[
            const SizedBox(height: 4),
            ChoiceField<String>(
              label: context.tr('questionForm.topic'),
              value: rule.topic,
              none: context.tr('examForm.anyTopic'),
              options: [
                // One that no approved question has any more stays visible.
                if (rule.topic case final chosen? when !topics.any((t) => t.name == chosen)) (chosen, chosen),
                for (final t in topics) (t.name, '${t.name} (${t.questions})'),
              ],
              onChanged: (value) => _change(() => rule.topic = value),
            ),
          ],
          if (rule.topicId != null) IconLine(Icons.label_outline, context.tr('questionForm.topic')),
        ],
      );
}
