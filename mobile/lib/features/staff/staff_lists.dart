import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../exam/math_text.dart';
import 'staff.dart';

/// The lists behind the numbers of the home screen (US-82). They only show;
/// deciding comes with US-83, US-85, US-86 and US-93.

const _statusTexts = {
  'draft': 'app.statusDraft',
  'awaiting_approval': 'admin.awaitingApproval',
  'approved': 'app.statusApproved',
  'scheduled': 'admin.scheduled',
  'live': 'admin.live',
  'closed': 'app.statusClosed',
  'results_pending': 'app.statusPending',
  'published': 'app.statusPublished',
  'archived': 'app.statusArchived',
  'cancelled': 'app.statusCancelled',
};

/// A status that a newer server has is shown as it is.
String _status(BuildContext context, String status) => switch (_statusTexts[status]) {
  final key? => context.tr(key),
  null => status,
};

class StaffExamCard extends StatelessWidget {
  const StaffExamCard(this.exam, {super.key});
  final StaffExam exam;

  @override
  Widget build(BuildContext context) => InfoCard(
    title: exam.title,
    pill: StatusPill(_status(context, exam.status), live: exam.status == 'live'),
    lines: [
      if (exam.offering != null || exam.type != null)
        Text(joinParts(context, [?exam.offering, ?exam.type]), style: mutedText(context)),
      if (exam.startAt case final start? when exam.status != 'live')
        IconLine(
          Icons.calendar_today_outlined,
          context.tr('student.opens', {'when': showTime(context, start)}),
        ),
      if (exam.endAt case final end?)
        IconLine(Icons.event_busy_outlined, context.tr('app.closes', {'when': showTime(context, end)})),
    ],
  );
}

/// A list with its loading, error and empty states, and the way to the
/// website for changes.
class _ListPage<T> extends ConsumerWidget {
  const _ListPage({
    required this.title,
    required this.state,
    required this.refresh,
    required this.website,
    required this.empty,
    required this.row,
    this.header,
  });
  final String title;
  final AsyncValue<List<T>> state;
  final Future<Object?> Function() refresh;
  final String website;
  final String empty;
  final Widget Function(T) row;
  final Widget? header;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    Future<void> again() async {
      try {
        await refresh();
      } on ApiException {
        /* shown below */
      }
    }

    final items = state.value;
    return Scaffold(
      appBar: AppBar(
        title: Text(title),
        actions: [
          IconButton(
            tooltip: context.tr('app.openWebsite'),
            icon: const Icon(Icons.open_in_new),
            onPressed: () => openWebsite(context, ref, website),
          ),
        ],
      ),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: [
            ?header,
            if (state.error case final error? when !state.isLoading) ...[
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ],
            if (items == null) ...[
              if (state.isLoading) const PageLoading(),
            ] else if (items.isEmpty)
              Text(empty, style: mutedText(context))
            else ...[
              for (final item in items) row(item),
              Text(context.tr('app.onWebsite'), style: mutedText(context)),
            ],
          ],
        ),
      ),
    );
  }
}

Staff _staff(SignedInStaff session) => (userId: session.me.id, collegeId: session.college.id);

class StaffExams extends ConsumerWidget {
  const StaffExams({super.key, required this.session, this.status});
  final SignedInStaff session;

  /// Null shows all but the archived ones, as on the website.
  final String? status;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = staffExamsProvider(_staff(session));
    final state = ref.watch(provider);
    final chosen = _statusTexts.containsKey(status) ? status : null;
    return _ListPage<StaffExam>(
      title: context.tr('adminLayout.exams'),
      state: state.whenData(
        (exams) => [...exams.where((e) => chosen == null ? e.status != 'archived' : e.status == chosen)],
      ),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/exams',
      empty: context.tr('app.noExams'),
      row: StaffExamCard.new,
      header: SingleChildScrollView(
        scrollDirection: Axis.horizontal,
        child: Row(
          spacing: 8,
          children: [
            // The chosen one first, so that it is always in view.
            for (final value in {chosen, null, ..._statusTexts.keys})
              ChoiceChip(
                label: Text(value == null ? context.tr('app.allStatuses') : _status(context, value)),
                selected: value == chosen,
                selectedColor: Theme.of(context).colorScheme.primaryContainer,
                onSelected: (_) => context.go(value == null ? '/staff/exams' : '/staff/exams?status=$value'),
              ),
          ],
        ),
      ),
    );
  }
}

class QuestionsInReview extends ConsumerWidget {
  const QuestionsInReview({super.key, required this.session});
  final SignedInStaff session;

  static const _types = {
    'single_mcq': 'questionForm.singleChoice',
    'multi_mcq': 'questionForm.multiSelect',
    'true_false': 'questionForm.trueFalse',
    'numerical': 'questionForm.numerical',
  };
  static const _difficulties = {
    'easy': 'questionForm.easy',
    'medium': 'questionForm.medium',
    'hard': 'questionForm.hard',
  };

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = questionsInReviewProvider((staff: _staff(session), isAdmin: session.isAdmin));
    return _ListPage<ReviewQuestion>(
      title: context.tr(session.isAdmin ? 'admin.questionsInReview' : 'admin.myQuestionsInReview'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/questions',
      empty: context.tr('app.noQuestionsInReview'),
      row: (q) => Card(
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 8,
            children: [
              MathText(q.text, style: Theme.of(context).textTheme.bodyLarge),
              Text(
                joinParts(context, [
                  if (_types[q.type] case final key?) context.tr(key),
                  if (_difficulties[q.difficulty] case final key?) context.tr(key),
                  '${context.tr('questionForm.marks')}: ${q.marks}',
                  ?q.outcome,
                ]),
                style: mutedText(context),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

class StudentsWaiting extends ConsumerWidget {
  const StudentsWaiting({super.key, required this.session});
  final SignedInStaff session;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = studentsWaitingProvider(_staff(session));
    return _ListPage<WaitingStudent>(
      title: context.tr('app.studentsWaiting'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/people',
      empty: context.tr('app.noStudentsWaiting'),
      row: (student) => InfoCard(
        title: student.name,
        lines: [
          if (student.rollNumber case final number?) IconLine(Icons.badge_outlined, number),
          if (student.email case final email?) IconLine(Icons.mail_outline, email),
          if (student.registeredAt case final at?)
            IconLine(Icons.schedule, context.tr('app.registeredAt', {'when': showTime(context, at)})),
        ],
      ),
    );
  }
}
