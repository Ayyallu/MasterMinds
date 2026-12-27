import 'package:flutter/widgets.dart';
import 'package:intl/intl.dart' show Bidi;
import 'package:val_latex_flutter/val_latex_flutter.dart' show Math, MathSpan, ParseOptions;

typedef TextPart = ({bool math, String text, bool display});

// The rules of `frontend/lib/mathSplit.ts`: a single $ follows Pandoc's rule,
// so prices like "$5 and $6" stay text.
final _delimited = RegExp(
  r'\\\[([\s\S]+?)\\\]|\$\$([\s\S]+?)\$\$|\\\(([\s\S]+?)\\\)|\$(?=[^\s$])([^$\n]*?[^\s$\\])\$(?!\d)',
);
// A command without delimiters, with its arguments.
final _bare = RegExp(
  r'\\(?:[a-zA-Z]+)(?:\s*(?:\{(?:[^{}]|\{[^{}]*\})*\}|\[[^\]]*\]))*(?:\s*[\^_](?:\{(?:[^{}]|\{[^{}]*\})*\}|[a-zA-Z0-9]))*',
);
const _known = {
  'frac',
  'dfrac',
  'tfrac',
  'sqrt',
  'times',
  'div',
  'pm',
  'mp',
  'cdot',
  'leq',
  'geq',
  'neq',
  'le',
  'ge',
  'ne', //
  'approx', 'infty', 'pi', 'theta', 'alpha', 'beta', 'gamma', 'delta', 'Delta', 'lambda', 'mu', 'sigma',
  'omega', 'Omega', 'phi', 'rho', 'sum', 'int', 'lim', 'log', 'ln', 'sin', 'cos', 'tan', 'degree', 'circ',
  'vec', 'overline', 'hat', 'bar', 'left', 'right', 'angle', 'triangle', 'perp', 'parallel', 'rightarrow',
  'Rightarrow', 'to', 'in', 'notin', 'subset', 'cup', 'cap', 'mathrm', 'text', 'binom', 'cdots', 'ldots',
};

List<TextPart> splitMath(String text) {
  final out = <TextPart>[];
  void plain(String s) {
    if (s.isNotEmpty) out.add((math: false, text: s, display: false));
  }

  void bare(String s) {
    var last = 0;
    for (final m in _bare.allMatches(s)) {
      if (!_known.contains(RegExp(r'^\\([a-zA-Z]+)').firstMatch(m[0]!)?[1])) continue;
      plain(s.substring(last, m.start));
      out.add((math: true, text: m[0]!.trim(), display: false));
      last = m.end;
    }
    plain(s.substring(last));
  }

  var last = 0;
  for (final m in _delimited.allMatches(text)) {
    bare(text.substring(last, m.start));
    out.add((
      math: true,
      text: (m[1] ?? m[2] ?? m[3] ?? m[4])!.trim(),
      display: m[1] != null || m[2] != null,
    ));
    last = m.end;
  }
  bare(text.substring(last));
  return out;
}

/// Question or option text with its formulas. The text is not translated, so
/// it keeps its own direction on an Urdu screen. Question text is not trusted:
/// links and images in formulas stay off (`trust` is false by default).
class MathText extends StatelessWidget {
  const MathText(this.text, {super.key, this.style});
  final String text;
  final TextStyle? style;

  static const _options = ParseOptions(maxExpand: 200, maxSize: 20);

  @override
  Widget build(BuildContext context) {
    // The formula font looks smaller than the text; the website enlarges it by
    // the same factor.
    final size = style?.fontSize ?? DefaultTextStyle.of(context).style.fontSize ?? 14;
    final formula = (style ?? const TextStyle()).copyWith(fontSize: size * 1.21);
    final blocks = <Widget>[];
    var line = <InlineSpan>[];
    void endLine() {
      if (line.isNotEmpty) blocks.add(Text.rich(TextSpan(children: line), style: style));
      line = [];
    }

    for (final part in splitMath(text)) {
      if (!part.math) {
        line.add(TextSpan(text: part.text));
      } else if (part.display) {
        endLine();
        // Wide formulas scroll inside their own box.
        blocks.add(Math.tex(part.text, displayMode: true, textStyle: style, parseOptions: _options));
      } else {
        line.add(MathSpan(part.text, style: formula, parseOptions: _options));
      }
    }
    endLine();
    return Directionality(
      textDirection: Bidi.detectRtlDirectionality(text) ? TextDirection.rtl : TextDirection.ltr,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        mainAxisSize: MainAxisSize.min,
        children: blocks,
      ),
    );
  }
}
