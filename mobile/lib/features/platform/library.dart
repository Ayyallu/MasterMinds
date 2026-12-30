import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../staff/actions.dart';
import '../staff/ai_generate.dart';
import '../staff/labels.dart';
import '../staff/question_card.dart';
import '../staff/questions.dart';
import '../staff/staff.dart';
import '../staff/staff_lists.dart';

typedef _Filter = ({String? status, String? type, String? difficulty, String subject});

/// Shared questions, without the name of the college they came from.
final _foundProvider = FutureProvider.autoDispose.family<List<Question>, _Filter>(
  (ref, f) async => readJsonList(
    await ref
        .read(sessionApiProvider)
        .post(
          '/global/library/search',
          body: {
            'status': ?f.status,
            'type': ?f.type,
            'difficulty': ?f.difficulty,
            if (f.subject.isNotEmpty) 'subject': f.subject,
          },
        ),
    Question.fromJson,
  ),
);

/// Those a college uses in its exams.
final _adoptedProvider = FutureProvider.autoDispose.family<List<Question>, int>(
  (ref, collegeId) async => readJsonList(
    await ref.read(sessionApiProvider).get('/institutions/$collegeId/library/adopted'),
    Question.fromJson,
  ),
);

/// The global library (US-101). Reviewers decide on its questions, and staff
/// choose approved ones for the exams of their college. The answers are shown
/// and nothing is kept on the phone.
class GlobalLibrary extends ConsumerStatefulWidget {
  const GlobalLibrary({super.key, required this.session, this.staff, this.drawer});
  final SignedIn session;

  /// Set for a person in a college.
  final Staff? staff;
  final Widget? drawer;

  @override
  ConsumerState<GlobalLibrary> createState() => _GlobalLibraryState();
}

class _GlobalLibraryState extends ConsumerState<GlobalLibrary> with PageActions {
  /// A chip of its own: the questions this college uses.
  static const _ours = 'ours';

  late String? _shown = _reviews ? 'in_review' : null;
  String? _type;
  String? _difficulty;
  String _subject = '';

  bool get _reviews => widget.session.me.isReviewer || widget.session.me.isSuperAdmin;

  @override
  void reload() => ref
    ..invalidate(_foundProvider)
    ..invalidate(_adoptedProvider);

  Future<void> _approve(Question q) => act(
    q.versionId,
    () => api.send('POST', '/global/questions/versions/${q.versionId}/review', query: {'approve': 'true'}),
    done: 'adminGlobal.approvedForTheGlobalLibrary',
  );

  Future<void> _reject(Question q) async => sent(
    await askReason(
      context,
      title: tr('reviewReason.sendBackQuestion'),
      confirm: tr('reviewReason.sendBack'),
      example: tr('reviewReason.questionPlaceholder'),
      send: (reason) => api.send(
        'POST',
        '/global/questions/versions/${q.versionId}/review',
        query: {'approve': 'false'},
        body: {'reason': reason},
      ),
    ),
    done: 'adminGlobal.rejected',
  );

  /// US-114: an exam draws only questions of its course, so the course is
  /// asked. Without any offering the question can still be chosen by hand.
  Future<void> _add(int college, Question q) async {
    final List<Offering> offerings;
    try {
      offerings = await ref.read(offeringsProvider(widget.staff!).future);
    } on ApiException catch (e) {
      if (mounted) showMessage(context, e.message);
      return;
    }
    if (!mounted) return;
    final courses = {for (final o in offerings) o.courseId: o.course};
    final course = courses.isEmpty
        ? null
        : await pickOne<int>(
            context,
            title: tr('setCourse.placeTitle'),
            items: courses.keys.toList(),
            label: (id) => courses[id]!,
          );
    if (!mounted || (course == null && courses.isNotEmpty)) return;
    await act(
      q.versionId,
      () => api.post(
        '/institutions/$college/library/adopt',
        body: {
          'version_ids': [q.versionId],
          'course_id': ?course,
        },
      ),
      done: 'app.addedToPool',
    );
  }

  Future<void> _remove(int college, Question q) => act(
    q.versionId,
    () => api.delete('/institutions/$college/library/adopted/${q.versionId}'),
    done: 'app.removedFromPool',
  );

  Future<void> _generate() async {
    await Navigator.push(
      context,
      MaterialPageRoute<void>(builder: (_) => AiGenerate(userId: widget.session.me.id, staff: null)),
    );
    if (!mounted) return;
    setState(() => _shown = 'in_review');
    reload();
  }

  Future<void> _openFilters() async {
    final chosen = await showDialog<_Filter>(
      context: context,
      builder: (_) => _FilterDialog((status: null, type: _type, difficulty: _difficulty, subject: _subject)),
    );
    if (chosen == null || !mounted) return;
    setState(() {
      _type = chosen.type;
      _difficulty = chosen.difficulty;
      _subject = chosen.subject;
    });
  }

