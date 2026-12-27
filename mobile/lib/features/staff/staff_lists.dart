import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'actions.dart';
import 'labels.dart';
import 'staff.dart';

/// The lists behind the numbers of the home screen (US-82).

class StaffExamCard extends StatelessWidget {
  const StaffExamCard(this.exam, {super.key, this.onTap});
  final StaffExam exam;

  /// Opens the exam by default.
  final VoidCallback? onTap;

  @override
  Widget build(BuildContext context) => InfoCard(
    title: exam.title,
    onTap: onTap ?? () => context.push('/staff/exams/${exam.id}'),
    pill: StatusPill(statusText(context, exam.status), live: exam.status == 'live'),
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
/// website.
/// Something loaded, as a page that can be pulled down to load again.
class LoadedList<T> extends StatelessWidget {
  const LoadedList({
    super.key,
    required this.state,
    required this.refresh,
    required this.content,
    this.header = const [],
  });

  /// Stays while something else is loaded, such as filters.
  final List<Widget> header;
  final AsyncValue<T> state;
  final Future<Object?> Function() refresh;
  final List<Widget> Function(T) content;

  @override
  Widget build(BuildContext context) {
    Future<void> again() async {
      try {
        await refresh();
      } on ApiException {
        /* shown below */
      }
    }

    return PageList(
      onRefresh: again,
      children: [
        ...header,
        if (state.error case final error? when !state.isLoading) ...[
          Notice(error is ApiException ? error.message : context.tr('app.serverError')),
          FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
        ],
        if (state.value case final value?) ...content(value) else if (state.isLoading) const PageLoading(),
      ],
    );
  }
}

class ListPage<T> extends ConsumerWidget {
  const ListPage({
    super.key,
    required this.title,
    required this.state,
    required this.refresh,
    required this.website,
    required this.empty,
    required this.row,
    this.header,
    this.footer,
    this.add,
    this.drawer,
  });
  final String title;
  final AsyncValue<List<T>> state;
  final Future<Object?> Function() refresh;
  final String website;
  final String empty;
  final Widget Function(T) row;
  final Widget? header;
  final Widget? footer;

  /// For a page that is a home screen.
  final Widget? drawer;

  /// The button for a new row, with its text.
  final (String, VoidCallback)? add;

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
      drawer: drawer,
      floatingActionButton: switch (add) {
        (final label, final onPressed) => FloatingActionButton.extended(
          onPressed: onPressed,
          icon: const Icon(Icons.add),
          label: Text(label),
        ),
        _ => null,
      },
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
            else
              for (final item in items) row(item),
            ?footer,
            // So that the button never covers the last row.
            if (add != null) const SizedBox(height: 72),
          ],
        ),
      ),
    );
  }
}

class StaffExams extends ConsumerWidget {
  const StaffExams({super.key, required this.session, this.status});
  final SignedInStaff session;

  /// Null shows all but the archived ones, as on the website.
  final String? status;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = staffExamsProvider(session.staff);
    final state = ref.watch(provider);
    final chosen = statusTexts.containsKey(status) ? status : null;
    return ListPage<StaffExam>(
      title: context.tr('adminLayout.exams'),
      state: state.whenData(
        (exams) => [...exams.where((e) => chosen == null ? e.status != 'archived' : e.status == chosen)],
      ),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/exams',
      empty: context.tr('app.noExams'),
      row: StaffExamCard.new,
      add: (context.tr('adminExams.createExam'), () => context.push('/staff/exams/new')),
      header: FilterChips(
        values: [null, ...statusTexts.keys],
        chosen: chosen,
        label: (value) => value == null ? context.tr('app.allStatuses') : statusText(context, value),
        onChosen: (value) => context.go(value == null ? '/staff/exams' : '/staff/exams?status=$value'),
      ),
    );
  }
}

