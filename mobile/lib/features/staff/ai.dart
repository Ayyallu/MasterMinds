import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../../core/api_client.dart';
import '../auth/session.dart';
import 'staff.dart';

/// Making questions with AI (US-88).

/// Which AI is used, for one college or the global library. The key itself
/// is never sent.
typedef AiStatus = ({String provider, String? model, bool configured, bool ownKey});

final aiStatusProvider = FutureProvider.autoDispose.family<AiStatus, int?>(
  (ref, collegeId) async => readJson(
    await ref
        .read(sessionApiProvider)
        .get('/ai/status', query: collegeId == null ? null : {'institution_id': '$collegeId'}),
    (j) => (
      provider: j['provider']! as String,
      model: j['model'] as String?,
      configured: j['configured']! as bool,
      ownKey: j['source'] == 'college',
    ),
  ),
);

/// This month's budget; it does not count for a college with its own key.
typedef MonthBudget = ({String spent, String budget, num percent, bool warning, bool usedUp, bool ownKey});

final aiBudgetProvider = FutureProvider.autoDispose.family<MonthBudget, Staff>(
  (ref, staff) async => readJson(
    await ref.read(sessionApiProvider).get('/institutions/${staff.collegeId}/ai/budget'),
    (j) => (
      spent: '₹${j['spent_inr']}',
      budget: '₹${j['effective_budget_inr']}',
      percent: j['percent_used']! as num,
      warning: j['warning']! as bool,
      usedUp: j['used_up']! as bool,
      ownKey: j['own_key'] as bool? ?? false,
    ),
  ),
);

typedef LibraryStats = ({int reused, int made, int shared});

final libraryStatsProvider = FutureProvider.autoDispose.family<LibraryStats, Staff>(
  (ref, staff) async => readJson(
    await ref.read(sessionApiProvider).get('/institutions/${staff.collegeId}/library/stats'),
    (j) => (
      reused: j['reused_from_library']! as int,
      made: j['ai_generated']! as int,
      shared: j['shared_to_library']! as int,
    ),
  ),
);

/// Approved shared questions that can be used without AI.
typedef LibraryOffer = ({int available, int alreadyUsed, List<({int id, String text})> questions});

LibraryOffer parseOffer(Object? json) => readJson(
  json,
  (j) => (
    available: j['available']! as int,
    alreadyUsed: j['already_adopted'] as int? ?? 0,
    questions: [
      for (final q in (j['questions']! as List<Object?>).cast<Map<String, Object?>>())
        (id: q['version_id']! as int, text: q['text']! as String),
    ],
  ),
);

class AiJob {
  AiJob.fromJson(Map<String, Object?> j)
    : id = j['id']! as int,
      status = j['status']! as String,
      provider = j['provider']! as String,
      model = j['model'] as String?,
      requested = j['requested_count']! as int,
      stored = j['stored_count']! as int,
      rejected = j['rejected_count']! as int,
      duplicates = j['duplicate_count']! as int,
      error = j['error'] as String?,
      done = j['done_count'] as int? ?? 0,
      ahead = j['ahead'] as int?,
      partsDone = j['parts_done'] as int? ?? 0,
      parts = j['parts_total'] as int?,
      isPartial = j['partial'] as bool? ?? false,
      isCancelling = j['cancelling'] as bool? ?? false,
      canCancel = j['can_cancel'] as bool? ?? false,
      canRetry = j['can_retry'] as bool? ?? false,
      subject = j['subject'] as String?,
      isMine = j['mine'] as bool? ?? true,
      person = j['requested_by_name'] as String?,
      at = readTime(j['created_at']),
      _breakdown = j['breakdown'] as Map<String, Object?>? ?? const {};

  final int id;
  final String status;
  final String provider;
  final String? model;
  final int requested;
  final int stored;
  final int rejected;
  final int duplicates;
  final String? error;

  /// How many questions the AI has written so far.
  final int done;

  /// Requests before this one, while it waits.
  final int? ahead;

  /// US-136: a request for whole chapters is made part by part; the
  /// questions of finished parts stay. Null for other requests.
  final int partsDone;
  final int? parts;
  final bool isPartial;
  final bool isCancelling;
  final bool canCancel;
  final bool canRetry;
  final String? subject;
  final bool isMine;

  /// Who asked.
  final String? person;
  final DateTime? at;
  final Map<String, Object?> _breakdown;

  bool get isOpen => status == 'running' || status == 'pending';

  /// The key of the text for where it is.
  String get stateText => switch (status) {
    'pending' => 'aiJobs.waiting',
    'running' => isCancelling ? 'aiJobs.cancelling' : 'aiJobs.making',
    'completed' => isPartial ? 'aiJobs.partlyReady' : 'aiJobs.ready',
    'cancelled' => 'aiJobs.cancelled',
    _ => 'aiJobs.failed',
  };

  /// How many of each `type`, `difficulty`, `bloom`, `co` or `source`.
  Map<String, int> by(String what) =>
      (_breakdown['by_$what'] as Map<String, Object?>? ?? const {}).cast<String, int>();
}
