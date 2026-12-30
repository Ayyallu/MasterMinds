import 'dart:async';
import 'dart:math';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show NumberFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';
import '../exam/math_text.dart';
import 'ai.dart';
import 'exam_detail.dart' show FactsCard;
import 'labels.dart';
import 'questions.dart';
import 'staff.dart';
import 'syllabus.dart';

/// The most questions in one request, as on the website.
const maxAiQuestions = 50;
const _maxInstructions = 500;

/// Asks the AI for questions (US-88).
///
/// Every request has a key that is kept on the phone until its answer is
/// known. The server makes and charges a request with the same key only once,
/// so after a lost connection it is simply sent again.
class AiGenerate extends ConsumerStatefulWidget {
  const AiGenerate({super.key, required this.userId, required this.staff});
  final int userId;

  /// Null makes questions for the global library (US-101), which knows no
  /// courses, budget of a college or library to look in first.
  final Staff? staff;

  @override
  ConsumerState<AiGenerate> createState() => _AiGenerateState();
}

class _AiGenerateState extends ConsumerState<AiGenerate> {
  final _count = TextEditingController(text: '5');
  final _subject = TextEditingController();
  final _level = TextEditingController();
  final _topics = TextEditingController();
  final _instructions = TextEditingController();
  final _mix = {for (final type in typeTexts.keys) type: TextEditingController(text: '0')};
  final _split = {
    'easy': TextEditingController(text: '40'),
    'medium': TextEditingController(text: '40'),
    'hard': TextEditingController(text: '20'),
  };
  String _type = 'single_mcq';
  String _difficulty = 'medium';
  bool _mixed = false;
  bool _splits = false;
  int? _course;

  /// Outcomes that were unticked; all others count.
  final Set<int> _without = {};
  Syllabus? _document;
  Set<int> _sections = {};

  LibraryOffer? _offer;
  AiJob? _job;
  String? _error;

  /// The request whose answer is not known yet, with its key.
  Map<String, Object?>? _pending;
  bool _asking = false;

  /// Answers of an earlier round are ignored.
  int _round = 0;
  Timer? _timer;
  late final AppLifecycleListener _lifecycle;

