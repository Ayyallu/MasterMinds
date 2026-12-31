import 'dart:async';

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
import 'ai.dart';
import 'labels.dart';
import 'questions.dart';
import 'staff.dart';
import 'staff_lists.dart';

/// Requests for AI questions, newest first, below `/institutions/{id}` or
/// `/global`.
final aiJobsProvider = FutureProvider.autoDispose.family<List<AiJob>, String>(
  (ref, path) async => readJsonList(await ref.read(sessionApiProvider).get('$path/ai/jobs'), AiJob.fromJson),
);

/// How far the requests are (US-119), with cancel and try again (US-120).
/// The list is loaded every 5 seconds while one is waiting or running.
class AiJobs extends ConsumerStatefulWidget {
  const AiJobs({super.key, required this.staff});

  /// Null shows the requests for the global library.
  final Staff? staff;

  @override
  ConsumerState<AiJobs> createState() => _AiJobsState();
}

class _AiJobsState extends ConsumerState<AiJobs> with PageActions {
  Timer? _timer;
  int _open = 0;
  late final AppLifecycleListener _lifecycle;

  String get _path => widget.staff == null ? '/global' : '/institutions/${widget.staff!.collegeId}';

  @override
  void initState() {
    super.initState();
    _lifecycle = AppLifecycleListener(onResume: reload);
    _timer = Timer.periodic(const Duration(seconds: 5), (_) {
      final inView = WidgetsBinding.instance.lifecycleState != AppLifecycleState.paused;
      final state = ref.read(aiJobsProvider(_path));
      final waits = state.value?.any((j) => j.isOpen) ?? false;
      if (inView && !state.isLoading && (waits || state.hasError)) reload();
    });
  }

  @override
  void dispose() {
    _timer?.cancel();
    _lifecycle.dispose();
    super.dispose();
  }

  @override
  void reload() => ref.invalidate(aiJobsProvider(_path));

  /// What a finished request changes elsewhere.
  void _loaded(List<AiJob> jobs) {
    final open = jobs.where((j) => j.isOpen).length;
    if (open < _open) {
      ref.invalidate(questionsProvider);
      if (widget.staff case final staff?) {
        ref
          ..invalidate(aiBudgetProvider(staff))
          ..invalidate(libraryStatsProvider(staff))
          ..invalidate(dashboardProvider(staff));
      }
    }
    _open = open;
  }

  Future<void> _cancel(AiJob job) async {
    final yes = await askFirst(
      context,
      title: tr('aiJobs.cancelTitle'),
      body: tr(
        job.parts != null
            ? 'chapterAi.cancel'
            : job.status == 'running'
            ? 'aiJobs.cancelRunning'
            : 'aiJobs.cancelWaiting',
      ),
      confirm: tr('aiJobs.cancelConfirm'),
    );
    if (yes && mounted) await act(job.id, () => api.post('$_path/ai/jobs/${job.id}/cancel'));
  }

  @override
  Widget build(BuildContext context) {
    final provider = aiJobsProvider(_path);
    ref.listen(provider, (_, state) {
      if (state.value case final jobs? when !state.isLoading) _loaded(jobs);
    });
    final state = ref.watch(provider);
    return ListPage<AiJob>(
      title: context.tr('aiJobs.title'),
      state: state,
      refresh: () => ref.refresh(provider.future),
      website: widget.staff == null ? '/admin/global' : '/admin/ai',
      empty: context.tr('aiJobs.none'),
      row: (job) => _card(context, job, isFirst: job.id == state.value?.firstOrNull?.id),
    );
  }

