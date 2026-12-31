import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/form_page.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/attempt.dart' show isExamNumber;
import '../exam/math_text.dart';
import '../exam/question_image.dart';
import 'labels.dart';
import 'question_bank.dart' show OutcomeField;
import 'questions.dart';
import 'staff.dart';

class _Option {
  _Option([String text = '', this.correct = false, QuestionImageRef? image])
    : text = TextEditingController(text: text),
      image = _ImageDraft.of(image);
  final TextEditingController text;
  bool correct;
  _ImageDraft? image;
}

/// US-12: an uploaded image and its alt text, as the server checks them.
class _ImageDraft {
  _ImageDraft(this.id, this.url, String alt) : alt = TextEditingController(text: alt);
  final int id;
  final String url;
  final TextEditingController alt;

  static const maxBytes = 2 * 1024 * 1024;
  static const altMax = 300;

  static _ImageDraft? of(QuestionImageRef? image) =>
      image == null ? null : _ImageDraft(image.id, image.url, image.alt);

  bool get altOk {
    final text = alt.text.trim();
    return text.isNotEmpty && text.length <= altMax;
  }

  Map<String, Object?> toJson() => {'id': id, 'alt': alt.text.trim()};
}

/// A new question, or a new version of [question] (US-87). Closes with true
/// when it was saved.
class QuestionForm extends ConsumerStatefulWidget {
  const QuestionForm({super.key, required this.staff, this.question});
  final Staff staff;
  final Question? question;

  @override
  ConsumerState<QuestionForm> createState() => _QuestionFormState();
}

class _QuestionFormState extends ConsumerState<QuestionForm> {
  late final Question? _q = widget.question;
  late String _type = _q?.type ?? 'single_mcq';
  late String _difficulty = _q?.difficulty ?? 'medium';
  late int? _course = _q?.courseId;
  late int? _outcome = _q?.outcomeId;
  late String? _bloom = _q?.bloom;
  late final _text = TextEditingController(text: _q?.text);
  late final _explanation = TextEditingController(text: _q?.explanation);
  late final _marks = TextEditingController(text: showNumber(_q?.marks ?? 1));
  late final _topics = TextEditingController(text: _q?.topics.join(', '));
  late final _answer = TextEditingController(text: _q?.answer);
  late final _tolerance = TextEditingController(text: _q?.tolerance);
  late final _model = TextEditingController(text: _q?.modelAnswer);
  late bool? _true = _q?.type != 'true_false'
      ? null
      : _q!.options.where((o) => o.correct).firstOrNull?.text.toLowerCase() == 'true';
  late final List<_Option> _options = switch (_q) {
    Question(type: 'single_mcq' || 'multi_mcq', :final options) when options.isNotEmpty => [
      for (final o in options) _Option(o.text, o.correct, o.image),
    ],
    _ => [_Option(), _Option()],
  };
  late _ImageDraft? _image = _ImageDraft.of(_q?.image);
  bool _changed = false;

  /// US-132: only for a new question; later the question bank changes it.
  bool _forPractice = false;

  bool get _isChoice => _type == 'single_mcq' || _type == 'multi_mcq';
  bool get _keepable => _q == null && !_isWritten && _difficulty != 'hard';
  bool get _isWritten => writtenTypeTexts.containsKey(_type);

  @override
  void dispose() {
    for (final c in [
      _text, _explanation, _marks, _topics, _answer, _tolerance, _model, ..._options.map((o) => o.text), //
      ?_image?.alt, for (final o in _options) ?o.image?.alt,
    ]) {
      c.dispose();
    }
    super.dispose();
  }

  void _change([VoidCallback? change]) => setState(() {
    change?.call();
    _changed = true;
  });

  void _mark(_Option option) => _change(() {
    if (_type == 'multi_mcq') {
      option.correct = !option.correct;
    } else {
      for (final o in _options) {
        o.correct = identical(o, option);
      }
    }
  });

