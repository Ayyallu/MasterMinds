import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/app_update.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/college_picker.dart' show CollegeLogo;
import '../auth/models.dart';
import '../auth/delete_account.dart';
import '../auth/screen_choices.dart';
import '../messages/message_choice.dart';
import '../messages/messages.dart';
import '../auth/session.dart';
import '../auth/sign_out_button.dart';
import '../student/college_title.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// What needs this person today (US-82). The server decides what they see.
class StaffHome extends ConsumerStatefulWidget {
  const StaffHome({super.key, required this.session});
  final SignedInStaff session;

  @override
  ConsumerState<StaffHome> createState() => _StaffHomeState();
}

class _StaffHomeState extends ConsumerState<StaffHome> {
  late final AppLifecycleListener _lifecycle;

  Staff get _staff => (userId: widget.session.me.id, collegeId: widget.session.college.id);

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(
      onResume: () {
        ref.invalidate(dashboardProvider(_staff));
        if (ref.read(appUpdateProvider).hasError) ref.invalidate(appUpdateProvider);
      },
    );
  }

  @override
  void dispose() {
    _lifecycle.dispose();
    super.dispose();
  }

  Future<void> _refresh() async {
    try {
      ref.invalidate(dashboardProvider(_staff));
      await ref.read(dashboardProvider(_staff).future);
    } on ApiException {
      /* shown by build */
    }
  }

  @override
  Widget build(BuildContext context) {
    final state = ref.watch(dashboardProvider(_staff));
    final data = state.value;
    final tooOld = ref.watch(appUpdateProvider).value != null;
    return Scaffold(
      appBar: AppBar(title: CollegeTitle(session: widget.session)),
      drawer: tooOld ? null : StaffMenu(session: widget.session),
      body: SafeArea(
        child: PageList(
          onRefresh: _refresh,
          children: [
            PageHeading(
              context.tr(widget.session.isAdmin ? 'admin.collegeTitle' : 'admin.facultyTitle'),
              large: true,
            ),
            Text(_role(context, widget.session, isHod: data?.isHod ?? false), style: mutedText(context)),
            const UpdateNotice(),
            if (!tooOld) ...[
              if (state.error case final error? when !state.isLoading) ...[
                Notice(error is ApiException ? error.message : context.tr('app.serverError')),
                FilledButton(onPressed: _refresh, child: Text(context.tr('app.retry'))),
              ],
              if (data != null) ..._content(context, data) else if (state.isLoading) const PageLoading(),
            ],
          ],
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, Dashboard d) {
    final isAdmin = widget.session.isAdmin;
    String exams(String status) => '/staff/exams?status=$status';
    int count(String status) => d.counts[status] ?? 0;
    return [
      NumberTiles([
        (context.tr('admin.awaitingApproval'), count('awaiting_approval'), exams('awaiting_approval')),
        if (d.studentsWaiting case final n?) (context.tr('app.studentsWaiting'), n, '/staff/students'),
        (context.tr('admin.live'), count('live'), exams('live')),
        (context.tr('admin.scheduled'), count('scheduled'), exams('scheduled')),
        (context.tr('admin.drafts'), count('draft'), exams('draft')),
        if (!isAdmin && d.isHod)
          (context.tr('admin.questionsToReview'), d.questionsToReview, '/staff/questions?status=in_review'),
        (
          context.tr(isAdmin ? 'admin.questionsInReview' : 'admin.myQuestionsInReview'),
          d.questionsInReview,
          isAdmin ? '/staff/questions' : '/staff/questions?mine=true',
        ),
        if (d.aiFinished > 0) (context.tr('aiJobs.finishedTile'), d.aiFinished, '/staff/ai/jobs'),
      ]),
      if (isAdmin || d.isHod) ...[
        PageHeading(context.tr('admin.waitingForYourApproval')),
        ..._exams(d.toDecide, 'admin.nothingIsWaitingForApproval'),
      ],
      PageHeading(context.tr('admin.liveExams')),
      ..._exams(d.live, isAdmin ? 'admin.noExamIsLiveRight' : 'admin.noneOfYourExamsIs'),
      PageHeading(context.tr('admin.comingUp')),
      ..._exams(d.upcoming, 'admin.noExamsAreScheduled'),
      if (!isAdmin || d.courses.isNotEmpty) ...[
        PageHeading(context.tr('admin.myCourseOfferings')),
        if (d.courses.isEmpty) Text(context.tr('admin.youAreNotTeachingAny'), style: mutedText(context)),
        for (final course in d.courses)
          InfoCard(
            title: course.title,
            lines: [
              Text(course.details, style: mutedText(context)),
              IconLine(
                Icons.people_outline,
                context.tr('admin.students', {'students': '${course.students}'}),
              ),
            ],
          ),
        PageHeading(context.tr('admin.aiUseThisMonth')),
        InfoCard(
          title: '₹${d.aiUse.spent}',
          lines: [
            Text(
              context.tr('app.aiNumbers', {'jobs': '${d.aiUse.jobs}', 'questions': '${d.aiUse.questions}'}),
              style: mutedText(context),
            ),
            if (d.aiUse.unpriced > 0)
              Text(
                context.tr('admin.jobSOnAModel', {'unpriced_jobs': '${d.aiUse.unpriced}'}),
                style: mutedText(context),
              ),
          ],
        ),
      ],
      if (d.aiBudget case final budget?) ...[
        PageHeading(context.tr('admin.aiBudgetThisMonth')),
        _Budget(budget),
      ],
    ];
  }

  List<Widget> _exams(List<StaffExam> exams, String empty) => exams.isEmpty
      ? [Text(context.tr(empty), style: mutedText(context))]
      : [for (final exam in exams) StaffExamCard(exam)];
}

String _role(BuildContext context, SignedInStaff session, {required bool isHod}) => context.tr(
  session.isAdmin
      ? 'adminUsers.collegeAdmin'
      : isHod
      ? 'app.hod'
      : 'adminUsers.faculty',
);

/// One strip of numbers: two beside each other, or one when the text is large.
class NumberTiles extends StatelessWidget {
  const NumberTiles(this.tiles, {super.key});
  final List<(String, int, String)> tiles;

  @override
  Widget build(BuildContext context) {
    final columns = MediaQuery.textScalerOf(context).scale(16) > 22 ? 1 : 2;
    return Card(
      child: Column(
        children: [
          for (var i = 0; i < tiles.length; i += columns) ...[
            if (i > 0) const Divider(height: 1),
            IntrinsicHeight(
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // A last one without a neighbour has the whole row.
                  for (var j = i; j < i + columns && j < tiles.length; j++) ...[
                    if (j > i) const VerticalDivider(width: 1),
                    Expanded(child: _Tile(tiles[j])),
                  ],
                ],
              ),
            ),
          ],
        ],
      ),
    );
  }
}