  Staff? get _staff => widget.staff;
  SessionApi get _api => ref.read(sessionApiProvider);
  String get _path => _staff == null ? '/global' : '/institutions/${_staff!.collegeId}';
  String get _name => 'ai.${_staff?.collegeId ?? 'global'}';

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(
      onResume: () {
        if (_pending != null) unawaited(_ask());
      },
    );
    _pending = ref.read(userStoreProvider).form(widget.userId, _name);
    if (_pending != null) unawaited(Future.microtask(_ask));
  }

  @override
  void dispose() {
    _timer?.cancel();
    _lifecycle.dispose();
    for (final c in [
      _count, _subject, _level, _topics, _instructions, ..._mix.values, ..._split.values, //
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  void _keep(Map<String, Object?>? pending) {
    _pending = pending;
    ref.read(userStoreProvider).saveForm(widget.userId, _name, pending);
  }

  // --------------------------------------------------------------- requests

  String get _title => _staff == null ? 'aiGenerate.generateGlobalCandidates' : 'adminAi.aiGeneration';
  int _number(TextEditingController c) => int.tryParse(c.text) ?? 0;
  int get _mixTotal => _mix.values.fold(0, (n, c) => n + _number(c));
  int get _splitTotal => _split.values.fold(0, (n, c) => n + _number(c));
  List<String> get _topicList => [
    for (final topic in _topics.text.split(','))
      if (topic.trim().isNotEmpty) topic.trim(),
  ];
  List<Outcome> get _outcomes => _course == null
      ? const []
      : ref.read(outcomesProvider((staff: _staff!, courseId: _course!))).value ?? const [];
  int get _chars => _document == null
      ? 0
      : _document!.sections.where((s) => _sections.contains(s.id)).fold(0, (n, s) => n + s.chars);
  int get _maxChars => _course == null
      ? 0
      : ref.read(syllabusProvider((staff: _staff!, courseId: _course!))).value?.maxChars ?? 0;

  /// The library knows subjects, not mixes or syllabus pages.
  bool get _libraryFirst => _staff != null && _subject.text.trim().isNotEmpty && !_mixed && _document == null;

  String? _check() {
    if (_mixed) {
      if (_mixTotal == 0) return tr('aiGenerate.chooseAQuestionTypeAnd');
      if (_mixTotal > maxAiQuestions) {
        return tr('app.numberBetween', {
          'field': tr('aiGenerate.howManyOfEachType'),
          'min': '1',
          'max': '$maxAiQuestions',
        });
      }
    } else {
      final wrong = wholeNumberProblem(tr('aiGenerate.count'), _count.text, max: maxAiQuestions);
      if (wrong != null) return wrong;
    }
    if (_splits && _splitTotal != 100) return tr('aiGenerate.theDifficultySplitMustAdd');
    final outcomes = _outcomes;
    if (outcomes.isNotEmpty && outcomes.every((o) => _without.contains(o.id))) {
      return tr('aiGenerate.tickAtLeastOneCourse');
    }
    if (_document != null) {
      if (_sections.isEmpty) return tr('aiGenerate.tickThePagesOrSections');
      if (_chars > _maxChars) return tr('aiGenerate.choosePagesOrSectionsThat', {'v': _grouped(_maxChars)});
    }
    return null;
  }

  Map<String, Object?> _body(int count) {
    String? orNull(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    final outcomes = _outcomes;
    final ticked = [
      for (final o in outcomes)
        if (!_without.contains(o.id)) o.id,
    ];
    final document = _document;
    return {
      if (_mixed)
        'mix': [
          for (final MapEntry(:key, :value) in _mix.entries)
            if (_number(value) > 0) {'question_type': key, 'count': _number(value)},
        ]
      else ...{
        'question_type': _type,
        'count': count,
      },
      if (_splits) 'difficulty_split': {for (final e in _split.entries) e.key: _number(e.value)},
      'difficulty': _difficulty,
      'subject': orNull(_subject),
      'grade': orNull(_level),
      'topics': _topicList,
      'course_id': ?_course,
      if (ticked.length < outcomes.length) 'co_ids': ticked,
      'instructions': orNull(_instructions),
      if (document != null) ...{
        'document_id': document.id,
        if (_sections.length < document.sections.length)
          'section_ids': [
            for (final s in document.sections)
              if (_sections.contains(s.id)) s.id,
          ],
      },
    };
  }

  Future<void> _start() async {
    setState(() {
      _error = null;
      _job = null;
    });
    final count = _number(_count);
    if (_libraryFirst) {
      final offer = parseOffer(
        await _api.post(
          '$_path/library/matches',
          body: {
            'subject': _subject.text.trim(),
            'question_type': _type,
            if (!_splits) 'difficulty': _difficulty,
            'grade': _level.text.trim().isEmpty ? null : _level.text.trim(),
            'topics': _topicList,
            'count': count,
          },
        ),
      );
      if (!mounted) return;
      if (offer.available > 0) {
        setState(() => _offer = offer);
        return;
      }
    }
    await _make(count);
  }

  Future<void> _make(int count) async {
    final random = Random.secure();
    final key = List.generate(24, (_) => random.nextInt(16).toRadixString(16)).join();
    _keep({
      'body': {..._body(count), 'idempotency_key': key},
    });
    setState(() => _offer = null);
    await _ask(first: true);
  }

  /// Sends the request, or asks how far it is. Safe to repeat.
  Future<void> _ask({bool first = false}) async {
    final pending = _pending;
    if (pending == null || !mounted) return;
    final round = ++_round;
    _timer?.cancel();
    setState(() {
      _asking = true;
      _error = null;
    });
    try {
      // Asked again with the same key, the server answers with the same job.
      final known = _staff == null ? null : pending['job'] as int?;
      final answer = known == null
          ? await _api.send(
              'POST',
              '$_path/ai/generate',
              body: pending['body'],
              timeout: const Duration(minutes: 5),
            )
          : await _api.get('$_path/ai/jobs/$known');
      if (!mounted || round != _round) return;
      final job = readJson(answer, AiJob.fromJson);
      if (job.isRunning) {
        _keep({...pending, 'job': job.id});
        _timer = Timer(const Duration(seconds: 5), () => unawaited(_ask()));
        return;
      }
      _keep(null);
      _refresh();
      setState(() {
        _asking = false;
        _job = job;
      });
    } on SessionEnded {
      /* the sign-in page is open; asked again afterwards */
    } on ApiException catch (e) {
      if (!mounted || round != _round) return;
      // A refusal: nothing was made. The first time also "too many requests"
      // and "not available"; later they say nothing about the first request.
      if (!e.isTemporary || (first && (e.status == 429 || e.status == 503))) _keep(null);
      setState(() {
        _asking = false;
        _error = e.message;
      });
    }
  }

  void _refresh() {
    ref.invalidate(questionsProvider);
    if (_staff case final staff?) {
      ref
        ..invalidate(aiBudgetProvider(staff))
        ..invalidate(libraryStatsProvider(staff))
        ..invalidate(dashboardProvider(staff));
    }
  }

  Future<void> _useLibrary({required bool makeRest}) async {
    final picked = _offer!.questions;
    final rest = _number(_count) - picked.length;
    setState(() {
      _asking = true;
      _error = null;
    });
    try {
      await _api.post(
        '$_path/library/adopt',
        body: {
          'version_ids': [for (final q in picked) q.id],
          'course_id': ?_course,
        },
      );
    } on ApiException catch (e) {
      if (mounted) {
        setState(() {
          _asking = false;
          _error = e.message;
        });
      }
      return;
    }
    if (!mounted) return;
    showMessage(context, tr('aiGenerate.addedQuestionFromTheShared', {'length': '${picked.length}'}));
    _refresh();
    setState(() {
      _asking = false;
      _offer = null;
    });
    if (makeRest && rest > 0) await _make(rest);
  }

  // ----------------------------------------------------------------- screen

  String _grouped(int n) => NumberFormat.decimalPattern('en_IN').format(n);

  @override
  Widget build(BuildContext context) {
    // Watched here, because the checks and the request read them.
    final course = _course;
    final outcomes = course == null
        ? const <Outcome>[]
        : ref.watch(outcomesProvider((staff: _staff!, courseId: course))).value ?? const <Outcome>[];
    final syllabus = course == null
        ? null
        : ref.watch(syllabusProvider((staff: _staff!, courseId: course))).value;

    if (_pending != null) return _page([_waiting(context)]);
    if (_offer case final offer?) return _page([_offerCard(context, offer)]);
    if (_job case final job?) return _page(_result(context, job));
    return FormPage(
      title: context.tr(_title),
      confirm: context.tr(_libraryFirst ? 'aiGenerate.checkLibraryGenerate' : 'aiGenerate.generate'),
      check: _check,
      send: _start,
      children: [
        if (_error case final error?) Notice(error),
        ..._budget(context),
        ..._form(context, outcomes, syllabus),
        ..._provider(context),
        if (_staff == null ? null : ref.watch(libraryStatsProvider(_staff!)).value case final stats?) ...[
          PageHeading(context.tr('adminAi.libraryReuse')),
          FactsCard({
            context.tr('adminAi.reusedFromLibraryNoAi'): '${stats.reused}',
            context.tr('adminAi.generatedWithAi'): '${stats.made}',
            context.tr('adminAi.sharedToLibrary'): '${stats.shared}',
          }),
        ],
      ],
    );
  }

  Widget _page(List<Widget> children) => Scaffold(
    appBar: AppBar(title: Text(context.tr(_title))),
    body: SafeArea(
      child: PageList(
        onRefresh: () async {
          if (_pending != null) await _ask();
        },
        children: [if (_error case final error?) Notice(error), ...children],
      ),
    ),
  );

  Widget _waiting(BuildContext context) => _asking
      ? InfoCard(
          title: context.tr('app.aiWorking'),
          lines: [
            const LinearProgressIndicator(),
            Text(context.tr('app.aiWorkingBody'), style: mutedText(context)),
          ],
        )
      : InfoCard(
          title: context.tr('app.aiLost'),
          lines: const [],
          action: ButtonRow([
            OutlinedButton(
              onPressed: () => setState(() {
                _keep(null);
                _error = null;
              }),
              child: Text(context.tr('app.startAgain')),
            ),
            FilledButton(onPressed: _ask, child: Text(context.tr('app.checkAgain'))),
          ]),
        );

  Widget _offerCard(BuildContext context, LibraryOffer offer) {
    final count = _number(_count);
    final k = offer.questions.length;
    final rest = max(0, count - k);
    void Function()? idle(void Function() action) => _asking ? null : action;
    return InfoCard(
      title: context.tr('aiGenerate.approvedQuestionForThisSubject', {'n': '${offer.available}'}),
      lines: [
        Text(
          rest == 0
              ? context.tr('aiGenerate.allCanComeFromThe', {'count': '$count'})
              : context.tr('aiGenerate.useFromTheLibraryAnd', {'k': '$k', 'rest': '$rest'}),
        ),
        if (offer.alreadyUsed > 0)
          Text(
            context.tr('aiGenerate.matchingQuestionAlreadyInYour', {
              'already_adopted': '${offer.alreadyUsed}',
            }).trim(),
            style: mutedText(context),
          ),
        for (final q in offer.questions.take(5)) ...[const Divider(), MathText(q.text)],
        if (k > 5) Text(context.tr('aiGenerate.andMore', {'v': '${k - 5}'}), style: mutedText(context)),
      ],
      action: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 8,
        children: [
          SubmitButton(
            label: rest == 0
                ? context.tr('aiGenerate.useFromLibrary', {'k': '$k'})
                : context.tr('aiGenerate.useGenerate', {'k': '$k', 'rest': '$rest'}),
            busy: _asking,
            onPressed: () => _useLibrary(makeRest: true),
          ),
          if (rest > 0)
            OutlinedButton(
              onPressed: idle(() => _useLibrary(makeRest: false)),
              child: Text(context.tr('aiGenerate.useOnly', {'k': '$k'})),
            ),
          OutlinedButton(
            onPressed: idle(() => _make(count)),
            child: Text(context.tr('aiGenerate.generateAllWithAi', {'count': '$count'})),
          ),
          TextButton(
            onPressed: idle(() => setState(() => _offer = null)),
            child: Text(context.tr('app.cancel')),
          ),
        ],
      ),
    );
  }

  List<Widget> _result(BuildContext context, AiJob job) {
    String list(Map<String, int> by, [String? Function(String)? word]) => [
      for (final MapEntry(:key, :value) in by.entries)
        if (value > 0) '$value ${word?.call(key) ?? key}',
    ].join(', ');
    final types = job.by('type');
    final levels = job.by('difficulty');
    final outcomes = job.by('co');
    final bloom = job.by('bloom');
    final sources = job.by('source');
    final failed = job.status == 'failed';
    return [
      if (job.error case final error?)
        Notice(error, isError: failed)
      else if (failed)
        Notice(context.tr('aiGenerate.generationFailed')),
      InfoCard(
        title: failed
            ? context.tr('aiGenerate.aiGenerationFailed')
            : job.stored == 0
            ? context.tr('aiGenerate.noUsableQuestionsWereProduced')
            : context.tr('aiGenerate.generatedCandidate', {'stored_count': '${job.stored}'}),
        lines: [
          if (types.length > 1 || levels.length > 1)
            Text(
              context.tr('aiGenerate.byTypeByDifficulty', {
                'v': list(types, (t) => typeText(context, t)),
                'v2': list(levels, (d) => difficultyText(context, d)),
              }),
            ),
          if (outcomes.isNotEmpty) Text('${context.tr('aiGenerate.courseOutcomes')}: ${list(outcomes)}'),
          if (bloom.isNotEmpty)
            Text(context.tr('aiGenerate.byBloomsLevel', {'v': list(bloom, (b) => bloomText(context, b))})),
          if (sources.isNotEmpty) Text(context.tr('aiGenerate.bySyllabusSection', {'v': list(sources)})),
          Text(
            joinParts(context, ['${context.tr('aiGenerate.provider')} ${job.provider}', ?job.model]),
            style: mutedText(context),
          ),
        ],
        action: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          spacing: 8,
          children: [
            if (job.stored > 0)
              FilledButton(
                onPressed: () => _staff == null
                    ? Navigator.pop(context)
                    : context.go('/staff/questions?status=in_review&mine=true'),
                child: Text(context.tr('aiGenerate.reviewNewCandidates')),
              ),
            OutlinedButton(
              onPressed: () => setState(() => _job = null),
              child: Text(context.tr('app.makeMore')),
            ),
          ],
        ),
      ),
      FactsCard({
        context.tr('aiGenerate.requested'): '${job.requested}',
        context.tr('aiGenerate.stored'): '${job.stored}',
        context.tr('aiGenerate.duplicates'): '${job.duplicates}',
        context.tr('aiGenerate.rejected'): '${job.rejected}',
      }),
    ];
  }

  List<Widget> _budget(BuildContext context) =>
      switch (_staff == null ? null : ref.watch(aiBudgetProvider(_staff!)).value) {
        final b? when b.warning && !b.ownKey => [
          Notice(
            [
              context.tr(b.usedUp ? 'adminAi.thisMonthsAiBudgetIs' : 'adminAi.n80OfThisMonthsAi'),
              context.tr('adminAi.ofSpentIncludingRequestsIn', {
                'rupees': b.spent,
                'rupees2': b.budget,
                'percent_used': showNumber(b.percent),
              }),
              context
                  .tr(b.usedUp ? 'adminAi.newAiGenerationIsPaused' : 'adminAi.reuseQuestionsFromTheLibrary')
                  .trim(),
            ].join(' '),
            isError: b.usedUp,
          ),
        ],
        _ => const [],
      };

  List<Widget> _provider(BuildContext context) => [
    if (ref.watch(aiStatusProvider(_staff?.collegeId)).value case final s?)
      if (s.provider == 'mock')
        Notice(
          [
            'aiGenerate.demoModeTheBuiltIn', 'aiGenerate.mock', 'aiGenerate.generatorIsActiveSoQuestions', //
          ].map(context.tr).join(' '),
          isError: false,
        )
      else if (!s.configured)
        Notice(
          '${context.tr('aiGenerate.theAiProviderIs')} ${s.provider} ${context.tr('aiGenerate.butNoApiKeyIs')}',
        )
      else
        IconLine(
          Icons.auto_awesome_outlined,
          joinParts(context, [
            '${context.tr('aiGenerate.using')} ${s.provider}',
            ?s.model,
            if (s.ownKey) context.tr('aiGenerate.collegeKey'),
          ]),
        ),
    Text(
      '${context.tr('aiGenerate.candidatesAreValidatedDeDuplicated')} ${context.tr('aiGenerate.inReview')}'
      '${context.tr('aiGenerate.noStudentDataIsSent')}',
      style: mutedText(context),
    ),
  ];

  List<Widget> _form(BuildContext context, List<Outcome> outcomes, SyllabusList? syllabus) {
    void redraw(String _) => setState(() {});
    final courses = _staff == null
        ? const <(int, String)>[]
        : ref.watch(coursesProvider(_staff!)).value ?? const [];
    final readable = [...?syllabus?.documents.where((d) => d.isReadable)];
    return [
      Card(
        child: Column(
          children: [
            SwitchListTile(
              title: Text(context.tr('aiGenerate.mixSeveralQuestionTypes')),
              value: _mixed,
              onChanged: (on) => setState(() => _mixed = on),
            ),
            SwitchListTile(
              title: Text(context.tr('aiGenerate.splitByDifficulty')),
              value: _splits,
              onChanged: (on) => setState(() => _splits = on),
            ),
          ],
        ),
      ),
      if (_mixed)
        InfoCard(
          title: context.tr('aiGenerate.howManyOfEachType'),
          lines: [
            for (final MapEntry(:key, :value) in _mix.entries) ...[
              const SizedBox(height: 4),
              NumberField(label: typeText(context, key)!, controller: value, onChanged: redraw),
            ],
            Text(
              context.tr('aiGenerate.totalOfUpToQuestions', {
                'mixTotal': '$_mixTotal',
                'MAX_COUNT': '$maxAiQuestions',
              }),
              style: mutedText(context),
            ),
          ],
        )
      else
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            Expanded(
              flex: 2,
              child: ChoiceField<String>(
                label: context.tr('aiGenerate.questionType'),
                value: _type,
                options: choices(context, typeTexts),
                onChanged: (type) => setState(() => _type = type!),
              ),
            ),
            Expanded(
              child: NumberField(
                label: context.tr('aiGenerate.count'),
                controller: _count,
                helper: '1–$maxAiQuestions',
              ),
            ),
          ],
        ),
      if (_splits)
        InfoCard(
          title: context.tr('aiGenerate.difficultySplit'),
          lines: [
            for (final MapEntry(:key, :value) in _split.entries) ...[
              const SizedBox(height: 4),
              NumberField(
                label: context.tr('app.percentOf', {'level': difficultyText(context, key)!}),
                controller: value,
                onChanged: redraw,
              ),
            ],
            Text(
              context.tr('aiGenerate.totalMustBe100', {'splitTotal': '$_splitTotal'}),
              style: mutedText(context),
            ),
          ],
        )
      else
        ChoiceField<String>(
          label: context.tr('aiGenerate.difficulty'),
          value: _difficulty,
          options: choices(context, difficultyTexts),
          onChanged: (level) => setState(() => _difficulty = level!),
        ),
      if (courses.isNotEmpty) ...[
        ChoiceField<int>(
          label: context.tr('aiGenerate.courseOptional'),
          value: _course,
          none: context.tr('aiGenerate.noCourse'),
          options: courses,
          onChanged: (id) => setState(() {
            _course = id;
            _without.clear();
            _document = null;
            _sections = {};
          }),
        ),
        Text(context.tr('aiGenerate.questionsAreTaggedWithThis'), style: mutedText(context)),
      ],
      if (outcomes.isNotEmpty)
        InfoCard(
          title: context.tr('aiGenerate.courseOutcomes'),
          lines: [
            Text(context.tr('aiGenerate.eachQuestionGetsOneOf'), style: mutedText(context)),
            for (final o in outcomes)
              CheckboxListTile(
                contentPadding: EdgeInsets.zero,
                controlAffinity: ListTileControlAffinity.leading,
                title: Text('${o.code}: ${o.description}'),
                value: !_without.contains(o.id),
                onChanged: (on) => setState(() => on! ? _without.remove(o.id) : _without.add(o.id)),
              ),
          ],
        ),
      if (readable.isNotEmpty) ...[
        ChoiceField<int>(
          label: context.tr('aiGenerate.syllabusOptional'),
          value: _document?.id,
          none: context.tr('aiGenerate.doNotUseASyllabus'),
          options: [for (final d in readable) (d.id, d.title)],
          onChanged: (id) => setState(() {
            _document = readable.where((d) => d.id == id).firstOrNull;
            // Short ones are used whole; from long ones pages are chosen.
            final d = _document;
            _sections = d != null && d.chars <= syllabus!.maxChars ? {for (final s in d.sections) s.id} : {};
          }),
        ),
        Text(context.tr('aiGenerate.questionsAreWrittenOnlyFrom'), style: mutedText(context)),
      ],
      if (_document case final document?) ...[
        PickField(
          label: context.tr('aiGenerate.pagesAndSections'),
          value: context.tr('app.sectionsChosen', {'n': '${_sections.length}'}),
          icon: Icons.checklist,
          onTap: () async {
            await Navigator.push(
              context,
              MaterialPageRoute<void>(
                builder: (_) => _SectionsPage(
                  document: document,
                  chosen: _sections,
                  maxChars: syllabus!.maxChars,
                  grouped: _grouped,
                ),
              ),
            );
            if (mounted) setState(() {});
          },
        ),
        Text(
          context.tr('aiGenerate.selectedOfCharacters', {
            'chosenChars': _grouped(_chars),
            'maxChars': _grouped(syllabus!.maxChars),
          }),
          style: _chars > syllabus.maxChars
              ? TextStyle(color: Theme.of(context).colorScheme.error)
              : mutedText(context),
        ),
      ],
      TextField(
        controller: _subject,
        onChanged: redraw,
        maxLength: 128,
        decoration: InputDecoration(
          labelText: context.tr('aiGenerate.subjectOptional'),
          hintText: context.tr('aiGenerate.eGPhysics'),
          helperText: _staff != null && _subject.text.trim().isEmpty
              ? context.tr('aiGenerate.tipEnterASubjectTo')
              : null,
          helperMaxLines: 4,
          counterText: '',
        ),
      ),
      TextField(
        controller: _level,
        maxLength: 64,
        decoration: InputDecoration(
          labelText: context.tr('aiGenerate.levelOptional'),
          hintText: context.tr('aiGenerate.eG2ndYearUg'),
          counterText: '',
        ),
      ),
      TextField(
        controller: _topics,
        decoration: InputDecoration(
          labelText: context.tr('aiGenerate.topicsOptional'),
          helperText: context.tr('aiGenerate.commaSeparated'),
        ),
      ),
      TextField(
        controller: _instructions,
        onChanged: redraw,
        maxLength: _maxInstructions,
        minLines: 3,
        maxLines: 6,
        textCapitalization: TextCapitalization.sentences,
        decoration: InputDecoration(
          labelText: context.tr('aiGenerate.instructionsOptional'),
          alignLabelWithHint: true,
          hintText: context.tr('aiGenerate.eGApplicationBasedWith'),
          helperText: context.tr('aiGenerate.charactersStyleAndFocusOnly', {
            'length': '${_instructions.text.length}',
            'MAX_INSTRUCTIONS': '$_maxInstructions',
          }),
          helperMaxLines: 3,
          counterText: '',
        ),
      ),
    ];
  }
}

