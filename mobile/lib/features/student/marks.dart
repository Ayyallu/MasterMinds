import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exam.dart';

typedef ExamMarks = ({
  String title,
  String type,
  String weightage,
  num outOf,
  String state,
  num? marks,
  String? weighted,
  String? supplementary,
});

typedef CourseMarks = ({String course, String? term, List<ExamMarks> exams, String? total, String? maximum});

/// "20.00" is shown as 20, "13.50" as 13.5.
String _short(Object? n) => showMarks(num.parse(n! as String));

/// Null when the college does not show internal marks. Loaded each time it is
/// opened, because marks can be corrected; not kept on the phone.
final myMarksProvider = FutureProvider.autoDispose.family<List<CourseMarks>?, Student>(
  (ref, student) async => readJson(
    await ref
        .watch(sessionApiProvider)
        .get('/student/internal-marks', query: {'institution_id': '${student.collegeId}'}),
    (j) => j['enabled'] != true
        ? null
        : [
            for (final c in (j['courses']! as List<Object?>).cast<Map<String, Object?>>())
              (
                course: '${c['course_code']} ${c['course_name']}',
                term: c['term_name'] as String?,
                exams: [
                  for (final e in (c['exams']! as List<Object?>).cast<Map<String, Object?>>())
                    () {
                      final other = e['supplementary'] as Map<String, Object?>?;
                      return (
                        title: e['title']! as String,
                        type: e['exam_type']! as String,
                        weightage: _short(e['weightage']),
                        outOf: (other ?? e)['out_of']! as num,
                        state: e['state']! as String,
                        marks: e['marks'] as num?,
                        weighted: e['weighted'] == null ? null : _short(e['weighted']),
                        supplementary: other?['title'] as String?,
                      );
                    }(),
                ],
                total: c['total'] == null ? null : _short(c['total']),
                maximum: c['maximum'] == null ? null : _short(c['maximum']),
              ),
          ],
  ),
);

/// The student's own internal marks, course by course (US-122).
class MyMarks extends ConsumerWidget {
  const MyMarks({super.key, required this.student});
  final Student student;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = myMarksProvider(student);
    final state = ref.watch(provider);
    Future<void> again() async {
      try {
        final _ = await ref.refresh(provider.future);
      } on ApiException {
        /* shown below */
      }
    }

    return Scaffold(
      appBar: AppBar(title: Text(context.tr('myMarks.title'))),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: switch (state) {
            AsyncError(:final error, isLoading: false) => [
              Notice(error is ApiException ? error.message : context.tr('myMarks.loadFailed')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ],
            AsyncData(value: null) => [Notice(context.tr('myMarks.hidden'), isError: false)],
            AsyncData(value: final courses?) when courses.isEmpty => [
              InfoCard(
                title: context.tr('myMarks.none'),
                icon: Icons.bar_chart_outlined,
                lines: [Text(context.tr('myMarks.noneBody'), style: mutedText(context))],
              ),
            ],
            AsyncData(value: final courses?) => [
              Text(context.tr('myMarks.subtitle'), style: mutedText(context)),
              for (final course in courses) _CourseCard(course),
              Text(context.tr('myMarks.how'), style: mutedText(context)),
            ],
            _ => const [PageLoading()],
          },
        ),
      ),
    );
  }
}

class _CourseCard extends StatelessWidget {
  const _CourseCard(this.course);
  final CourseMarks course;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    Widget row(List<Widget> left, String right, {bool strong = false}) => MergeSemantics(
      child: Row(
        spacing: 16,
        children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: left),
          ),
          Flexible(
            child: Text(
              right,
              textAlign: TextAlign.end,
              style: strong ? theme.textTheme.titleMedium : theme.textTheme.titleSmall,
            ),
          ),
        ],
      ),
    );

    return InfoCard(
      title: course.course,
      lines: [
        if (course.term case final term?) Text(term, style: mutedText(context)),
        for (final e in course.exams) ...[
          const Divider(height: 8),
          row(
            [
              Text(e.title),
              Text(
                joinParts(context, [
                  e.type,
                  e.state == 'scored'
                      ? context.tr('myMarks.marks', {
                          'marks': showMarks(e.marks!),
                          'out_of': showMarks(e.outOf),
                        })
                      : context.tr('myMarks.weight', {'weightage': e.weightage}),
                ]),
                style: mutedText(context),
              ),
              if (e.supplementary case final title?)
                Text(context.tr('myMarks.supplementary', {'title': title}), style: mutedText(context)),
            ],
            switch (e.state) {
              'scored' => context.tr('myMarks.counts', {'weighted': e.weighted!, 'weightage': e.weightage}),
              'absent' => context.tr('internalMarks.absent'),
              'not_scored' => context.tr('internalMarks.notScored'),
              _ => context.tr('myMarks.notPublished'),
            },
          ),
        ],
        if ((course.total, course.maximum) case (final total?, final maximum?)) ...[
          const Divider(height: 8),
          row(
            [Text(context.tr('myMarks.total'), style: theme.textTheme.titleSmall)],
            context.tr('myMarks.counts', {'weighted': total, 'weightage': maximum}),
            strong: true,
          ),
        ],
      ],
    );
  }
}