  /// The rules of `QuestionCreate` on the server.
  String? _check() {
    if (_text.text.trim().isEmpty) return tr('app.questionNeeded');
    final images = [
      _image,
      if (_isChoice)
        for (final o in _options) o.image,
    ];
    if (images.any((image) => image != null && !image.altOk)) return tr('questionImage.altRequired');
    final marks = wholeNumberProblem(tr('questionForm.marks'), _marks.text);
    if (marks != null) return marks;
    if (_isWritten) return null; // US-11: no options; the model answer is optional
    if (_type == 'true_false') return _true == null ? tr('app.answerNeeded') : null;
    if (_type == 'numerical') {
      if (!isExamNumber(_answer.text)) {
        return tr('app.numberNeeded', {'field': tr('questionForm.correctValue')});
      }
      final tolerance = _tolerance.text.trim();
      return tolerance.isEmpty || (isExamNumber(tolerance) && !tolerance.startsWith('-'))
          ? null
          : tr('app.numberNeeded', {'field': tr('questionForm.tolerance2')});
    }
    final texts = [for (final o in _options) o.text.text.trim().toLowerCase()];
    if (texts.contains('')) return tr('app.optionsNeeded');
    if (texts.toSet().length < texts.length) return tr('app.optionsUnique');
    final correct = _options.where((o) => o.correct).length;
    if (_type == 'single_mcq' && correct != 1) return tr('questionForm.markExactlyOneCorrectAnswer');
    if (correct == 0) return tr('questionForm.markOneOrMoreCorrect');
    return null;
  }

  Future<void> _send() async {
    String? orNull(TextEditingController c) => c.text.trim().isEmpty ? null : c.text.trim();
    final path = '/institutions/${widget.staff.collegeId}/questions';
    await ref
        .read(sessionApiProvider)
        .post(
          _q == null ? path : '$path/${_q.id}/versions',
          body: {
            'type': _type,
            'text': _text.text.trim(),
            'explanation': orNull(_explanation),
            'difficulty': _difficulty,
            if (_keepable && _forPractice) 'for_practice': true,
            'marks': int.parse(_marks.text),
            // The classification of the version that is changed.
            'subject': ?_q?.subject,
            'grade': ?_q?.grade,
            'course_id': _course,
            'co_id': _outcome,
            'bloom_level': _bloom,
            // US-12: null removes the image of the version that is changed.
            'image': _image?.toJson(),
            'topics': [
              for (final topic in _topics.text.split(','))
                if (topic.trim().isNotEmpty) topic.trim(),
            ],
            'options': [
              if (_type == 'true_false') ...[
                // Stored content: always English, as on the website.
                {'text': 'True', 'is_correct': _true},
                {'text': 'False', 'is_correct': !_true!},
              ] else if (_isChoice)
                for (final o in _options)
                  {'text': o.text.text.trim(), 'is_correct': o.correct, 'image': o.image?.toJson()},
            ],
            if (_type == 'numerical') ...{
              'numerical_answer': _answer.text.trim(),
              'numerical_tolerance': orNull(_tolerance),
            },
            if (_isWritten) 'model_answer': orNull(_model),
          },
        );
    if (mounted) Navigator.pop(context, true);
  }