/// Ticks pages of a syllabus; there can be many hundreds. Changes [chosen].
class _SectionsPage extends StatefulWidget {
  const _SectionsPage({
    required this.document,
    required this.chosen,
    required this.maxChars,
    required this.grouped,
  });
  final Syllabus document;
  final Set<int> chosen;
  final int maxChars;
  final String Function(int) grouped;

  @override
  State<_SectionsPage> createState() => _SectionsPageState();
}

class _SectionsPageState extends State<_SectionsPage> {
  @override
  Widget build(BuildContext context) {
    final sections = widget.document.sections;
    final chars = sections.where((s) => widget.chosen.contains(s.id)).fold(0, (n, s) => n + s.chars);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('aiGenerate.pagesAndSections'))),
      bottomNavigationBar: ActionBar(
        [
          FilledButton(
            onPressed: () => Navigator.pop(context),
            child: Text(
              context.tr('aiGenerate.selectedOfCharacters', {
                'chosenChars': widget.grouped(chars),
                'maxChars': widget.grouped(widget.maxChars),
              }),
              textAlign: TextAlign.center,
            ),
          ),
        ],
        message: chars > widget.maxChars
            ? context.tr('aiGenerate.choosePagesOrSectionsThat', {'v': widget.grouped(widget.maxChars)})
            : null,
      ),
      body: ListView.builder(
        itemCount: sections.length,
        itemBuilder: (context, i) {
          final s = sections[i];
          return CheckboxListTile(
            controlAffinity: ListTileControlAffinity.leading,
            title: Text(
              '${s.label} ${context.tr('aiGenerate.characters', {'char_count': widget.grouped(s.chars)})}',
            ),
            subtitle: s.preview.isEmpty
                ? null
                : Text(s.preview, maxLines: 2, overflow: TextOverflow.ellipsis),
            value: widget.chosen.contains(s.id),
            onChanged: (on) => setState(() => on! ? widget.chosen.add(s.id) : widget.chosen.remove(s.id)),
          );
        },
      ),
    );
  }
}
