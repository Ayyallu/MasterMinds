import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/dialogs.dart';
import '../../core/form_page.dart';
import '../../core/strings.dart';
import '../auth/session.dart';
import 'questions.dart' show offeringsProvider;
import 'staff.dart';

/// A row as the server sent it: an academic year, term, department, course,
/// programme or batch (US-94).
typedef AcademicRow = Map<String, Object?>;

/// The rows of one list, such as `departments` or `programmes/4/courses`.
final academicProvider = FutureProvider.autoDispose.family<List<AcademicRow>, ({Staff staff, String list})>(
  (ref, key) async => readJson({
    'rows': await ref.read(sessionApiProvider).get('/institutions/${key.staff.collegeId}/${key.list}'),
  }, (j) => (j['rows']! as List<Object?>).cast<AcademicRow>()),
);

/// The people who can head a department.
final headChoicesProvider = FutureProvider.autoDispose.family<Map<int, String>, Staff>(
  (ref, staff) async => readJson(
    {
      'rows': await ref
          .read(sessionApiProvider)
          .get('/institutions/${staff.collegeId}/members', query: {'role': 'teacher', 'status': 'active'}),
    },
    (j) => {
      for (final m in (j['rows']! as List<Object?>).cast<AcademicRow>())
        m['user_id']! as int: m['full_name']! as String,
    },
  ),
);

/// A change here also shows in the lists of the course and student screens.
void reloadAcademic(WidgetRef ref) => ref
  ..invalidate(academicProvider)
  ..invalidate(offeringsProvider);

const levels = {
  'ug': 'adminAcademic.ug',
  'pg': 'adminAcademic.pg',
  'diploma': 'adminAcademic.diploma',
  'phd': 'adminAcademic.phd',
};

const courseTypes = {
  'theory': 'adminAcademic.theory',
  'lab': 'adminAcademic.lab',
  'project': 'adminAcademic.project',
  'elective': 'adminAcademic.elective',
};

/// "4" for 4.0 and 4.00.
String plainNumber(Object? n) => switch (num.tryParse('$n')) {
  null => '$n',
  final n when n == n.roundToDouble() => '${n.round()}',
  final n => '$n',
};

String courseLabel(AcademicRow c) =>
    '${c['code']} ${c['name']}${c['regulation'] == null ? '' : ' (${c['regulation']})'}';

/// One entry of an [EntryDialog]. [label] is a text key.
sealed class Entry {
  const Entry(this.key, this.label, {this.isRequired = false});
  final String key;
  final String label;
  final bool isRequired;
}

class TextEntry extends Entry {
  const TextEntry(super.key, super.label, {super.isRequired, this.max = 255, this.hint});
  final int max;
  final String? hint;
}

class NumberEntry extends Entry {
  const NumberEntry(super.key, super.label, {super.isRequired, this.min = 1, this.max, this.initial});
  final int min;
  final int? max;
  final int? initial;
}

/// Whole or half credits.
class CreditsEntry extends Entry {
  const CreditsEntry(super.key, super.label);
}

class ChoiceEntry extends Entry {
  const ChoiceEntry(super.key, super.label, this.options, {super.isRequired, this.initial});
  final List<(Object, String)> options;
  final Object? initial;
}

class TickEntry extends Entry {
  const TickEntry(super.key, super.label);
}

/// Adds or changes a row; what the server refuses is shown above the entries,
/// which are kept.
class EntryDialog extends StatefulWidget {
  const EntryDialog({
    super.key,
    required this.title,
    required this.confirm,
    required this.entries,
    required this.send,
    this.row,
    this.check,
  });
  final String title;
  final String confirm;
  final List<Entry> entries;
  final AcademicRow? row;
  final String? Function(AcademicRow)? check;
  final Future<void> Function(AcademicRow) send;

  @override
  State<EntryDialog> createState() => _EntryDialogState();
}

class _EntryDialogState extends State<EntryDialog> {
  late final _texts = {
    for (final e in widget.entries)
      if (e is! ChoiceEntry && e is! TickEntry)
        e.key: TextEditingController(
          text: switch (widget.row?[e.key] ?? (e is NumberEntry ? e.initial : null)) {
            null => '',
            final String text => text,
            final n => plainNumber(n),
          },
        ),
  };
  late final AcademicRow _values = {
    for (final e in widget.entries)
      if (e is ChoiceEntry)
        e.key: widget.row == null ? e.initial : widget.row![e.key]
      else if (e is TickEntry)
        e.key: widget.row?[e.key] ?? false,
  };

  @override
  void dispose() {
    for (final c in _texts.values) {
      c.dispose();
    }
    super.dispose();
  }

  String? _problem() {
    for (final e in widget.entries) {
      final typed = _texts[e.key]?.text.trim() ?? '';
      final label = tr(e.label);
      final isEmpty = e is ChoiceEntry ? _values[e.key] == null : typed.isEmpty && e is! TickEntry;
      if (isEmpty) {
        if (e.isRequired) return tr('app.fillIn', {'field': label});
        continue;
      }
      if (e is NumberEntry) {
        if (wholeNumberProblem(label, typed, min: e.min, max: e.max) case final wrong?) return wrong;
      }
      if (e is CreditsEntry) {
        final n = num.tryParse(typed);
        if (n == null || n < 0 || n > 40 || (n * 2) % 1 != 0) return tr('app.halfCredits');
      }
    }
    return widget.check?.call(_entered());
  }

  AcademicRow _entered() => {
    ..._values,
    for (final e in widget.entries)
      if (_texts[e.key]?.text.trim() case final typed?)
        e.key: typed.isEmpty
            ? null
            : e is TextEntry
            ? typed
            : num.parse(typed),
  };

  @override
  Widget build(BuildContext context) => FormDialog(
    title: widget.title,
    confirm: widget.confirm,
    keepOnConflict: true,
    check: _problem,
    send: () => widget.send(_entered()),
    children: [
      for (final e in widget.entries)
        switch (e) {
          TextEntry() => TextField(
            controller: _texts[e.key],
            maxLength: e.max,
            decoration: InputDecoration(
              labelText: context.tr(e.label),
              helperText: e.hint == null ? null : context.tr(e.hint!),
              counterText: '',
            ),
          ),
          NumberEntry() => NumberField(label: context.tr(e.label), controller: _texts[e.key]!),
          CreditsEntry() => NumberField(
            label: context.tr(e.label),
            controller: _texts[e.key]!,
            decimal: true,
          ),
          ChoiceEntry() => ChoiceField<Object>(
            label: context.tr(e.label),
            value: _values[e.key],
            options: e.options,
            none: e.isRequired ? null : context.tr('adminAcademic.none'),
            onChanged: (v) => setState(() => _values[e.key] = v),
          ),
          TickEntry() => SwitchListTile(
            contentPadding: EdgeInsets.zero,
            title: Text(context.tr(e.label)),
            value: _values[e.key]! as bool,
            onChanged: (on) => setState(() => _values[e.key] = on),
          ),
        },
    ],
  );
}

/// A head of department to choose; null as id means nobody.
Future<({int? id})?> pickHead(BuildContext context, String title, Map<int, String> people) => pickOne(
  context,
  title: title,
  items: [(id: null), for (final id in people.keys) (id: id)],
  label: (who) => who.id == null ? tr('adminAcademic.noHead') : people[who.id]!,
);
