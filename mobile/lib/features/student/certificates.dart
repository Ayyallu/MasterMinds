import 'package:flutter/foundation.dart' show Uint8List;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:intl/intl.dart' show DateFormat;
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/session.dart';
import 'certificate_pdf.dart';
import 'exam.dart';

/// A certificate of the student (US-130). [valid] is null when it is not
/// valid any more; the server then leaves its number out.
typedef Certificate = ({
  int id,
  String skill,
  String exam,
  String status,
  String? reason,
  ValidCertificate? valid,
});

Certificate readCertificate(Map<String, Object?> j) => (
  id: j['id']! as int,
  skill: j['skill']! as String,
  exam: j['exam_title']! as String,
  status: j['status']! as String,
  reason: j['reason'] as String?,
  valid: j['status'] != 'valid'
      ? null
      : (
          name: j['name']! as String,
          skill: j['skill']! as String,
          college: j['college']! as String,
          collegeId: j['institution_id']! as int,
          hasLogo: j['has_logo']! as bool,
          day: DateTime.parse(j['issued_on']! as String),
          number: j['number']! as String,
          address: j['check_url']! as String,
        ),
);

/// Loaded each time and not kept on the phone: a certificate can end.
final certificatesProvider = FutureProvider.autoDispose.family<List<Certificate>, Student>(
  (ref, student) async => readJson(
    await ref
        .watch(sessionApiProvider)
        .get('/student/certificates', query: {'institution_id': '${student.collegeId}'}),
    (j) => [
      for (final c in (j['certificates']! as List<Object?>).cast<Map<String, Object?>>()) readCertificate(c),
    ],
  ),
);

/// Every certificate in the open college, the newest first.
class MyCertificates extends ConsumerWidget {
  const MyCertificates({super.key, required this.student});
  final Student student;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final provider = certificatesProvider(student);
    final state = ref.watch(provider);
    Future<void> again() async {
      try {
        final _ = await ref.refresh(provider.future);
      } on ApiException {
        /* shown below */
      }
    }

    return Scaffold(
      appBar: AppBar(title: Text(context.tr('certificate.title'))),
      body: SafeArea(
        child: PageList(
          onRefresh: again,
          children: switch (state) {
            AsyncError(:final error, isLoading: false) => [
              Notice(error is ApiException ? error.message : context.tr('app.serverError')),
              FilledButton(onPressed: again, child: Text(context.tr('app.retry'))),
            ],
            AsyncData(value: final certificates) when certificates.isEmpty => [
              InfoCard(
                title: context.tr('certificate.none'),
                icon: Icons.workspace_premium_outlined,
                lines: [Text(context.tr('certificate.noneBody'), style: mutedText(context))],
              ),
            ],
            AsyncData(value: final certificates) => [
              Text(context.tr('certificate.subtitle'), style: mutedText(context)),
              for (final c in certificates) CertificateCard(c, key: ValueKey(c.id), title: c.skill),
            ],
            _ => const [PageLoading()],
          },
        ),
      ),
    );
  }
}

/// One certificate, with the PDF for the phone's share menu.
class CertificateCard extends ConsumerStatefulWidget {
  const CertificateCard(this.certificate, {super.key, required this.title, this.lines = const []});
  final Certificate certificate;
  final String title;
  final List<Widget> lines;

  @override
  ConsumerState<CertificateCard> createState() => _CertificateCardState();
}

class _CertificateCardState extends ConsumerState<CertificateCard> {
  bool _busy = false;

  Future<void> _share(ValidCertificate c) async {
    setState(() => _busy = true);
    final screen = Offset.zero & MediaQuery.sizeOf(context);
    final (locale, direction) = (Localizations.localeOf(context), Directionality.of(context));
    final files = ref.read(phoneFilesProvider);
    var done = false;
    try {
      Uint8List? logo;
      if (c.hasLogo) {
        try {
          logo = await ref.read(sessionApiProvider).download('/institutions/${c.collegeId}/logo');
        } on ApiException {
          /* a certificate without the logo is still one */
        }
      }
      final pdf = await certificatePdf(c, logo, locale, direction);
      await files.share(
        'certificate-${c.number}.pdf',
        'application/pdf',
        pdf,
        from: Rect.fromCenter(center: screen.center, width: 1, height: 1),
      );
      done = true;
    } on Exception {
      /* said below */
    }
    if (!mounted) return;
    setState(() => _busy = false);
    if (!done) showMessage(context, context.tr('certificate.failed'), isError: true);
  }

  @override
  Widget build(BuildContext context) {
    final certificate = widget.certificate;
    final valid = certificate.valid;
    final language = Localizations.localeOf(context).languageCode;
    return InfoCard(
      title: widget.title,
      icon: Icons.workspace_premium_outlined,
      pill: valid == null ? StatusPill(context.tr('certificate.notValid')) : null,
      lines: [
        ...widget.lines,
        if (certificate.exam != widget.title && widget.lines.isEmpty)
          Text(certificate.exam, style: mutedText(context)),
        if (valid == null)
          Text(
            certificate.status == 'withdrawn'
                ? context.tr('certificate.withdrawn', {'reason': certificate.reason ?? ''})
                : context.tr('certificate.score'),
          )
        else ...[
          IconLine(
            Icons.calendar_today_outlined,
            context.tr('certificate.issued', {'date': DateFormat.yMMMMd(language).format(valid.day)}),
          ),
          Text(context.tr('certificate.number'), style: mutedText(context)),
          SelectableText(valid.number, textDirection: TextDirection.ltr),
        ],
      ],
      action: valid == null
          ? null
          : Column(
              crossAxisAlignment: CrossAxisAlignment.stretch,
              spacing: 8,
              children: [
                FilledButton.icon(
                  icon: const Icon(Icons.ios_share),
                  label: Text(context.tr('app.certificateShare')),
                  onPressed: _busy ? null : () => _share(valid),
                ),
                OutlinedButton(
                  onPressed: () => openWebsite(context, ref, '/certificate?number=${valid.number}'),
                  child: Text(context.tr('certificate.checkPage')),
                ),
              ],
            ),
    );
  }
}
