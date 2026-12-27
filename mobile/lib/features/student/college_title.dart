import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../auth/session.dart';
import '../auth/session_api.dart';

/// The college on the home screen, and a menu to switch it for students of
/// more than one (US-71). No other page has it, so not the exam either.
class CollegeTitle extends ConsumerStatefulWidget {
  const CollegeTitle({super.key, required this.session});
  final SignedInStudent session;

  @override
  ConsumerState<CollegeTitle> createState() => _CollegeTitleState();
}

class _CollegeTitleState extends ConsumerState<CollegeTitle> {
  bool _busy = false;

  Future<void> _switch(({int id, String code, String name}) college) async {
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _busy = true);
    try {
      await ref.read(sessionProvider.notifier).switchCollege(college);
    } on SessionEnded {
      /* the sign-in screen is open */
    } on ApiException catch (e) {
      messenger.showSnackBar(SnackBar(content: Text(e.message)));
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final SignedInStudent(:me, :college) = widget.session;
    final name = Text(college.name, overflow: TextOverflow.ellipsis);
    final colleges = me.studentColleges;
    if (colleges.length < 2) return name;
    return PopupMenuButton<({int id, String code, String name})>(
      tooltip: context.tr('college.switch'),
      enabled: !_busy,
      initialValue: college,
      position: PopupMenuPosition.under,
      onSelected: _switch,
      itemBuilder: (_) => [
        for (final c in colleges)
          CheckedPopupMenuItem(value: c, checked: c.id == college.id, child: Text('${c.name} (${c.code})')),
      ],
      child: ConstrainedBox(
        constraints: const BoxConstraints(minHeight: 48),
        child: Row(
          mainAxisSize: MainAxisSize.min,
          children: [
            Flexible(child: name),
            const Icon(Icons.arrow_drop_down),
          ],
        ),
      ),
    );
  }
}
