import 'package:flutter/services.dart' show PlatformException;
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/dialogs.dart';
import '../../core/files.dart';
import '../../core/strings.dart';
import '../../core/widgets.dart';
import '../auth/college_picker.dart' show CollegeLogo;
import '../staff/actions.dart';
import '../staff/staff_lists.dart';
import '../staff/people_import.dart';
import 'add_user.dart';
import 'college_form.dart';
import 'platform.dart';

const logoMaxBytes = 1024 * 1024;

/// Every college of the platform (US-98).
class Colleges extends ConsumerStatefulWidget {
  const Colleges({super.key, this.status});
  final String? status;

  @override
  ConsumerState<Colleges> createState() => _CollegesState();
}

class _CollegesState extends ConsumerState<Colleges> with PageActions {
  final _search = TextEditingController();
  late String? _status = widget.status;

  @override
  void dispose() {
    _search.dispose();
    super.dispose();
  }

  @override
  void reload() => ref
    ..invalidate(managedCollegesProvider)
    ..invalidate(platformBoardProvider);

  Future<void> _form([ManagedCollege? college]) async {
    final created = await Navigator.push(
      context,
      MaterialPageRoute<Object>(builder: (_) => CollegeForm(college: college)),
    );
    if (!mounted) return;
    reload();
    if (created != null) await showFirstAdmin(context, created);
  }

  Future<void> _switch(ManagedCollege c) async {
    if (await askFirst(
      context,
      title: tr(c.isActive ? 'adminInstitutions.disableName' : 'adminInstitutions.enableName', {
        'name': c.name,
      }),
      body: c.isActive
          ? '${tr('adminInstitutions.willBeSuspendedYouCan', {'name': c.name})}\n\n${tr('app.disableCollege')}'
          : tr('adminInstitutions.willBeReactivated', {'name': c.name}),
      confirm: tr(c.isActive ? 'adminInstitutions.disable' : 'adminInstitutions.enable'),
    )) {
      await act(
        c.id,
        () => api.post('/admin/institutions/${c.id}/${c.isActive ? 'disable' : 'enable'}'),
        done: 'app.saved',
      );
    }
  }

  Future<void> _logo(ManagedCollege c) async {
    PickedFile? file;
    try {
      file = await ref.read(phoneFilesProvider).pick(FileKind.picture, maxBytes: logoMaxBytes);
    } on PlatformException {
      if (mounted) showMessage(context, tr('app.fileFailed'), isError: true);
    }
    if (file == null || !mounted) return;
    final bytes = file.bytes;
    if (bytes == null) return showMessage(context, tr('institution.logoMustBe1Mb'), isError: true);
    await act(
      c.id,
      () => api.send(
        'PUT',
        '/institutions/${c.id}/logo',
        file: (name: file!.name, bytes: bytes, fields: const {}),
        timeout: const Duration(minutes: 1),
      ),
      done: 'institution.logoUpdated',
    );
  }

  Future<void> _removeLogo(ManagedCollege c) async {
    if (await askFirst(
      context,
      title: tr('app.removeLogo'),
      body: c.name,
      confirm: tr('institution.remove'),
    )) {
      await act(c.id, () => api.delete('/institutions/${c.id}/logo'), done: 'app.deleted');
    }
  }

  @override
  Widget build(BuildContext context) => Scaffold(
    appBar: AppBar(title: Text(context.tr('adminInstitutions.institutions'))),
    floatingActionButton: FloatingActionButton.extended(
      icon: const Icon(Icons.add),
      label: Text(context.tr('adminInstitutions.newInstitution')),
      onPressed: _form,
    ),
    body: SafeArea(
      child: LoadedList(
        state: ref.watch(managedCollegesProvider),
        refresh: () => ref.refresh(managedCollegesProvider.future),
        header: [
          TextField(
            controller: _search,
            onChanged: (_) => setState(() {}),
            textInputAction: TextInputAction.search,
            decoration: InputDecoration(
              prefixIcon: const Icon(Icons.search),
              labelText: context.tr('adminInstitutions.searchInstitutions'),
            ),
          ),
          ChoiceField<String>(
            label: context.tr('adminInstitutions.status'),
            value: _status,
            none: context.tr('adminInstitutions.allInstitutions'),
            options: [
              for (final s in const ['active', 'disabled', 'pending']) (s, accountStatusText(context, s)),
            ],
            onChanged: (s) => setState(() => _status = s),
          ),
        ],
        content: (all) {
          final shown = all
              .where((c) => (_status == null || c.status == _status) && c.matches(_search.text))
              .toList();
          return [
            if (shown.isEmpty)
              Text(
                context.tr(
                  all.isEmpty ? 'adminInstitutions.noInstitutionsYet' : 'adminInstitutions.noMatches',
                ),
                style: mutedText(context),
              ),
            for (final c in shown) _card(context, c),
            const SizedBox(height: 72),
          ];
        },
      ),
    ),
  );

  Widget _card(BuildContext context, ManagedCollege c) => InfoCard(
    key: ValueKey(c.id),
    title: c.name,
    pill: StatusPill(accountStatusText(context, c.status), live: c.isActive),
    menu: MoreMenu({
      'adminInstitutions.edit': () => _form(c),
      'adminInstitutions.addUser': () => addCollegeUser(context, ref, c),
      'adminInstitutions.importUsers': () => Navigator.push(
        context,
        MaterialPageRoute<void>(
          builder: (_) => PeopleImport(
            path: '/admin/institutions/${c.id}/import',
            title: tr('adminInstitutions.importUsersInto', {'name': c.name}),
            withStaff: true,
          ),
        ),
      ),
      c.hasLogo ? 'institution.changeLogo' : 'institution.addLogo': () => _logo(c),
      if (c.hasLogo) 'app.removeLogo': () => _removeLogo(c),
      c.isActive ? 'adminInstitutions.disable' : 'adminInstitutions.enable': () => _switch(c),
    }, enabled: busy == null),
    lines: [
      Row(
        spacing: 12,
        children: [
          CollegeLogo(c.college, size: 40),
          Expanded(
            child: Text(
              '${c.code} · ${collegeTypeText(context, c.text('institution_type'))}\n'
              '${c.text('city') == null ? context.tr('adminInstitutions.profileIncomplete') : [c.text('city'), ?c.text('state')].join(', ')}',
              style: mutedText(context),
            ),
          ),
        ],
      ),
      if (c.text('email') case final email?) IconLine(Icons.mail_outline, email),
      if (c.text('phone') case final phone?) IconLine(Icons.phone_outlined, phone),
    ],
  );
}
