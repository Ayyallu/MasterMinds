import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import '../staff/actions.dart';
import '../staff/ai_usage.dart';
import '../staff/exam_detail.dart' show FactsCard;
import '../staff/staff_lists.dart';
import 'platform.dart';

/// What AI costs on the whole platform, and the switches that limit it
/// (US-100). Amounts are shown and sent as the server writes them.

typedef _Cost = ({
  int id,
  String name,
  String code,
  num percent,
  bool above80,
  String spent,
  String budget,
  String? held,
  int jobs,
});
typedef _Usage = ({
  String spent,
  int above80,
  List<_Cost> colleges,
  ({String month, String? budget, String spent, num? percent, int jobs, int unpriced}) library,
});

String? _more(Object? inr) => (double.tryParse('$inr') ?? 0) > 0 ? '₹$inr' : null;

String _month(BuildContext context, String month) =>
    DateFormat.yMMMM(Localizations.localeOf(context).languageCode).format(DateTime.parse(month));

final _usageProvider = FutureProvider.autoDispose<_Usage>(
  (ref) async => readJson(await ref.read(sessionApiProvider).get('/admin/ai/usage'), (j) {
    final library = j['global_library']! as Map<String, Object?>;
    return (
      spent: '${j['colleges_spent_inr']}',
      above80: (j['above_80']! as List<Object?>).length,
      colleges: [
        for (final c in rowsOf(j['colleges']))
          (
            id: c['institution_id']! as int,
            name: c['name']! as String,
            code: c['code']! as String,
            percent: c['percent_used']! as num,
            above80: c['above_80']! as bool,
            spent: '${c['spent_inr']}',
            budget: '${c['effective_budget_inr']}',
            held: _more(c['reserved_inr']),
            jobs: c['job_count']! as int,
          ),
      ],
      library: (
        month: library['month']! as String,
        budget: library['budget_inr'] as String?,
        spent: '${library['spent_inr']}',
        percent: library['percent_used'] as num?,
        jobs: library['job_count']! as int,
        unpriced: library['unpriced_jobs']! as int,
      ),
    );
  }),
);

class PlatformAiUsage extends ConsumerStatefulWidget {
  const PlatformAiUsage({super.key});

  @override
  ConsumerState<PlatformAiUsage> createState() => _PlatformAiUsageState();
}

class _PlatformAiUsageState extends ConsumerState<PlatformAiUsage> with PageActions {
  @override
  void reload() => ref.invalidate(_usageProvider);

  Future<void> _setBudget(String? now) async => sent(
    await showDialog<Sent>(
      context: context,
      builder: (_) => _AmountDialog(
        title: tr('adminAiUsage.platformBudgetForTheGlobal'),
        label: tr('adminAiUsage.monthlyBudget2'),
        helper: tr('adminAiUsage.leaveEmptyForNoBudget'),
        wrong: 'adminAiUsage.enterABudgetBetween0',
        initial: now,
        optional: true,
        send: (amount) => api.put('/admin/ai/global-budget', body: {'global_monthly_budget_inr': amount}),
      ),
    ),
    done: 'adminAiUsage.platformBudgetSaved',
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('adminAiUsage.aiUsage2'))),
    body: SafeArea(
      child: LoadedList(
        state: ref.watch(_usageProvider),
        refresh: () => ref.refresh(_usageProvider.future),
        content: (u) => [
          FactsCard({
            context.tr('adminAiUsage.collegesSpendThisMonth'): '₹${u.spent}',
            context.tr('adminAiUsage.collegesAtOrAbove80'): '${u.above80}',
          }),
          PageHeading(
            context.tr('adminAiUsage.globalLibrary', {'monthLabel': _month(context, u.library.month)}),
          ),
          FactsCard({
            context.tr('adminAiUsage.spent'): [
              '₹${u.library.spent}',
              u.library.budget == null
                  ? context.tr('adminAiUsage.noPlatformBudgetSet')
                  : context.tr('adminAiUsage.of', {
                      'percent_used': '${u.library.percent}',
                      'rupees': '₹${u.library.budget}',
                    }),
            ].join('\n'),
            context.tr('adminAiUsage.jobs'): '${u.library.jobs}',
          }),
          Text(
            [
              context.tr('adminAiUsage.thePlatformBudgetCoversGlobal'),
              if (u.library.unpriced > 0)
                context.tr('adminAiUsage.globalJobSHadNo', {'unpriced_jobs': '${u.library.unpriced}'}).trim(),
            ].join(' '),
            style: mutedText(context),
          ),
          OutlinedButton(
            onPressed: () => _setBudget(u.library.budget),
            child: Text(context.tr('adminAiUsage.setPlatformBudget')),
          ),
          PageHeading(context.tr('adminAiUsage.spendPerCollegeThisMonth')),
          if (u.colleges.isEmpty) Text(context.tr('adminAiUsage.noCollegesYet'), style: mutedText(context)),
          for (final c in u.colleges)
            InfoCard(
              key: ValueKey(c.id),
              title: '${c.name} (${c.code})',
              lines: _spend(context, c),
              onTap: () => _openUsage(context, c),
            ),
        ],
      ),
    ),
  );
}

