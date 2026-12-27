import 'dart:convert';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';
import 'package:timezone/timezone.dart' as tz;

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/format.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exports.dart';
import 'staff.dart';
import 'staff_lists.dart';

typedef _Event = ({
  int id,
  DateTime at,
  String zone,
  String action,
  String who,
  String? college,
  String? target,
  String? reason,
  String details,
});
typedef _Page = ({List<_Event> events, int total, int pageSize, String zone});
typedef _Key = ({String path, String query});

/// "Score corrected" for `score.corrected`. The server's words stay English,
/// as on the website.
String actionText(String type) {
  final text = type.replaceAll(RegExp('[._]'), ' ').trim();
  return text.isEmpty ? type : text[0].toUpperCase() + text.substring(1);
}

String _details(Object? detail) => detail is! Map<String, Object?>
    ? ''
    : [
        for (final MapEntry(:key, :value) in detail.entries)
          if (key != 'reason')
            '${key.replaceAll('_', ' ')}: ${value is Map || value is List ? jsonEncode(value) : value}',
      ].join(' · ');

final _eventsProvider = FutureProvider.autoDispose.family<_Page, _Key>(
  (ref, key) async => readJson(
    await ref.read(sessionApiProvider).get(key.path, query: Uri.splitQueryString(key.query)),
    (j) => (
      total: j['total']! as int,
      pageSize: j['page_size']! as int,
      zone: j['time_zone']! as String,
      events: [
        for (final e in (j['items']! as List<Object?>).cast<Map<String, Object?>>())
          (
            id: e['id']! as int,
            at: readTime(e['created_at'])!,
            zone: e['time_zone']! as String,
            action: e['event_type']! as String,
            who: e['actor_user_id'] == null
                ? tr('adminAudit.system')
                : e['actor_name'] as String? ??
                      tr('adminAudit.user', {'actor_user_id': '${e['actor_user_id']}'}),
            college: e['institution_name'] as String?,
            target: e['target'] as String?,
            reason: e['reason'] as String?,
            details: _details(e['detail']),
          ),
      ],
    ),
  ),
);

final _filtersProvider = FutureProvider.autoDispose
    .family<({List<String> actions, List<(int, String)> people}), _Key>(
      (ref, key) async => readJson(
        await ref.read(sessionApiProvider).get('${key.path}/filters', query: Uri.splitQueryString(key.query)),
        (j) => (
          actions: (j['actions']! as List<Object?>).cast<String>(),
          people: [
            for (final p in (j['actors']! as List<Object?>).cast<Map<String, Object?>>())
              (p['id']! as int, p['full_name']! as String),
          ],
        ),
      ),
    );

/// Who did what and when, in a college (US-96) or on the whole platform
/// (US-100). [colleges] are the choices of the Super Admin.
class AuditLog extends ConsumerStatefulWidget {
  const AuditLog({super.key, required this.path, this.colleges});
  final String path;
  final List<(int, String)>? colleges;

  @override
  ConsumerState<AuditLog> createState() => _AuditLogState();
}

class _AuditLogState extends ConsumerState<AuditLog> {
  int? _college;
  String? _action;
  int? _person;
  DateTime? _from;
  DateTime? _to;
  int _days = 30;
  String _zone = 'UTC';
  int _page = 1;

  /// A choice of its own dates instead of the last days.
  static const _own = -1;

  Map<String, String> get _query {
    final day = DateFormat('yyyy-MM-dd');
    final place = knownZones[_zone];
    final today = place == null ? DateTime.now().toUtc() : tz.TZDateTime.now(place);
    return {
      if (_college != null) 'institution_id': '$_college',
      'action': ?_action,
      if (_person != null) 'actor_user_id': '$_person',
      if (_days > 0) 'date_from': day.format(DateTime(today.year, today.month, today.day - _days + 1)),
      if (_days == _own && _from != null) 'date_from': day.format(_from!),
      if (_days == _own && _to != null) 'date_to': day.format(_to!),
    };
  }

  void _set(void Function() change) => setState(() {
    change();
    _page = 1;
  });

  Future<void> _pickDays() async {
    final now = DateTime.now();
    final days = await showDateRangePicker(
      context: context,
      firstDate: DateTime(now.year - 1),
      lastDate: now.add(const Duration(days: 1)),
    );
    if (days == null || !mounted) return;
    _set(() {
      _days = _own;
      _from = days.start;
      _to = days.end;
    });
  }