class _Tile extends StatelessWidget {
  const _Tile(this.tile);
  final (String, int, String) tile;

  @override
  Widget build(BuildContext context) {
    final (label, number, path) = tile;
    final theme = Theme.of(context);
    return Semantics(
      button: true,
      label: '$label: $number',
      excludeSemantics: true,
      onTap: () => context.go(path),
      child: InkWell(
        onTap: () => context.go(path),
        child: Padding(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            spacing: 4,
            children: [
              Text(
                '$number',
                style: theme.textTheme.headlineSmall?.copyWith(
                  color: number > 0 ? null : theme.colorScheme.onSurfaceVariant,
                  fontFeatures: const [FontFeature.tabularFigures()],
                ),
              ),
              Text(label, style: mutedText(context)),
            ],
          ),
        ),
      ),
    );
  }
}

class _Budget extends StatelessWidget {
  const _Budget(this.budget);
  final AiBudget budget;

  @override
  Widget build(BuildContext context) => InfoCard(
    title: context.tr('admin.of', {'spent_inr': budget.spent, 'effective_budget_inr': budget.budget}),
    lines: [
      ExcludeSemantics(
        child: LinearProgressIndicator(
          value: (budget.percent / 100).clamp(0, 1).toDouble(),
          minHeight: 8,
          borderRadius: BorderRadius.circular(4),
          color: budget.warning || budget.usedUp ? Theme.of(context).colorScheme.error : null,
        ),
      ),
      Text('${context.tr('admin.aiBudgetUsed2')}: ${budget.percent}%', style: mutedText(context)),
      if (budget.usedUp)
        Notice(context.tr('admin.usedUpGenerationIsPaused'))
      else if (budget.warning)
        IconLine(Icons.warning_amber, context.tr('admin.above80')),
    ],
  );
}