void _openUsage(BuildContext context, _Cost c) => Navigator.push(
  context,
  MaterialPageRoute<void>(
    builder: (_) => CollegeAiUsage(collegeId: c.id, name: c.name),
  ),
);

/// Spent of the budget as text and as a bar.
List<Widget> _spend(BuildContext context, _Cost c) => [
  ExcludeSemantics(
    child: LinearProgressIndicator(
      value: (c.percent / 100).clamp(0, 1).toDouble(),
      minHeight: 8,
      borderRadius: BorderRadius.circular(4),
      color: c.above80 ? Theme.of(context).colorScheme.error : null,
    ),
  ),
  Text(
    '₹${c.spent} · ${context.tr('adminAiUsage.of', {'percent_used': '${c.percent}', 'rupees': '₹${c.budget}'})}',
  ),
  if (c.held case final held?)
    Text(context.tr('adminAiUsage.heldByRunningJobs', {'rupees': held}), style: mutedText(context)),
  Text('${context.tr('adminAiUsage.jobs')}: ${c.jobs}', style: mutedText(context)),
];

typedef _Budget = ({_Cost cost, String monthly, bool isDefault, String? topUp, String month});
typedef _Budgets = ({String standard, String provider, String model, bool priced, List<_Budget> colleges});
typedef _Price = ({int id, String provider, String model, String input, String output});

final _budgetsProvider = FutureProvider.autoDispose<_Budgets>(
  (ref) async => readJson(
    await ref.read(sessionApiProvider).get('/admin/ai/budgets'),
    (j) => (
      standard: '${j['default_college_budget_inr']}',
      provider: '${j['active_provider']}',
      model: '${j['active_model']}',
      priced: j['active_model_priced']! as bool,
      colleges: [
        for (final c in rowsOf(j['colleges']))
          (
            cost: _cost(c),
            monthly: '${c['monthly_budget_inr']}',
            isDefault: c['uses_default']! as bool,
            topUp: _more(c['topup_inr']),
            month: c['month']! as String,
          ),
      ],
    ),
  ),
);

/// The list of budgets has no percentage; it counts what running jobs hold.
_Cost _cost(Map<String, Object?> c) {
  double amount(String field) => double.tryParse('${c[field]}') ?? 0;
  final used = amount('spent_inr') + amount('reserved_inr');
  final budget = amount('effective_budget_inr');
  final percent = budget > 0
      ? (used / budget * 100).round()
      : used > 0
      ? 100
      : 0;
  return (
    id: c['institution_id']! as int,
    name: c['name']! as String,
    code: c['code']! as String,
    percent: percent,
    above80: percent >= 80,
    spent: '${c['spent_inr']}',
    budget: '${c['effective_budget_inr']}',
    held: _more(c['reserved_inr']),
    jobs: c['job_count']! as int,
  );
}

final _pricesProvider = FutureProvider.autoDispose<List<_Price>>(
  (ref) async => readJsonList(
    await ref.read(sessionApiProvider).get('/admin/ai/prices'),
    (j) => (
      id: j['id']! as int,
      provider: j['provider']! as String,
      model: j['model']! as String,
      input: '${j['input_inr_per_million']}',
      output: '${j['output_inr_per_million']}',
    ),
  ),
);

class AiBudgets extends ConsumerStatefulWidget {
  const AiBudgets({super.key});

  @override
  ConsumerState<AiBudgets> createState() => _AiBudgetsState();
}

class _AiBudgetsState extends ConsumerState<AiBudgets> with PageActions {
  @override
  void reload() => ref
    ..invalidate(_budgetsProvider)
    ..invalidate(_pricesProvider)
    ..invalidate(platformBoardProvider);

  Future<void> _dialog(Widget dialog, String done) async => sent(
    await showDialog<Sent>(context: context, builder: (_) => dialog),
    done: done,
  );

