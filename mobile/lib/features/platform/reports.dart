import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../staff/audit_log.dart';
import '../staff/exam_results.dart';
import '../staff/results.dart';
import '../staff/staff.dart';
import '../staff/staff_lists.dart';
import 'platform.dart';

/// The audit log of every college, with a choice of college (US-100).
class PlatformAuditLog extends ConsumerWidget {
  const PlatformAuditLog({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) => AuditLog(
    path: '/admin/audit-events',
    colleges: [
      for (final c in ref.watch(managedCollegesProvider).value ?? const <ManagedCollege>[]) (c.id, c.name),
    ],
  );
}

/// Chooses the exam of a college whose report the Super Admin wants to read.
class PlatformReports extends ConsumerStatefulWidget {
  const PlatformReports({super.key, required this.session});
  final SignedInPlatform session;

  @override
  ConsumerState<PlatformReports> createState() => _PlatformReportsState();
}

class _PlatformReportsState extends ConsumerState<PlatformReports> {
  int? _college;

  @override
  Widget build(BuildContext context) {
    final colleges = ref.watch(managedCollegesProvider);
    final college = _college;
    final exams = college == null
        ? null
        : staffExamsProvider((userId: widget.session.me.id, collegeId: college));
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('app.examReports'))),
      body: SafeArea(
        child: LoadedList<List<StaffExam>?>(
          state: exams == null ? colleges.whenData((_) => null) : ref.watch(exams),
          refresh: () async {
            if (exams != null) return ref.refresh(exams.future);
            ref.invalidate(managedCollegesProvider);
            await ref.read(managedCollegesProvider.future);
            return null;
          },
          header: [
            Notice(context.tr('app.accessRecorded'), isError: false),
            ChoiceField<int>(
              label: context.tr('adminUsers.college'),
              value: college,
              options: [
                for (final c in colleges.value ?? const <ManagedCollege>[]) (c.id, '${c.name} (${c.code})'),
              ],
              onChanged: (id) => setState(() => _college = id),
            ),
          ],
          content: (exams) => [
            if (exams != null && exams.isEmpty) Text(context.tr('app.noExams'), style: mutedText(context)),
            for (final e in exams ?? const <StaffExam>[])
              StaffExamCard(
                key: ValueKey(e.id),
                e,
                onTap: () => Navigator.push(
                  context,
                  MaterialPageRoute<void>(
                    builder: (_) => _Report(collegeId: college!, examId: e.id),
                  ),
                ),
              ),
          ],
        ),
      ),
    );
  }
}

/// Through the endpoint that records who opened it.
final _reportProvider = FutureProvider.autoDispose.family<ExamReport, ({int college, int exam})>(
  (ref, key) async => readJson(
    await ref.read(sessionApiProvider).get('/admin/institutions/${key.college}/exams/${key.exam}/report'),
    ExamReport.fromJson,
  ),
);

class _Report extends ConsumerWidget {
  const _Report({required this.collegeId, required this.examId});
  final int collegeId;
  final int examId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = _reportProvider((college: collegeId, exam: examId));
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('app.results'))),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(provider),
          refresh: () => ref.refresh(provider.future),
          content: (r) => [
            PageHeading(r.title, large: true),
            ReportFacts(r),
            PageHeading(context.tr('reportView.perStudentResults')),
            if (r.rows.isEmpty) Text(context.tr('reportView.noParticipantsYet'), style: mutedText(context)),
            for (final row in r.rows) ReportCard(key: ValueKey(row.attemptId), r, row),
          ],
        ),
      ),
    );
  }
}