/// Only what this person's role has; the rest is on the website.
class StaffMenu extends StatelessWidget {
  const StaffMenu({super.key, required this.session});
  final SignedInStaff session;

  @override
  Widget build(BuildContext context) => Drawer(
    child: SafeArea(
      child: Consumer(
        builder: (context, ref, _) {
          final college = ref.watch(_collegeProvider(session.college.code)).value;
          Widget item(IconData icon, String text, VoidCallback onTap) => ListTile(
            leading: Icon(icon),
            title: Text(text),
            onTap: () {
              Navigator.pop(context);
              onTap();
            },
          );
          Widget page(IconData icon, String key, String path) =>
              item(icon, context.tr(key), () => context.go(path));
          return SingleChildScrollView(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              children: [
                Padding(
                  padding: const EdgeInsets.all(16),
                  child: Row(
                    spacing: 12,
                    children: [
                      CollegeLogo(college ?? College(code: session.college.code, name: session.college.name)),
                      Expanded(
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Text(session.me.fullName, style: Theme.of(context).textTheme.titleMedium),
                            Text(session.college.name, style: mutedText(context)),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                const Divider(),
                page(Icons.assignment_outlined, 'adminLayout.exams', '/staff/exams'),
                page(Icons.rate_review_outlined, 'adminQuestions.questionBank', '/staff/questions'),
                page(Icons.auto_awesome_outlined, 'adminAi.aiGeneration', '/staff/ai'),
                page(Icons.public, 'adminGlobal.globalLibrary', '/staff/library'),
                page(Icons.menu_book_outlined, 'adminCourses.courses', '/staff/courses'),
                page(Icons.report_outlined, 'questionReports.title', '/staff/question-reports'),
                if (session.me.chatColleges.contains(session.college.id))
                  page(Icons.flag_outlined, 'adminLayout.chatReports', '/staff/reports'),
                if (session.isAdmin) ...[
                  page(Icons.school_outlined, 'adminPeople.students', '/staff/people'),
                  page(Icons.how_to_reg_outlined, 'app.studentsWaiting', '/staff/students'),
                  page(Icons.groups_outlined, 'app.staff', '/staff/members'),
                  page(Icons.mail_outline, 'adminPeople.invitations', '/staff/invitations'),
                  page(Icons.account_tree_outlined, 'adminAcademic.academicStructure', '/staff/academic'),
                  page(Icons.tune, 'app.collegeSettings', '/staff/college'),
                ],
                const Divider(),
                page(Icons.lightbulb_outline, 'ideas.nav', '/staff/suggestions'),
                page(Icons.settings_outlined, 'app.settings', '/staff/settings'),
                item(
                  Icons.open_in_new,
                  context.tr('app.openWebsite'),
                  () => openWebsite(context, ref, '/admin'),
                ),
                ListTile(
                  leading: const Icon(Icons.logout),
                  title: Text(context.tr('common.signOut')),
                  onTap: () => askSignOut(context, ref),
                ),
              ],
            ),
          );
        },
      ),
    ),
  );
}

/// For the logo; the menu works without it.
final _collegeProvider = FutureProvider.autoDispose.family<College, String>(
  (ref, code) => ref.read(authRepositoryProvider).college(code),
);

class StaffSettings extends StatelessWidget {
  const StaffSettings({super.key, required this.session});
  final SignedInStaff session;

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('app.settings'))),
    body: PageColumn(
      alignment: Alignment.topCenter,
      children: [
        InfoCard(
          title: session.me.fullName,
          lines: [
            Text(session.college.name, style: mutedText(context)),
            Text(_role(context, session, isHod: false), style: mutedText(context)),
          ],
        ),
        const SizedBox(height: 24),
        const ScreenChoices(),
        const MessageChoice([MessageKind.approvals]),
        const SizedBox(height: 24),
        OutlinedButton.icon(
          icon: const Icon(Icons.lock_outline),
          label: Text(context.tr('password.title')),
          onPressed: () => context.go('/staff/settings/password'),
        ),
        const SizedBox(height: 8),
        DeleteAccountButton(onPressed: () => context.go('/staff/settings/delete-account')),
      ],
    ),
  );
}