  Future<void> _default(String now) => _dialog(
    _AmountDialog(
      title: tr('adminAiBudgets.defaultBudgetForNewColleges'),
      label: tr('adminAiBudgets.monthlyBudget2'),
      wrong: 'adminAiBudgets.enterABudgetBetween0',
      initial: now,
      send: (amount) => api.put('/admin/ai/default-budget', body: {'default_college_budget_inr': amount}),
    ),
    'adminAiBudgets.defaultBudgetSaved',
  );

  Future<void> _edit(_Budget b) => _dialog(
    _AmountDialog(
      title: tr('adminAiBudgets.aiBudgetFor', {'name': b.cost.name}),
      label: tr('adminAiBudgets.monthlyBudget2'),
      helper: tr('adminAiBudgets.theNewBudgetAppliesFrom'),
      wrong: 'adminAiBudgets.enterABudgetBetween0',
      initial: b.monthly,
      send: (amount) => api.put('/admin/ai/budgets/${b.cost.id}', body: {'monthly_budget_inr': amount}),
    ),
    'app.saved',
  );

  Future<void> _topUp(_Budget b) => _dialog(
    _TopUpDialog(
      budget: b,
      send: (amount, reason) =>
          api.post('/admin/ai/budgets/${b.cost.id}/topups', body: {'amount_inr': amount, 'reason': reason}),
    ),
    'app.saved',
  );

  Future<void> _price(_Price? price, {_Budgets? active}) => _dialog(
    _PriceDialog(
      price: price,
      provider: price?.provider ?? active?.provider,
      model: price?.model ?? active?.model,
      send: (body) => price == null
          ? api.post('/admin/ai/prices', body: body)
          : api.put('/admin/ai/prices/${price.id}', body: body),
    ),
    'adminAiBudgets.priceSaved',
  );

  Future<void> _remove(_Price p) async {
    if (await askFirst(
      context,
      title: tr('adminAiBudgets.removePrice'),
      body: tr('adminAiBudgets.jobsOnCannotBeUsed', {'v': p.model}),
      confirm: tr('adminAiBudgets.remove'),
    )) {
      await act('price${p.id}', () => api.delete('/admin/ai/prices/${p.id}'), done: 'app.saved');
    }
  }