  @override
  Widget build(BuildContext context) {
    final courses = ref.watch(coursesProvider(widget.staff)).value ?? const [];
    final notTagged = context.tr('questionForm.notTagged');
    return FormPage(
      title: context.tr(_q == null ? 'questionForm.newQuestion' : 'questionForm.editQuestionSavesANew'),
      confirm: context.tr(_q == null ? 'questionForm.createQuestion' : 'questionForm.saveVersion'),
      unsaved: _changed,
      check: _check,
      send: _send,
      children: [
        ChoiceField<String>(
          label: context.tr('questionForm.type'),
          value: _type,
          options: choices(context, allTypeTexts),
          onChanged: (type) => _change(() => _type = type!),
        ),
        _MathEntry(
          controller: _text,
          label: context.tr('questionForm.questionText'),
          maxLength: 4000,
          minLines: 3,
          onChanged: _change,
        ),
        _ImageField(
          label: context.tr('questionImage.questionImage'),
          image: _image,
          pick: () => _pickImage((image) => _image = image),
          remove: () => _change(() => _image = null),
          onChanged: _change,
        ),
        if (_isChoice) ..._optionFields(context),
        if (_type == 'true_false')
          ChoiceField<bool>(
            label: context.tr('questionForm.correctAnswer'),
            value: _true,
            options: [(true, context.tr('questionForm.true')), (false, context.tr('questionForm.false'))],
            onChanged: (value) => _change(() => _true = value),
          ),
        if (_type == 'numerical') ...[
          _number(context, _answer, 'questionForm.correctValue'),
          _number(context, _tolerance, 'questionForm.tolerance', 'questionForm.optionalAbsoluteTolerance'),
        ],
        if (_isWritten)
          _MathEntry(
            controller: _model,
            label: context.tr('descriptive.modelAnswerOptional'),
            helper: context.tr(
              _type == 'essay' ? 'descriptive.modelAnswerHintEssay' : 'descriptive.modelAnswerHintShort',
            ),
            maxLength: 10000,
            minLines: 3,
            onChanged: _change,
          ),
        _MathEntry(
          controller: _explanation,
          label: context.tr('questionForm.explanationOptional'),
          helper: context.tr('questionForm.shownToStaffOnlyNever'),
          maxLength: 4000,
          minLines: 2,
          onChanged: _change,
        ),
        Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          spacing: 12,
          children: [
            Expanded(
              flex: 2,
              child: ChoiceField<String>(
                label: context.tr('questionForm.difficulty'),
                value: _difficulty,
                options: [
                  for (final c in choices(context, difficultyTexts))
                    if (c.$1 != 'hard' || !((_keepable && _forPractice) || (_q?.practice ?? false))) c,
                ],
                onChanged: (value) => _change(() => _difficulty = value!),
              ),
            ),
            Expanded(
              child: NumberField(
                label: context.tr('questionForm.marks'),
                controller: _marks,
                onChanged: (_) => _change(),
              ),
            ),
          ],
        ),
        ChoiceField<int>(
          label: context.tr('questionForm.course'),
          value: _course,
          none: context.tr('questionForm.noCourse'),
          options: [
            if (_q?.courseId case final id? when courses.every((c) => c.$1 != id))
              (id, context.tr('questionForm.currentCourse')),
            ...courses,
          ],
          onChanged: (id) => _change(() {
            _course = id;
            _outcome = null;
          }),
        ),
        if (_course case final course?)
          OutcomeField(
            staff: widget.staff,
            courseId: course,
            value: _outcome,
            none: notTagged,
            onChanged: (id) => _change(() => _outcome = id),
          ),
        ChoiceField<String>(
          label: context.tr('questionForm.bloomsLevel'),
          value: _bloom,
          none: notTagged,
          options: choices(context, bloomTexts),
          onChanged: (level) => _change(() => _bloom = level),
        ),
        TextField(
          controller: _topics,
          onChanged: (_) => _change(),
          decoration: InputDecoration(
            labelText: context.tr('questionForm.topicOptional'),
            hintText: context.tr('questionForm.eGCpuScheduling'),
            helperText: context.tr('questionForm.separateSeveralTopicsWithCommas'),
          ),
        ),
        if (_keepable)
          SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(context.tr('practice.keep')),
            subtitle: Text(context.tr('practice.keepHint')),
            value: _forPractice,
            onChanged: (on) => _change(() => _forPractice = on),
          ),
      ],
    );
  }

  /// Picks a PNG, JPEG or WebP picture and uploads it; [use] keeps it.
  Future<void> _pickImage(void Function(_ImageDraft image) use) async {
    PickedFile? file;
    try {
      file = await ref.read(phoneFilesProvider).pick(FileKind.picture, maxBytes: _ImageDraft.maxBytes);
    } on PlatformException {
      if (mounted) showMessage(context, tr('app.fileFailed'), isError: true);
    }
    if (file == null || !mounted) return;
    final bytes = file.bytes;
    if (bytes == null) return showMessage(context, tr('questionImage.badFile'), isError: true);
    try {
      final out = await ref.read(sessionApiProvider).upload(
        '/institutions/${widget.staff.collegeId}/question-images',
        (name: file.name, bytes: bytes, fields: const {}),
      );
      final json = out! as Map<String, Object?>;
      if (!mounted) return;
      _change(() => use(_ImageDraft(json['id']! as int, json['url']! as String, '')));
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message, isError: true);
    }
  }

  Widget _number(BuildContext context, TextEditingController controller, String label, [String? helper]) =>
      TextField(
        controller: controller,
        onChanged: (_) => _change(),
        maxLength: 40,
        keyboardType: const TextInputType.numberWithOptions(decimal: true, signed: true),
        decoration: InputDecoration(
          labelText: context.tr(label),
          helperText: helper == null ? null : context.tr(helper),
          counterText: '',
        ),
      );

  List<Widget> _optionFields(BuildContext context) {
    final single = _type == 'single_mcq';
    return [
      PageHeading(context.tr('questionForm.options')),
      Text(
        context.tr(single ? 'questionForm.markExactlyOneCorrectAnswer' : 'questionForm.markOneOrMoreCorrect'),
        style: mutedText(context),
      ),
      for (final (i, option) in _options.indexed)
        Column(
          key: ObjectKey(option),
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Semantics(
                  checked: option.correct,
                  inMutuallyExclusiveGroup: single,
                  child: IconButton(
                    tooltip: context.tr('questionForm.markOptionCorrect', {'v': '${i + 1}'}),
                    color: option.correct ? Theme.of(context).colorScheme.primary : null,
                    icon: Icon(switch ((single, option.correct)) {
                      (true, true) => Icons.radio_button_checked,
                      (true, false) => Icons.radio_button_off,
                      (false, true) => Icons.check_box,
                      (false, false) => Icons.check_box_outline_blank,
                    }),
                    onPressed: () => _mark(option),
                  ),
                ),
                const SizedBox(width: 4),
                Expanded(
                  child: _MathEntry(
                    controller: option.text,
                    label: context.tr('questionForm.option', {'v': '${i + 1}'}),
                    maxLength: 2000,
                    onChanged: _change,
                  ),
                ),
                if (_options.length > 2)
                  IconButton(
                    tooltip: context.tr('questionForm.removeOption'),
                    icon: const Icon(Icons.close),
                    onPressed: () => _change(() => _options.removeAt(i)),
                  ),
              ],
            ),
            Padding(
              padding: const EdgeInsetsDirectional.only(start: 52),
              child: _ImageField(
                label: context.tr('questionImage.optionImage', {'v': '${i + 1}'}),
                image: option.image,
                pick: () => _pickImage((image) => option.image = image),
                remove: () => _change(() => option.image = null),
                onChanged: _change,
              ),
            ),
          ],
        ),
      OutlinedButton.icon(
        onPressed: () => _change(() => _options.add(_Option())),
        icon: const Icon(Icons.add),
        label: Text(context.tr('questionForm.addOption')),
      ),
    ];
  }
}

