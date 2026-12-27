import 'package:material_ui/material_ui.dart';

import 'dialogs.dart';
import 'strings.dart';
import 'widgets.dart';

typedef TickItem = ({int id, String title, String? details});

/// Some of many, on a page of its own with a search field. Null when left
/// without a choice.
Future<Set<int>?> tickMany(
  BuildContext context, {
  required String title,
  required List<TickItem> items,
  required String confirm,
  Set<int> chosen = const {},
  bool needsOne = false,
}) => Navigator.push(
  context,
  MaterialPageRoute<Set<int>>(
    builder: (_) =>
        _TickPage(title: title, items: items, confirm: confirm, chosen: chosen, needsOne: needsOne),
  ),
);

class _TickPage extends StatefulWidget {
  const _TickPage({
    required this.title,
    required this.items,
    required this.confirm,
    required this.chosen,
    required this.needsOne,
  });
  final String title;
  final List<TickItem> items;
  final String confirm;
  final Set<int> chosen;
  final bool needsOne;

  @override
  State<_TickPage> createState() => _TickPageState();
}

class _TickPageState extends State<_TickPage> {
  late final Set<int> _chosen = {...widget.chosen};
  String _search = '';

  @override
  Widget build(BuildContext context) {
    final search = _search.trim().toLowerCase();
    final found = [
      for (final item in widget.items)
        if ('${item.title} ${item.details ?? ''}'.toLowerCase().contains(search)) item,
    ];
    final all = found.isNotEmpty && found.every((item) => _chosen.contains(item.id));
    return Scaffold(
      appBar: AppBar(title: Text(widget.title)),
      bottomNavigationBar: ActionBar([
        FilledButton(
          onPressed: widget.needsOne && _chosen.isEmpty ? null : () => Navigator.pop(context, _chosen),
          child: Text('${widget.confirm} (${_chosen.length})'),
        ),
      ]),
      body: SafeArea(
        child: Column(
          children: [
            if (widget.items.length > 8)
              Padding(
                padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
                child: TextField(
                  decoration: InputDecoration(
                    labelText: context.tr('app.search'),
                    prefixIcon: const Icon(Icons.search),
                  ),
                  onChanged: (text) => setState(() => _search = text),
                ),
              ),
            if (widget.items.isEmpty)
              Padding(
                padding: const EdgeInsets.all(16),
                child: Text(context.tr('adminCourses.noneAvailable'), style: mutedText(context)),
              )
            else
              CheckboxListTile(
                controlAffinity: ListTileControlAffinity.leading,
                title: Text(context.tr('adminCourses.selectAll')),
                value: all,
                onChanged: found.isEmpty
                    ? null
                    : (on) => setState(() {
                        final ids = found.map((item) => item.id);
                        on! ? _chosen.addAll(ids) : _chosen.removeAll(ids);
                      }),
              ),
            const Divider(height: 1),
            Expanded(
              child: ListView.builder(
                itemCount: found.length,
                itemBuilder: (context, i) {
                  final item = found[i];
                  return CheckboxListTile(
                    controlAffinity: ListTileControlAffinity.leading,
                    title: Text(item.title),
                    subtitle: item.details == null ? null : Text(item.details!),
                    value: _chosen.contains(item.id),
                    onChanged: (on) => setState(() => on! ? _chosen.add(item.id) : _chosen.remove(item.id)),
                  );
                },
              ),
            ),
          ],
        ),
      ),
    );
  }
}

/// A field of a form for some of many.
class TickField extends StatelessWidget {
  const TickField({
    super.key,
    required this.label,
    required this.items,
    required this.chosen,
    required this.onChanged,
  });
  final String label;
  final List<TickItem> items;
  final Set<int> chosen;
  final ValueChanged<Set<int>> onChanged;

  @override
  Widget build(BuildContext context) => PickField(
    label: label,
    value: chosen.isEmpty
        ? null
        : [
            for (final item in items)
              if (chosen.contains(item.id)) item.title,
          ].join(', '),
    icon: Icons.checklist,
    onTap: () async {
      final ticked = await tickMany(
        context,
        title: label,
        items: items,
        chosen: chosen,
        confirm: tr('adminPeople.done'),
      );
      if (ticked != null) onChanged(ticked);
    },
  );
}
