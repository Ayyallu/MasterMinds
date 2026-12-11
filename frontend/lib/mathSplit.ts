/* Splits question text into plain-text and LaTeX parts (see components/MathText.tsx). */

export type Part = { math: false; text: string } | { math: true; tex: string; display: boolean };

// Single-dollar math follows Pandoc's rule so prices like "$5 and $6" stay text:
// no space just inside either delimiter, and the closing $ is not followed by a digit.
const DELIMITED =
  /\\\[([\s\S]+?)\\\]|\$\$([\s\S]+?)\$\$|\\\(([\s\S]+?)\\\)|\$(?=[^\s$])([^$\n]*?[^\s$\\])\$(?!\d)/g;
// A backslash command with its brace/bracket arguments and simple sub/superscripts.
const BARE =
  /\\(?:[a-zA-Z]+)(?:\s*(?:\{(?:[^{}]|\{[^{}]*\})*\}|\[[^\]]*\]))*(?:\s*[\^_](?:\{(?:[^{}]|\{[^{}]*\})*\}|[a-zA-Z0-9]))*/g;
const KNOWN = new Set([
  "frac", "dfrac", "tfrac", "sqrt", "times", "div", "pm", "mp", "cdot", "leq", "geq", "neq", "le", "ge", "ne",
  "approx", "infty", "pi", "theta", "alpha", "beta", "gamma", "delta", "Delta", "lambda", "mu", "sigma",
  "omega", "Omega", "phi", "rho", "sum", "int", "lim", "log", "ln", "sin", "cos", "tan", "degree", "circ",
  "vec", "overline", "hat", "bar", "left", "right", "angle", "triangle", "perp", "parallel", "rightarrow",
  "Rightarrow", "to", "in", "notin", "subset", "cup", "cap", "mathrm", "text", "binom", "cdots", "ldots",
]);

function splitBare(text: string, out: Part[]) {
  let last = 0;
  for (const m of text.matchAll(BARE)) {
    const name = /^\\([a-zA-Z]+)/.exec(m[0])?.[1] ?? "";
    if (!KNOWN.has(name)) continue;
    if (m.index! > last) out.push({ math: false, text: text.slice(last, m.index) });
    out.push({ math: true, tex: m[0].trim(), display: false });
    last = m.index! + m[0].length;
  }
  if (last < text.length) out.push({ math: false, text: text.slice(last) });
}

export function splitMath(text: string): Part[] {
  const out: Part[] = [];
  let last = 0;
  for (const m of text.matchAll(DELIMITED)) {
    if (m.index! > last) splitBare(text.slice(last, m.index), out);
    const display = m[1] !== undefined || m[2] !== undefined;
    out.push({ math: true, tex: (m[1] ?? m[2] ?? m[3] ?? m[4]).trim(), display });
    last = m.index! + m[0].length;
  }
  if (last < text.length) splitBare(text.slice(last), out);
  return out;
}