  @override
  Widget build(BuildContext context) {
    final provider = _eventsProvider((
      path: widget.path,
      query: Uri(queryParameters: {..._query, 'page': '$_page'}).query,
    ));
    ref.listen(provider, (_, next) {
      final zone = next.value?.zone;
      if (zone != null && zone != _zone) setState(() => _zone = zone);
    });
    final state = ref.watch(provider);
    final page = state.value;
    final pages = page == null || page.total == 0 ? 1 : (page.total / page.pageSize).ceil();
    return Scaffold(
      appBar: AppBar(
        title: Text(context.tr('adminAudit.auditLog')),
        actions: [
          Builder(
            builder: (context) => IconButton(
              tooltip: context.tr('adminAudit.exportCsv'),
              icon: const Icon(Icons.share_outlined),
              onPressed: () =>
                  shareFile(context, ref, path: '${widget.path}.csv', query: _query, name: 'audit-log.csv'),
            ),
          ),
        ],
      ),
      body: SafeArea(
        child: LoadedList(
          state: state,
          refresh: () => ref.refresh(provider.future),
          header: [
            Text(
              context.tr(
                widget.colleges == null
                    ? 'adminAudit.whoDidWhatInYour'
                    : 'adminAudit.everyRecordedActionAcrossThe',
              ),
              style: mutedText(context),
            ),
            ..._filters(context),
          ],
          content: (p) => [
            Text(context.tr('adminAudit.event', {'total': '${p.total}'}), style: mutedText(context)),
            if (p.events.isEmpty) ...[
              Text(context.tr('adminAudit.noEventsMatch')),
              Text(context.tr('adminAudit.tryAWiderDateRange'), style: mutedText(context)),
            ],
            for (final e in p.events)
              InfoCard(
                key: ValueKey(e.id),
                title: actionText(e.action),
                lines: [
                  IconLine(Icons.schedule, showTimeInZone(context, e.at, e.zone)),
                  IconLine(Icons.person_outline, e.who),
                  if (widget.colleges != null)
                    IconLine(Icons.account_balance_outlined, e.college ?? context.tr('adminAudit.platform')),
                  if (e.target case final target?) Text(target, style: mutedText(context)),
                  if (e.reason case final reason?) Text(reason),
                  if (e.details.isNotEmpty) Text(e.details, style: mutedText(context)),
                ],
              ),
            if (pages > 1) PageButtons(page: _page, pages: pages, onPage: (n) => setState(() => _page = n)),
          ],
        ),
      ),
    );
  }

  List<Widget> _filters(BuildContext context) {
    final choices = ref
        .watch(
          _filtersProvider((path: widget.path, query: _college == null ? '' : 'institution_id=$_college')),
        )
        .value;
    final groups = {for (final a in choices?.actions ?? const <String>[]) '${a.split('.').first}.'};
    final language = Localizations.localeOf(context).languageCode;
    return [
      if (widget.colleges case final colleges?)
        ChoiceField<int>(
          label: context.tr('adminAudit.institution'),
          value: _college,
          options: colleges,
          none: context.tr('adminAudit.allInstitutions'),
          onChanged: (id) => _set(() {
            _college = id;
            _action = null;
            _person = null;
          }),
        ),
      ChoiceField<String>(
        label: context.tr('adminAudit.action'),
        value: _action,
        options: [
          for (final g in groups.toList()..sort())
            (g, context.tr('adminAudit.allEvents', {'v': actionText(g).toLowerCase()})),
          for (final a in choices?.actions ?? const <String>[]) (a, actionText(a)),
        ],
        none: context.tr('adminAudit.allActions'),
        onChanged: (a) => _set(() => _action = a),
      ),
      ChoiceField<int>(
        label: context.tr('adminAudit.by'),
        value: _person,
        options: choices?.people ?? const [],
        none: context.tr('adminAudit.anyone'),
        onChanged: (id) => _set(() => _person = id),
      ),
      Wrap(
        spacing: 8,
        runSpacing: 4,
        children: [
          for (final (days, text) in const [
            (0, 'adminAudit.anyTime'),
            (1, 'adminAudit.today'),
            (7, 'adminAudit.last7Days'),
            (30, 'adminAudit.last30Days'),
          ])
            ChoiceChip(
              label: Text(context.tr(text)),
              selected: _days == days,
              onSelected: (_) => _set(() => _days = days),
            ),
          ChoiceChip(
            label: Text(
              _days == _own && _from != null && _to != null
                  ? '${DateFormat.MMMd(language).format(_from!)} - ${DateFormat.MMMd(language).format(_to!)}'
                  : context.tr('adminAudit.customRange'),
            ),
            selected: _days == _own,
            onSelected: (_) => _pickDays(),
          ),
        ],
      ),
    ];
  }
}