/// Students who registered themselves; the College Admin decides (US-93).
class StudentsWaiting extends ConsumerStatefulWidget {
  const StudentsWaiting({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<StudentsWaiting> createState() => _StudentsWaitingState();
}

class _StudentsWaitingState extends ConsumerState<StudentsWaiting> with PageActions {
  @override
  void reload() => ref
    ..invalidate(studentsWaitingProvider)
    ..invalidate(dashboardProvider);

  Future<void> _decide(WaitingStudent s, String how, String done) => act(
    '$how ${s.id}',
    () => api.post('/institutions/${widget.session.college.id}/memberships/$how', body: {'user_id': s.id}),
    done: done,
  );

  Future<void> _reject(WaitingStudent s) async {
    if (await askFirst(
      context,
      title: tr('adminPeople.rejectRegistration'),
      body: tr('adminPeople.willNotBeAbleTo', {'full_name': s.name, 'v': s.rollNumber ?? s.email ?? ''}),
      confirm: tr('adminPeople.reject'),
    )) {
      await _decide(s, 'reject', 'app.studentRejected');
    }
  }

  @override
  Widget build(BuildContext context) {
    final provider = studentsWaitingProvider(widget.session.staff);
    return ListPage<WaitingStudent>(
      title: context.tr('app.studentsWaiting'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/people',
      empty: context.tr('app.noStudentsWaiting'),
      row: (student) => InfoCard(
        key: ValueKey(student.id),
        title: student.name,
        lines: [
          if (student.rollNumber case final number?) IconLine(Icons.badge_outlined, number),
          if (student.email case final email?) IconLine(Icons.mail_outline, email),
          if (student.registeredAt case final at?)
            IconLine(Icons.schedule, context.tr('app.registeredAt', {'when': showTime(context, at)})),
        ],
        action: ButtonRow([
          OutlinedButton(
            onPressed: busy == null ? () => _reject(student) : null,
            child: Text(context.tr('adminPeople.reject')),
          ),
          SubmitButton(
            label: context.tr('adminPeople.approve'),
            busy: busy == 'approve ${student.id}',
            onPressed: () => _decide(student, 'approve', 'app.studentApproved'),
          ),
        ]),
      ),
    );
  }
}

/// One of a few values in a row that scrolls.
class FilterChips extends StatelessWidget {
  const FilterChips({
    super.key,
    required this.values,
    required this.chosen,
    required this.label,
    required this.onChosen,
  });
  final List<String?> values;
  final String? chosen;
  final String Function(String?) label;
  final ValueChanged<String?> onChosen;

  @override
  Widget build(BuildContext context) => SingleChildScrollView(
    scrollDirection: Axis.horizontal,
    child: Row(
      spacing: 8,
      children: [
        // The chosen one first, so that it is always in view.
        for (final value in {chosen, ...values})
          ChoiceChip(
            label: Text(label(value)),
            selected: value == chosen,
            selectedColor: Theme.of(context).colorScheme.primaryContainer,
            onSelected: (_) => onChosen(value),
          ),
      ],
    ),
  );
}

class FilterButton extends StatelessWidget {
  const FilterButton({super.key, required this.count, required this.onPressed});

  /// How many filters are set.
  final int count;
  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) => OutlinedButton.icon(
    onPressed: onPressed,
    icon: const Icon(Icons.tune),
    label: Text(count == 0 ? context.tr('app.filters') : '${context.tr('app.filters')} ($count)'),
  );
}

class PageButtons extends StatelessWidget {
  const PageButtons({super.key, required this.page, required this.pages, required this.onPage});
  final int page;
  final int pages;
  final ValueChanged<int> onPage;

  @override
  Widget build(BuildContext context) => Row(
    mainAxisAlignment: MainAxisAlignment.center,
    children: [
      IconButton(
        tooltip: context.tr('cohorts.previous'),
        icon: const Icon(Icons.chevron_left),
        onPressed: page > 1 ? () => onPage(page - 1) : null,
      ),
      Text('$page / $pages'),
      IconButton(
        tooltip: context.tr('cohorts.next'),
        icon: const Icon(Icons.chevron_right),
        onPressed: page < pages ? () => onPage(page + 1) : null,
      ),
    ],
  );
}
