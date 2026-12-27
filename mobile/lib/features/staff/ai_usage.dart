import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exam_detail.dart' show FactsCard;
import 'staff_lists.dart';

typedef _Part = ({String name, String spent, int? jobs, int questions});
typedef _Usage = ({
  String month,
  num percent,
  bool warning,
  bool usedUp,
  String spent,
  String budget,
  String? topUp,
  String? held,
  String chosen,
  int unpriced,
  List<({String month, String spent, String chat, int jobs})> history,
  List<_Part> people,
  List<_Part> courses,
  ({String spent, int questions, List<_Part> courses})? chat,
});

String? _amount(Object? inr) => (double.tryParse('$inr') ?? 0) > 0 ? '₹$inr' : null;

/// [month] as `2026-12`, or null for this one.
final _usageProvider = FutureProvider.autoDispose.family<_Usage, ({int college, String? month})>(
  (ref, key) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get('/institutions/${key.college}/ai/usage', query: {'month': ?key.month}),
    (j) {
      Iterable<Map<String, Object?>> rows(Object? list) => (list! as List<Object?>).cast();
      _Part part(Map<String, Object?> r, {String? unnamed}) => (
        name: [?r['code'] as String?, ?r['name'] as String? ?? unnamed].join(' '),
        spent: '₹${r['spent_inr']}',
        jobs: r['job_count'] as int?,
        questions: r['questions']! as int,
      );
      final now = j['current']! as Map<String, Object?>;
      return (
        month: now['month']! as String,
        percent: now['percent_used']! as num,
        warning: now['warning']! as bool,
        usedUp: now['used_up']! as bool,
        spent: '₹${now['spent_inr']}',
        budget: '₹${now['effective_budget_inr']}',
        topUp: _amount(now['topup_inr']),
        held: _amount(now['reserved_inr']),
        chosen: j['month']! as String,
        unpriced: j['unpriced_jobs']! as int,
        history: [
          for (final h in rows(j['history']))
            (
              month: h['month']! as String,
              spent: '₹${h['spent_inr']}',
              chat: '₹${h['chat_inr'] ?? '0.00'}',
              jobs: h['job_count']! as int,
            ),
        ].reversed.toList(),
        people: [for (final r in rows(j['by_faculty'])) part(r)],
        courses: [for (final r in rows(j['by_course'])) part(r)],
        chat: switch (j['chatbot']) {
          final Map<String, Object?> chat => (
            spent: '₹${chat['spent_inr']}',
            questions: chat['questions']! as int,
            courses: [
              for (final r in rows(chat['by_course']))
                part(r, unnamed: tr('adminAiUsage.collegeInformation')),
            ],
          ),
          _ => null,
        },
      );
    },
  ),
);

/// What a college spent on AI: this month, the last 6 months, and who and
/// which course in one of them (US-96).
class CollegeAiUsage extends ConsumerStatefulWidget {
  const CollegeAiUsage({super.key, required this.collegeId, this.name});
  final int collegeId;

  /// Of the college, for the Super Admin.
  final String? name;

  @override
  ConsumerState<CollegeAiUsage> createState() => _CollegeAiUsageState();
}

class _CollegeAiUsageState extends ConsumerState<CollegeAiUsage> {
  String? _month;

  String _name(BuildContext context, String month) =>
      DateFormat.yMMMM(Localizations.localeOf(context).languageCode).format(DateTime.parse(month));

  @override
  Widget build(BuildContext context) {
    final provider = _usageProvider((college: widget.collegeId, month: _month));
    return Scaffold(
      appBar: AppBar(title: Text(widget.name ?? context.tr('adminAiUsage.aiUsage2'))),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(provider),
          refresh: () => ref.refresh(provider.future),
          content: (u) => [
            if (u.usedUp || u.warning)
              Notice(
                context.tr(u.usedUp ? 'adminAiUsage.thisMonthsAiBudgetIs' : 'adminAiUsage.n80OfThisMonthsAi'),
                isError: u.usedUp,
              ),
            PageHeading(context.tr('adminAiUsage.thisMonth', {'monthLabel': _name(context, u.month)})),
            FactsCard({
              context.tr('adminAiUsage.spent'):
                  '${u.spent}\n${context.tr('adminAiUsage.ofBudget', {'percent_used': '${u.percent}'})}',
              context.tr('adminAiUsage.budget'): [
                u.budget,
                if (u.topUp case final topUp?) context.tr('adminAiUsage.includesTopUp', {'rupees': topUp}),
                if (u.held case final held?) context.tr('adminAiUsage.heldByRunningJobs', {'rupees': held}),
              ].join('\n'),
            }),
            PageHeading(context.tr('adminAiUsage.last6Months')),
            FactsCard({
              for (final h in u.history)
                _name(context, h.month): [
                  h.spent,
                  if (u.chat != null) '${context.tr('adminAiUsage.ofWhichChatbot')}: ${h.chat}',
                  '${context.tr('adminAiUsage.jobs')}: ${h.jobs}',
                ].join('\n'),
            }),
            ChoiceField<String>(
              label: context.tr('adminAiUsage.month'),
              value: u.chosen,
              options: [for (final h in u.history) (h.month, _name(context, h.month))],
              onChanged: (month) => setState(() => _month = month!.substring(0, 7)),
            ),
            if (u.unpriced > 0)
              Notice(
                context.tr('adminAiUsage.jobRanOnAModel', {'unpriced_jobs': '${u.unpriced}'}),
                isError: false,
              ),
            ..._parts(context, 'adminAiUsage.byFacultyMember', u.people),
            ..._parts(context, 'adminAiUsage.byCourse', u.courses),
            if (u.chat case final chat?) ...[
              ..._parts(context, 'adminAiUsage.chatbot', chat.courses),
              if (chat.courses.isNotEmpty)
                Text(
                  '${context.tr('adminAiUsage.chatbotTotal')}: ${chat.spent} · '
                  '${context.tr('adminAiUsage.questionsAsked')}: ${chat.questions}',
                ),
            ],
          ],
        ),
      ),
    );
  }

  List<Widget> _parts(BuildContext context, String title, List<_Part> parts) => [
    PageHeading(context.tr(title)),
    if (parts.isEmpty)
      Text(
        context.tr(
          title == 'adminAiUsage.chatbot' ? 'adminAiUsage.noChatbot' : 'adminAiUsage.noAiGeneration',
        ),
        style: mutedText(context),
      )
    else
      FactsCard({
        for (final p in parts)
          p.name: [
            p.spent,
            if (p.jobs != null) '${context.tr('adminAiUsage.jobs')}: ${p.jobs}',
            '${context.tr(p.jobs == null ? 'adminAiUsage.questionsAsked' : 'adminAiUsage.questionsStored')}: ${p.questions}',
          ].join('\n'),
      }),
  ];
}
