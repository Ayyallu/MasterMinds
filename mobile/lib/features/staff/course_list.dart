import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'questions.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// The course offerings: all for a College Admin, their own for faculty
/// (US-91).
class CourseList extends ConsumerWidget {
  const CourseList({super.key, required this.session});
  final SignedInStaff session;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = offeringsProvider(session.staff);
    return ListPage(
      title: context.tr('adminCourses.courses'),
      state: ref.watch(provider),
      refresh: () => ref.refresh(provider.future),
      website: '/admin/courses',
      empty: context.tr(
        session.isAdmin ? 'adminCourses.noCourseOfferings' : 'adminCourses.offeringsYouTeachAppearHere',
      ),
      add: session.isAdmin
          ? (context.tr('adminCourses.offerACourse'), () => context.push('/staff/courses/new'))
          : null,
      row: (o) => InfoCard(
        title: o.course.isEmpty ? o.name : o.course,
        pill: o.isOld
            ? StatusPill(context.tr('adminCourses.migrated'))
            : o.isElective
            ? StatusPill(context.tr('adminCourses.elective'))
            : null,
        lines: [
          if (o.details.isNotEmpty) Text(o.details, style: mutedText(context)),
          IconLine(Icons.group_outlined, '${context.tr('adminCourses.students')}: ${o.students}'),
        ],
        onTap: () => context.push('/staff/courses/${o.id}'),
      ),
      footer: session.isAdmin
          ? OutlinedButton.icon(
              icon: const Icon(Icons.event_outlined),
              onPressed: () => showDialog<void>(context: context, builder: (_) => _Census(session.staff)),
              label: Text(context.tr('adminResults.enrollmentCensus')),
            )
          : null,
    );
  }
}

final _censusProvider = FutureProvider.autoDispose.family<int, ({Staff staff, String day})>(
  (ref, key) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get('/institutions/${key.staff.collegeId}/reports/enrollment', query: {'census_date': key.day}),
    (j) => j['active_enrollments']! as int,
  ),
);

/// How many students were enrolled on a day (US-90).
class _Census extends ConsumerStatefulWidget {
  const _Census(this.staff);
  final Staff staff;

  @override
  ConsumerState<_Census> createState() => _CensusState();
}

class _CensusState extends ConsumerState<_Census> {
  DateTime? _day;

  Future<void> _pick() async {
    final day = await showDatePicker(
      context: context,
      initialDate: _day ?? DateTime.now(),
      firstDate: DateTime(2000),
      lastDate: DateTime.now().add(const Duration(days: 366)),
    );
    if (day != null && mounted) setState(() => _day = day);
  }

  @override
  Widget build(BuildContext context) {
    final day = _day;
    // As the server wants it, whatever the language of the phone.
    final iso = day == null ? null : DateFormat('yyyy-MM-dd', 'en').format(day);
    final shown = day == null
        ? null
        : DateFormat.yMMMd(Localizations.localeOf(context).languageCode).format(day);
    final field = PickField(
      label: context.tr('adminResults.censusDate'),
      value: shown,
      icon: Icons.calendar_today_outlined,
      onTap: _pick,
    );
    final provider = iso == null ? null : _censusProvider((staff: widget.staff, day: iso));
    return LoadedDialog(
      title: context.tr('adminResults.enrollmentCensus'),
      state: provider == null ? const AsyncData<int?>(null) : ref.watch(provider).whenData<int?>((n) => n),
      onRetry: () => ref.invalidate(provider!),
      content: (count) => [
        Text(context.tr('adminResults.activeEnrollmentsAsOfA'), style: mutedText(context)),
        field,
        if (count != null)
          InfoCard(
            title: context.tr('adminResults.activeEnrollmentsOn', {'date': shown!}),
            strong: '$count',
            lines: const [],
          ),
      ],
    );
  }
}
