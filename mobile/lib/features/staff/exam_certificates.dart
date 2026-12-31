import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'exams.dart';

typedef IssuedCertificate = ({
  int id,
  String number,
  String name,
  String? rollNumber,
  DateTime day,
  String status,
  String? reason,
});

final examCertificatesProvider = FutureProvider.autoDispose.family<List<IssuedCertificate>, ExamKey>(
  (ref, key) async => readJson(
    await ref.watch(sessionApiProvider).get('${examPath(key)}/certificates'),
    (j) => [
      for (final c in (j['certificates']! as List<Object?>).cast<Map<String, Object?>>())
        (
          id: c['id']! as int,
          number: c['number']! as String,
          name: c['full_name']! as String,
          rollNumber: c['register_number'] as String?,
          day: DateTime.parse(c['issued_on']! as String),
          status: c['status']! as String,
          reason: c['reason'] as String?,
        ),
    ],
  ),
);

/// The certificates of a published skill test (US-130, US-131).
class ExamCertificates extends ConsumerWidget {
  const ExamCertificates({super.key, required this.examKey, required this.canWithdraw});
  final ExamKey examKey;
  final bool canWithdraw;

  static const _status = {
    'score': 'certificates.score',
    'withdrawn': 'certificates.withdrawn',
    'account': 'certificates.account',
  };

  Future<void> _withdraw(BuildContext context, WidgetRef ref, IssuedCertificate c) async {
    final api = ref.read(sessionApiProvider);
    final provider = examCertificatesProvider(examKey);
    final sent = await askReason(
      context,
      title: tr('certificates.withdrawTitle', {'name': c.name}),
      body: tr('certificates.withdrawBody'),
      helper: tr('certificates.reasonHint'),
      confirm: tr('certificates.withdraw'),
      send: (reason) => api.post(
        '/institutions/${examKey.staff.collegeId}/certificates/${c.id}/withdraw',
        body: {'reason': reason},
      ),
    );
    if (sent == null || !context.mounted) return;
    ref.invalidate(provider);
    showMessage(context, sent.error?.message ?? tr('certificates.done'), isError: sent.error != null);
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = examCertificatesProvider(examKey);
    final language = Localizations.localeOf(context).languageCode;
    return Scaffold(
      appBar: AppBar(title: Text(context.tr('certificates.title'))),
      body: SafeArea(
        child: PageList(
          onRefresh: () async => ref.invalidate(provider),
          children: switch (ref.watch(provider)) {
            AsyncError(:final error, isLoading: false) => [
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              FilledButton(onPressed: () => ref.invalidate(provider), child: Text(context.tr('app.retry'))),
            ],
            AsyncData(value: final all) when all.isEmpty => [
              Text(context.tr('certificates.none'), style: mutedText(context)),
            ],
            AsyncData(value: final all) => [
              for (final c in all)
                InfoCard(
                  key: ValueKey(c.id),
                  title: c.name,
                  pill: StatusPill(
                    context.tr(_status[c.status] ?? 'certificates.valid'),
                    live: c.status == 'valid',
                  ),
                  menu: canWithdraw && c.status == 'valid'
                      ? MoreMenu({'certificates.withdraw': () => _withdraw(context, ref, c)})
                      : null,
                  lines: [
                    if (c.rollNumber case final number?) IconLine(Icons.badge_outlined, number),
                    IconLine(Icons.calendar_today_outlined, DateFormat.yMMMd(language).format(c.day)),
                    Text(c.number, textDirection: TextDirection.ltr),
                    if (c.reason case final reason?) Text(reason, style: mutedText(context)),
                  ],
                ),
            ],
            _ => const [PageLoading()],
          },
        ),
      ),
    );
  }
}