/// A text that may contain formulas, with a preview when it does.
class _MathEntry extends StatelessWidget {
  const _MathEntry({
    required this.controller,
    required this.label,
    required this.maxLength,
    required this.onChanged,
    this.helper,
    this.minLines = 1,
  });
  final TextEditingController controller;
  final String label;
  final String? helper;
  final int maxLength;
  final int minLines;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final text = controller.text;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      spacing: 8,
      children: [
        TextField(
          controller: controller,
          onChanged: (_) => onChanged(),
          minLines: minLines,
          maxLines: 8,
          maxLength: maxLength,
          textCapitalization: TextCapitalization.sentences,
          decoration: InputDecoration(
            labelText: label,
            alignLabelWithHint: true,
            helperText: helper,
            helperMaxLines: 3,
            counterText: '',
          ),
        ),
        if (splitMath(text).any((part) => part.math))
          Semantics(
            container: true,
            label: context.tr('app.preview'),
            child: DecoratedBox(
              decoration: BoxDecoration(
                color: Theme.of(context).colorScheme.surfaceContainerHighest,
                borderRadius: BorderRadius.circular(10),
              ),
              child: Padding(
                padding: const EdgeInsets.all(12),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  spacing: 4,
                  children: [
                    ExcludeSemantics(child: Text(context.tr('app.preview'), style: mutedText(context))),
                    MathText(text),
                  ],
                ),
              ),
            ),
          ),
      ],
    );
  }
}

/// The image of the question or of an option: a preview, its alt text and
/// buttons to add, replace or remove it.
class _ImageField extends StatelessWidget {
  const _ImageField({
    required this.label,
    required this.image,
    required this.pick,
    required this.remove,
    required this.onChanged,
  });
  final String label;
  final _ImageDraft? image;
  final VoidCallback pick;
  final VoidCallback remove;
  final VoidCallback onChanged;

  @override
  Widget build(BuildContext context) {
    final image = this.image;
    return Semantics(
      container: true,
      label: label,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        spacing: 8,
        children: [
          if (image != null) ...[
            QuestionImageView(
              QuestionImageRef(id: image.id, url: image.url, alt: image.alt.text),
              maxHeight: 200,
            ),
            TextField(
              controller: image.alt,
              onChanged: (_) => onChanged(),
              maxLength: _ImageDraft.altMax,
              decoration: InputDecoration(
                labelText: context.tr('questionImage.alt', {'label': label}),
                helperText: context.tr('questionImage.altPlaceholder'),
                helperMaxLines: 2,
                errorText: image.altOk ? null : context.tr('questionImage.altRequired'),
                counterText: '',
              ),
            ),
          ],
          Wrap(
            spacing: 8,
            children: [
              TextButton.icon(
                onPressed: pick,
                icon: const Icon(Icons.add_photo_alternate_outlined),
                label: Text(
                  image == null
                      ? '${context.tr('questionImage.add')}: $label'
                      : context.tr('questionImage.replace'),
                ),
              ),
              if (image != null)
                TextButton.icon(
                  onPressed: remove,
                  icon: const Icon(Icons.delete_outline),
                  label: Text(context.tr('questionImage.remove')),
                ),
            ],
          ),
        ],
      ),
    );
  }
}