  Widget _card(BuildContext context, AiJob job, {required bool isFirst}) {
    final done = job.done.clamp(0, job.requested);
    final staff = widget.staff;
    return InfoCard(
      key: ValueKey(job.id),
      title:
          '${job.subject ?? context.tr('aiJobs.general')} · ${context.tr('aiJobs.questions', {'n': '${job.requested}'})}',
      pill: StatusPill(context.tr(job.stateText), live: job.status == 'running' && !job.isCancelling),
      lines: [
        Text(
          joinParts(context, [
            if (job.at case final at?) showTime(context, at),
            if (!job.isMine) ?job.person,
            ?switch (job.status) {
              'pending' =>
                (job.ahead ?? 0) == 0
                    ? context.tr('aiJobs.next')
                    : context.tr('aiJobs.ahead', {'n': '${job.ahead}'}),
              'running' => context.tr('aiJobs.progress', {'done': '$done', 'total': '${job.requested}'}),
              _ when job.status == 'completed' || job.stored > 0 => context.tr('aiJobs.stored', {
                'stored': '${job.stored}',
                'total': '${job.requested}',
              }),
              _ => null,
            },
            if (job.parts case final parts? when job.status != 'pending')
              context.tr('chapterAi.parts', {'done': '${job.partsDone}', 'total': '$parts'}),
          ]),
          style: mutedText(context),
        ),
        if (job.status == 'running')
          ExcludeSemantics(
            child: LinearProgressIndicator(
              value: job.requested == 0 ? 0 : done / job.requested,
              minHeight: 8,
              borderRadius: BorderRadius.circular(4),
            ),
          ),
        if (job.error case final error?) Notice(error, isError: job.status != 'completed'),
        if (job.status == 'completed')
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            childrenPadding: const EdgeInsets.only(bottom: 8),
            shape: const Border(),
            expandedCrossAxisAlignment: CrossAxisAlignment.start,
            initiallyExpanded: isFirst,
            title: Text(context.tr('aiJobs.details')),
            children: _details(context, job),
          ),
      ],
      action: job.stored == 0 && !job.canCancel && !job.canRetry
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                if (job.stored > 0)
                  FilledButton(
                    onPressed: () => staff == null
                        // The library is the page below these two.
                        ? (Navigator.of(context)
                            ..pop()
                            ..pop())
                        : context.go('/staff/questions?job=${job.id}'),
                    child: Text(context.tr('aiGenerate.reviewNewCandidates')),
                  ),
                if (job.canCancel)
                  OutlinedButton(
                    onPressed: busy == null ? () => _cancel(job) : null,
                    child: Text(context.tr('aiJobs.cancel')),
                  ),
                if (job.canRetry)
                  OutlinedButton(
                    onPressed: busy == null
                        ? () => act(
                            job.id,
                            () => api.post('$_path/ai/jobs/${job.id}/retry'),
                            done: 'aiJobs.inQueue',
                          )
                        : null,
                    child: Text(context.tr(job.stored > 0 ? 'chapterAi.rest' : 'aiJobs.retry')),
                  ),
              ],
            ),
    );
  }

  List<Widget> _details(BuildContext context, AiJob job) {
    String list(Map<String, int> by, [String? Function(String)? word]) => [
      for (final MapEntry(:key, :value) in by.entries)
        if (value > 0) '$value ${word?.call(key) ?? key}',
    ].join(', ');
    final types = job.by('type');
    final levels = job.by('difficulty');
    final outcomes = job.by('co');
    final bloom = job.by('bloom');
    final sources = job.by('source');
    return [
      if (types.length > 1 || levels.length > 1)
        Text(
          context.tr('aiGenerate.byTypeByDifficulty', {
            'v': list(types, (t) => typeText(context, t)),
            'v2': list(levels, (d) => difficultyText(context, d)),
          }),
        ),
      if (outcomes.isNotEmpty) Text('${context.tr('aiGenerate.courseOutcomes')}: ${list(outcomes)}'),
      if (bloom.isNotEmpty)
        Text(context.tr('aiGenerate.byBloomsLevel', {'v': list(bloom, (b) => bloomText(context, b))})),
      if (sources.isNotEmpty) Text(context.tr('aiGenerate.bySyllabusSection', {'v': list(sources)})),
      Text('${context.tr('aiGenerate.duplicates')}: ${job.duplicates}'),
      Text('${context.tr('aiGenerate.rejected')}: ${job.rejected}'),
      Text(
        joinParts(context, ['${context.tr('aiGenerate.provider')} ${job.provider}', ?job.model]),
        style: mutedText(context),
      ),
    ];
  }
}