  @override
  Widget build(BuildContext context) {
    final prices = ref.watch(_pricesProvider);
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('adminAiBudgets.aiBudgets'))),
      body: SafeArea(
        child: LoadedList(
          state: ref.watch(_budgetsProvider),
          refresh: () {
            ref.invalidate(_pricesProvider);
            return ref.refresh(_budgetsProvider.future);
          },
          content: (b) => [
            if (!b.priced)
              Notice(
                '${context.tr('adminAiBudgets.theActiveModel')} ${b.provider} / ${b.model} '
                '${context.tr('adminAiBudgets.hasNoPriceSoColleges')}',
              ),
            InfoCard(
              title: context.tr('adminAiBudgets.defaultBudgetForNewColleges'),
              strong: context.tr('adminAiBudgets.aMonth', {'rupees': '₹${b.standard}'}),
              lines: [Text(context.tr('adminAiBudgets.changingItDoesNotChange'), style: mutedText(context))],
              action: OutlinedButton(
                onPressed: () => _default(b.standard),
                child: Text(context.tr('adminAiBudgets.changeDefault')),
              ),
            ),
            PageHeading(context.tr('adminAiBudgets.modelPrices')),
            if (prices.error case final error? when !prices.isLoading)
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
            if (prices.value case final prices?) ...[
              if (prices.isEmpty)
                Text(context.tr('adminAiBudgets.addTheRupeePricePer'), style: mutedText(context)),
              for (final p in prices)
                InfoCard(
                  key: ValueKey('price${p.id}'),
                  title: p.model,
                  menu: MoreMenu({
                    'adminAiBudgets.edit': () => _price(p),
                    'adminAiBudgets.remove': () => _remove(p),
                  }, enabled: busy == null),
                  lines: [
                    Text(p.provider, style: mutedText(context)),
                    Text('${context.tr('adminAiBudgets.inputPerMillionTokens')}: ${p.input}'),
                    Text('${context.tr('adminAiBudgets.outputPerMillionTokens')}: ${p.output}'),
                  ],
                ),
              OutlinedButton.icon(
                icon: const Icon(Icons.add),
                onPressed: () => _price(null, active: b.priced ? null : b),
                label: Text(context.tr('adminAiBudgets.addPrice')),
              ),
            ],
            PageHeading(context.tr('adminAiBudgets.collegeBudgets')),
            if (b.colleges.isEmpty)
              Text(context.tr('adminAiBudgets.noCollegesYet'), style: mutedText(context))
            else
              Text(context.tr('adminAiBudgets.spendIsForTheCurrent'), style: mutedText(context)),
            for (final c in b.colleges)
              InfoCard(
                key: ValueKey(c.cost.id),
                title: '${c.cost.name} (${c.cost.code})',
                menu: MoreMenu({
                  'adminAiBudgets.editBudget': () => _edit(c),
                  'adminAiBudgets.addTopUp': () => _topUp(c),
                  'adminAiUsage.viewUsage': () async => _openUsage(context, c.cost),
                }, enabled: busy == null),
                lines: [
                  Text(
                    [
                      context.tr('adminAiBudgets.aMonth', {'rupees': '₹${c.monthly}'}),
                      if (c.isDefault) context.tr('adminAiBudgets.default'),
                      if (c.topUp case final topUp?)
                        context.tr('adminAiBudgets.topUpThisMonth', {'rupees': topUp}),
                    ].join(' '),
                  ),
                  ..._spend(context, c.cost),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

/// [typed] as the server takes it, or null when it is not an amount from 0
/// to [max] with up to [places] decimals.
String? _amount(String typed, {required int max, int places = 2}) {
  final text = typed.replaceAll(',', '').trim();
  final isAmount = RegExp('^\\d+(\\.\\d{1,$places})?\$').hasMatch(text);
  return isAmount && double.parse(text) <= max ? text : null;
}

const _maxBudget = 10000000;

class _AmountDialog extends StatefulWidget {
  const _AmountDialog({
    required this.title,
    required this.label,
    required this.wrong,
    required this.initial,
    required this.send,
    this.helper,
    this.optional = false,
  });
  final String title;
  final String label;

  /// The text for an amount that is not one.
  final String wrong;
  final String? initial;
  final Future<void> Function(String? amount) send;
  final String? helper;
  final bool optional;

  @override
  State<_AmountDialog> createState() => _AmountDialogState();
}

class _AmountDialogState extends State<_AmountDialog> {
  late final _typed = TextEditingController(text: widget.initial);

  bool get _none => widget.optional && _typed.text.trim().isEmpty;

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.title,
    confirm: context.tr('adminAiBudgets.save'),
    check: () => _none || _amount(_typed.text, max: _maxBudget) != null ? null : tr(widget.wrong),
    send: () => widget.send(_none ? null : _amount(_typed.text, max: _maxBudget)),
    children: [NumberField(label: widget.label, controller: _typed, helper: widget.helper, decimal: true)],
  );
}

class _TopUpDialog extends StatefulWidget {
  const _TopUpDialog({required this.budget, required this.send});
  final _Budget budget;
  final Future<void> Function(String amount, String reason) send;

  @override
  State<_TopUpDialog> createState() => _TopUpDialogState();
}

class _TopUpDialogState extends State<_TopUpDialog> {
  final _typed = TextEditingController();
  final _reason = TextEditingController();

  @override
  void dispose() {
    _typed.dispose();
    _reason.dispose();
    super.dispose();
  }

  String? _check() {
    final amount = _amount(_typed.text, max: _maxBudget);
    if (amount == null || double.parse(amount) == 0) return tr('adminAiBudgets.enterATopUpBetween');
    return _reason.text.trim().length < 3 ? tr('app.reasonRequired') : null;
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr('adminAiBudgets.topUpFor', {'name': widget.budget.cost.name}),
    confirm: context.tr('adminAiBudgets.addTopUp'),
    check: _check,
    send: () => widget.send(_amount(_typed.text, max: _maxBudget)!, _reason.text.trim()),
    children: [
      Text(
        context.tr('adminAiBudgets.addsToTheBudgetFor', {
          'monthLabel': _month(context, widget.budget.month),
          'rupees': '₹${widget.budget.cost.budget}',
          'rupees2': '₹${widget.budget.cost.spent}',
        }),
      ),
      NumberField(label: context.tr('adminAiBudgets.topUpAmount'), controller: _typed, decimal: true),
      TextField(
        controller: _reason,
        maxLength: 500,
        minLines: 2,
        maxLines: 4,
        decoration: InputDecoration(labelText: context.tr('adminAiBudgets.reason')),
      ),
    ],
  );
}

class _PriceDialog extends StatefulWidget {
  const _PriceDialog({required this.price, this.provider, this.model, required this.send});
  final _Price? price;
  final String? provider;
  final String? model;
  final Future<void> Function(Map<String, Object?>) send;

  @override
  State<_PriceDialog> createState() => _PriceDialogState();
}

class _PriceDialogState extends State<_PriceDialog> {
  late final _provider = TextEditingController(text: widget.provider);
  late final _model = TextEditingController(text: widget.model);
  late final _input = TextEditingController(text: widget.price?.input);
  late final _output = TextEditingController(text: widget.price?.output);

  @override
  void dispose() {
    for (final c in [_provider, _model, _input, _output]) {
      c.dispose();
    }
    super.dispose();
  }

  String? _priceOf(TextEditingController typed) => _amount(typed.text, max: 1000000, places: 4);

  String? _check() {
    if (_provider.text.trim().isEmpty) return tr('adminAiBudgets.enterTheProvider');
    if (_model.text.trim().isEmpty) return tr('adminAiBudgets.enterTheModelName');
    return _priceOf(_input) == null || _priceOf(_output) == null
        ? tr('adminAiBudgets.enterAPriceBetween0')
        : null;
  }

  @override
  Widget build(BuildContext context) => FormDialog(
    title: context.tr(
      widget.price == null ? 'adminAiBudgets.addModelPrice' : 'adminAiBudgets.editModelPrice',
    ),
    confirm: context.tr('adminAiBudgets.save'),
    keepOnConflict: true, // this model has a price already
    check: _check,
    send: () => widget.send({
      'provider': _provider.text.trim(),
      'model': _model.text.trim(),
      'input_inr_per_million': _priceOf(_input),
      'output_inr_per_million': _priceOf(_output),
    }),
    children: [
      TextField(
        controller: _provider,
        maxLength: 32,
        autocorrect: false,
        decoration: InputDecoration(
          labelText: context.tr('adminAiBudgets.provider'),
          helperText: context.tr('adminAiBudgets.forExampleNvidia'),
          counterText: '',
        ),
      ),
      TextField(
        controller: _model,
        maxLength: 128,
        autocorrect: false,
        decoration: InputDecoration(labelText: context.tr('adminAiBudgets.model'), counterText: ''),
      ),
      NumberField(
        label: context.tr('adminAiBudgets.inputPerMillionTokens'),
        controller: _input,
        decimal: true,
      ),
      NumberField(
        label: context.tr('adminAiBudgets.outputPerMillionTokens'),
        controller: _output,
        decimal: true,
      ),
    ],
  );
}

typedef _ChatCollege = ({int id, String name, String code, bool allowed, bool forStudents, int documents});

final _chatProvider = FutureProvider.autoDispose<({bool serverOn, List<_ChatCollege> colleges})>(
  (ref) async => readJson(
    await ref.read(sessionApiProvider).get('/admin/chat/colleges'),
    (j) => (
      serverOn: j['server_on']! as bool,
      colleges: [
        for (final c in rowsOf(j['colleges']))
          (
            id: c['institution_id']! as int,
            name: c['name']! as String,
            code: c['code']! as String,
            allowed: c['allowed']! as bool,
            forStudents: c['on_for_students']! as bool,
            documents: c['documents']! as int,
          ),
      ],
    ),
  ),
);

/// Makes the chatbot available to a college; its College Admin then turns it
/// on for students.
class ChatbotColleges extends ConsumerStatefulWidget {
  const ChatbotColleges({super.key});

  @override
  ConsumerState<ChatbotColleges> createState() => _ChatbotCollegesState();
}

class _ChatbotCollegesState extends ConsumerState<ChatbotColleges> with PageActions {
  @override
  void reload() => ref.invalidate(_chatProvider);

  Future<void> _set(_ChatCollege c, bool on) =>
      act(c.id, () => api.put('/admin/chat/colleges/${c.id}', body: {'allowed': on}), done: 'app.saved');

  String _students(BuildContext context, _ChatCollege c) => context.tr(
    !c.allowed
        ? 'chatbot.off'
        : c.forStudents
        ? 'chatbot.on'
        : 'chatbot.waitingForAdmin',
  );

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('chatbot.title'))),
    body: SafeArea(
      child: LoadedList(
        state: ref.watch(_chatProvider),
        refresh: () => ref.refresh(_chatProvider.future),
        content: (s) => [
          if (!s.serverOn) Notice(context.tr('chatbot.serverOff')),
          Notice(context.tr('chatbot.testFirst'), isError: false),
          if (s.colleges.isEmpty) Text(context.tr('chatbot.noColleges'), style: mutedText(context)),
          for (final c in s.colleges)
            Card(
              key: ValueKey(c.id),
              child: SwitchListTile(
                title: Text('${c.name} (${c.code})'),
                subtitle: Text(
                  '${context.tr('chatbot.forStudents')}: ${_students(context, c)}\n'
                  '${context.tr('chatbot.documents')}: ${c.documents}',
                ),
                value: c.allowed,
                onChanged: busy == null ? (on) => _set(c, on) : null,
              ),
            ),
        ],
      ),
    ),
  );
}
