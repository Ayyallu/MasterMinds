import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:material_ui/material_ui.dart';

import '../../core/api_client.dart';
import '../../core/strings.dart';
import '../../core/theme.dart';
import 'models.dart';
import 'session.dart';

String _initials(String name) => [
  for (final word in name.split(RegExp(r'\s+')).where((w) => w.isNotEmpty).take(2))
    String.fromCharCode(word.runes.first).toUpperCase(),
].join();

class CollegeLogo extends ConsumerWidget {
  const CollegeLogo(this.college, {super.key, this.size = 44});
  final College college;
  final double size;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final fallback = DecoratedBox(
      decoration: BoxDecoration(color: brandFill, borderRadius: BorderRadius.circular(size / 4)),
      child: Center(
        child: Text(
          _initials(college.name),
          textScaler: TextScaler.noScaling,
          style: TextStyle(color: Colors.white, fontSize: size * 0.36, fontWeight: FontWeight.w600),
        ),
      ),
    );
    return ExcludeSemantics(
      child: SizedBox.square(
        dimension: size,
        child: college.hasLogo
            ? Image.network(
                ref.watch(authRepositoryProvider).logo(college.code).toString(),
                fit: BoxFit.contain,
                errorBuilder: (_, _, _) => fallback,
              )
            : fallback,
      ),
    );
  }
}

/// The chosen college, with a way to change it.
class CollegeCard extends StatelessWidget {
  const CollegeCard({super.key, required this.college, required this.onChange});
  final College college;
  final VoidCallback? onChange;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Card(
      margin: EdgeInsets.zero,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 4),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                CollegeLogo(college),
                const SizedBox(width: 12),
                Expanded(
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.start,
                    children: [
                      Text(college.name, style: theme.textTheme.titleMedium),
                      if (college.city case final city?)
                        Text(city, style: TextStyle(color: theme.colorScheme.onSurfaceVariant)),
                    ],
                  ),
                ),
              ],
            ),
            Align(
              alignment: AlignmentDirectional.centerEnd,
              child: TextButton(onPressed: onChange, child: Text(context.tr('picker.notYours'))),
            ),
          ],
        ),
      ),
    );
  }
}

/// "Find your college": name, city or code, from 3 letters (US-48).
class CollegeSearch extends ConsumerStatefulWidget {
  const CollegeSearch({super.key, required this.onPick});
  final ValueChanged<College> onPick;

  @override
  ConsumerState<CollegeSearch> createState() => _CollegeSearchState();
}

class _CollegeSearchState extends ConsumerState<CollegeSearch> {
  static const _minLetters = 3; // the server's rule as well
  static const _pause = Duration(milliseconds: 350);

  Timer? _timer;
  String _term = '';
  bool _searching = false;
  String? _note;
  List<College> _results = const [];

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  void _changed(String text) {
    final term = text.trim();
    if (term == _term) return;
    _term = term;
    _timer?.cancel();
    setState(() {
      _note = null;
      _searching = false;
      if (term.length < _minLetters) _results = const [];
    });
    if (term.length >= _minLetters) _timer = Timer(_pause, () => _search(term));
  }

  Future<void> _search(String term) async {
    setState(() => _searching = true);
    List<College> results = const [];
    String? note;
    try {
      results = await ref.read(authRepositoryProvider).searchColleges(term);
      if (results.isEmpty) note = tr('picker.noMatch');
    } on ApiException catch (e) {
      note = e.message;
    }
    if (!mounted || term != _term) return; // an older answer arrived late
    setState(() {
      _results = results;
      _note = note;
      _searching = false;
    });
  }

  @override
  Widget build(BuildContext context) => Column(
    crossAxisAlignment: CrossAxisAlignment.stretch,
    children: [
      TextField(
        key: const Key('college-search'),
        decoration: InputDecoration(
          labelText: context.tr('picker.find'),
          helperText: context.tr('picker.findHint'),
          helperMaxLines: 3,
          prefixIcon: const Icon(Icons.search),
        ),
        autocorrect: false,
        textInputAction: TextInputAction.search,
        onChanged: _changed,
      ),
      if (_searching || _note != null)
        Padding(
          padding: const EdgeInsets.only(top: 12),
          child: Semantics(
            liveRegion: true,
            child: Text(_searching ? context.tr('picker.searching') : _note!),
          ),
        ),
      if (_results.isNotEmpty) ...[
        const SizedBox(height: 8),
        Card(
          margin: EdgeInsets.zero,
          clipBehavior: Clip.antiAlias,
          child: Column(
            children: [
              for (final college in _results)
                ListTile(
                  key: ValueKey(college.code),
                  leading: CollegeLogo(college, size: 36),
                  title: Text(college.name),
                  subtitle: college.city == null ? null : Text(college.city!),
                  onTap: () => widget.onPick(college),
                ),
            ],
          ),
        ),
      ],
    ],
  );
}