  @override
  Widget build(BuildContext context) {
    final college = widget.staff?.collegeId;
    final ours = college == null ? null : _adoptedProvider(college);
    final adopted = ours == null ? null : ref.watch(ours);
    final used = {for (final q in adopted?.value ?? const <Question>[]) q.versionId};
    final showsOurs = _shown == _ours && ours != null;
    final found = _foundProvider((
      status: _shown == _ours ? null : _shown,
      type: _type,
      difficulty: _difficulty,
      subject: _subject,
    ));
    return ListPage<Question>(
      title: context.tr('adminGlobal.globalLibrary'),
      state: showsOurs ? adopted! : ref.watch(found),
      refresh: () => showsOurs ? ref.refresh(ours.future) : ref.refresh(found.future),
      website: '/admin/global',
      empty: context.tr('adminGlobal.noQuestionsMatch'),
      drawer: widget.drawer,
      add: _reviews ? (context.tr('adminGlobal.generate'), _generate) : null,
      header: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        spacing: 12,
        children: [
          Text(
            context.tr(
              college == null
                  ? 'adminGlobal.sharedCentrallyApprovedQuestionsThat'
                  : 'adminGlobal.sharedCentrallyApprovedQuestionsAdd',
            ),
            style: mutedText(context),
          ),
          FilterChips(
            values: [
              null,
              if (_reviews) ...['in_review', 'approved', 'rejected'],
              if (ours != null) _ours,
            ],
            chosen: _shown,
            label: (value) => switch (value) {
              null => context.tr(_reviews ? 'app.allStatuses' : 'app.allShared'),
              _ours => context.tr('adminGlobal.inYourExamPool'),
              _ => questionStatusText(context, value),
            },
            onChosen: (value) => setState(() => _shown = value),
          ),
          if (!showsOurs)
            FilterButton(
              count: [_type, _difficulty].nonNulls.length + (_subject.isEmpty ? 0 : 1),
              onPressed: _openFilters,
            ),
        ],
      ),
      row: (q) => QuestionCard(
        q,
        key: ValueKey(q.versionId),
        actions: _actions(q, college, isUsed: adopted?.value == null ? null : used.contains(q.versionId)),
      ),
    );
  }

  /// [isUsed] is null while that is not known.
  Widget? _actions(Question q, int? college, {required bool? isUsed}) {
    final idle = busy == null;
    if (_reviews && q.status == 'in_review') {
      return ButtonRow([
        OutlinedButton(
          onPressed: idle ? () => _reject(q) : null,
          child: Text(context.tr('reviewReason.sendBack')),
        ),
        SubmitButton(
          label: context.tr('adminGlobal.approve'),
          busy: busy == q.versionId,
          onPressed: () => idle ? _approve(q) : null,
        ),
      ]);
    }
    if (college == null || q.status != 'approved' || isUsed == null) return null;
    return isUsed
        ? Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            spacing: 8,
            children: [
              IconLine(Icons.check_circle_outline, context.tr('adminGlobal.inYourExamPool')),
              OutlinedButton(
                onPressed: idle ? () => _remove(college, q) : null,
                child: Text(context.tr('adminGlobal.removeFromPool')),
              ),
            ],
          )
        : SubmitButton(
            label: context.tr('adminGlobal.addToMyExamPool'),
            busy: busy == q.versionId,
            onPressed: () => idle ? _add(college, q) : null,
          );
  }
}

class _FilterDialog extends StatefulWidget {
  const _FilterDialog(this.filter);
  final _Filter filter;

  @override
  State<_FilterDialog> createState() => _FilterDialogState();
}

class _FilterDialogState extends State<_FilterDialog> {
  late var _type = widget.filter.type;
  late var _difficulty = widget.filter.difficulty;
  late final _subject = TextEditingController(text: widget.filter.subject);

  @override
  void dispose() {
    _subject.dispose();
    super.dispose();
  }

  void _close({bool clear = false}) => Navigator.pop<_Filter>(context, (
    status: null,
    type: clear ? null : _type,
    difficulty: clear ? null : _difficulty,
    subject: clear ? '' : _subject.text.trim(),
  ));

  @override
  Widget build(BuildContext context) => AlertDialog(
    scrollable: true,
    title: Text(context.tr('app.filters')),
    content: SizedBox(
      width: 440,
      child: Column(
        mainAxisSize: MainAxisSize.min,
        spacing: 16,
        children: [
          TextField(
            controller: _subject,
            maxLength: 128,
            decoration: InputDecoration(
              labelText: context.tr('adminGlobal.subject'),
              hintText: context.tr('adminGlobal.eGPhysics'),
              counterText: '',
            ),
          ),
          ChoiceField(
            label: context.tr('adminGlobal.type'),
            value: _type,
            options: choices(context, typeTexts),
            none: context.tr('adminGlobal.allTypes'),
            onChanged: (type) => setState(() => _type = type),
          ),
          ChoiceField(
            label: context.tr('adminGlobal.difficulty'),
            value: _difficulty,
            options: choices(context, difficultyTexts),
            none: context.tr('adminGlobal.any'),
            onChanged: (difficulty) => setState(() => _difficulty = difficulty),
          ),
        ],
      ),
    ),
    actions: [
      TextButton(onPressed: () => _close(clear: true), child: Text(context.tr('app.clearFilters'))),
      FilledButton(onPressed: _close, child: Text(context.tr('adminGlobal.search'))),
    ],
  );
}
