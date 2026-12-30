import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/app_update.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../auth/sign_out_button.dart';
import '../staff/audit_log.dart' show actionText;
import '../staff/staff_home.dart' show NumberTiles;
import 'library.dart';
import 'platform.dart';

/// Colleges, requests and AI cost at a glance (US-98).
class PlatformHome extends ConsumerWidget {
  const PlatformHome({super.key, required this.session});
  final SignedInPlatform session;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final tooOld = ref.watch(appUpdateProvider).value != null;
    // A reviewer has one task, which is the home screen then (US-101).
    if (!session.me.isSuperAdmin && !tooOld) {
      return GlobalLibrary(
        session: session,
        drawer: PlatformMenu(session: session),
      );
    }
    final state = tooOld ? null : ref.watch(platformBoardProvider);
    Future<void> refresh() async {
      try {
        ref.invalidate(platformBoardProvider);
        await ref.read(platformBoardProvider.future);
      } on ApiException {
        /* shown below */
      }
    }

    return Scaffold(
      appBar: AppBar(title: const Text('MasterMinds')),
      drawer: tooOld ? null : PlatformMenu(session: session),
      body: SafeArea(
        child: PageList(
          onRefresh: refresh,
          children: [
            PageHeading(
              context.tr('admin.welcome', {'v': session.me.fullName.split(' ').first}),
              large: true,
            ),
            Text(platformRole(context, session), style: mutedText(context)),
            const UpdateNotice(),
            if (!tooOld) ...[
              if (state?.error case final error? when !state!.isLoading) ...[
                Notice(error is ApiException ? error.message : context.tr('app.serverError')),
                FilledButton(onPressed: refresh, child: Text(context.tr('app.retry'))),
              ],
              if (state?.value case final board?)
                ..._content(context, board)
              else if (state?.isLoading ?? false)
                const PageLoading(),
            ],
          ],
        ),
      ),
    );
  }

  List<Widget> _content(BuildContext context, PlatformBoard b) => [
    NumberTiles([
      (context.tr('admin.activeColleges'), b.active, '/platform/colleges'),
      (context.tr('admin.disabledColleges'), b.disabled, '/platform/colleges?status=disabled'),
      (context.tr('admin.pendingRegistrations'), b.requests, '/platform/requests'),
      if (b.newIdeas > 0) (context.tr('ideas.newOnes'), b.newIdeas, '/platform/suggestions'),
      (context.tr('admin.above80AiBudget'), b.above80.length, '/platform/ai-usage'),
    ]),
    PageHeading(context.tr('admin.registrationRequests')),
    if (b.latestRequests.isEmpty)
      Text(context.tr('admin.noRequestsWaiting'), style: mutedText(context))
    else
      for (final r in b.latestRequests)
        InfoCard(
          title: r.name,
          lines: [Text(r.code, style: mutedText(context))],
          onTap: () => context.go('/platform/requests'),
        ),
    PageHeading(context.tr('admin.collegesAbove80AiBudget')),
    if (b.above80.isEmpty)
      Text(context.tr('admin.everyCollegeIsUnder80'), style: mutedText(context))
    else
      for (final c in b.above80)
        InfoCard(
          title: c.name,
          lines: [
            ExcludeSemantics(
              child: LinearProgressIndicator(
                value: (c.percent / 100).clamp(0, 1).toDouble(),
                minHeight: 8,
                borderRadius: BorderRadius.circular(4),
                color: Theme.of(context).colorScheme.error,
              ),
            ),
            Text('${context.tr('admin.aiBudgetUsed2')}: ${c.percent}%', style: mutedText(context)),
          ],
          onTap: () => context.go('/platform/ai-usage'),
        ),
    PageHeading(context.tr('admin.recentPlatformActivity')),
    if (b.events.isEmpty)
      Text(context.tr('admin.noPlatformActivityYet'), style: mutedText(context))
    else
      Card(
        child: Column(
          children: [
            for (final e in b.events)
              ListTile(
                title: Text(actionText(e.action)),
                subtitle: Text(
                  joinParts(context, [
                    ?e.college,
                    e.who ?? context.tr('admin.system'),
                    showTime(context, e.at),
                  ]),
                ),
              ),
          ],
        ),
      ),
  ];
}

/// The Super Admin's pages, or those of a Central Academic Reviewer.
class PlatformMenu extends ConsumerWidget {
  const PlatformMenu({super.key, required this.session});
  final SignedInPlatform session;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final me = session.me;
    Widget page(IconData icon, String text, String path) => ListTile(
      leading: Icon(icon),
      title: Text(context.tr(text)),
      onTap: () {
        Navigator.pop(context);
        context.go(path);
      },
    );
    return Drawer(
      child: SafeArea(
        child: SingleChildScrollView(
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Padding(
                padding: const EdgeInsets.all(16),
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(me.fullName, style: Theme.of(context).textTheme.titleMedium),
                    Text(platformRole(context, session), style: mutedText(context)),
                  ],
                ),
              ),
              const Divider(),
              if (me.isSuperAdmin) ...[
                page(Icons.account_balance_outlined, 'adminInstitutions.institutions', '/platform/colleges'),
                page(Icons.inbox_outlined, 'admin.registrationRequests', '/platform/requests'),
                page(Icons.manage_accounts_outlined, 'adminUsers.users', '/platform/users'),
                page(Icons.public, 'adminGlobal.globalLibrary', '/platform/library'),
                const Divider(),
                page(Icons.insights_outlined, 'adminAiUsage.aiUsage2', '/platform/ai-usage'),
                page(Icons.currency_rupee, 'adminAiBudgets.aiBudgets', '/platform/ai-budgets'),
                page(Icons.key_outlined, 'aiKeys.title', '/platform/ai-keys'),
                page(Icons.chat_outlined, 'chatbot.title', '/platform/chatbot'),
                const Divider(),
                page(Icons.lightbulb_outline, 'ideas.nav', '/platform/suggestions'),
                page(Icons.bar_chart, 'app.examReports', '/platform/reports'),
                page(Icons.history, 'adminAudit.auditLog', '/platform/audit'),
              ] else
                page(Icons.public, 'adminGlobal.globalLibrary', '/platform'),
              const Divider(),
              page(Icons.settings_outlined, 'app.settings', '/platform/settings'),
              ListTile(
                leading: const Icon(Icons.open_in_new),
                title: Text(context.tr('app.openWebsite')),
                onTap: () {
                  Navigator.pop(context);
                  openWebsite(context, ref, '/admin');
                },
              ),
              ListTile(
                leading: const Icon(Icons.logout),
                title: Text(context.tr('common.signOut')),
                onTap: () => askSignOut(context, ref),
              ),
            ],
          ),
        ),
      ),
    );
  }
}

String platformRole(BuildContext context, SignedInPlatform session) =>
    context.tr(session.me.isSuperAdmin ? 'app.superAdmin' : 'app.reviewer');
