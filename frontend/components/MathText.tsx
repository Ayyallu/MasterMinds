"use client";

import katex from "katex";
import { Fragment, useMemo } from "react";
import { splitMath } from "@/lib/mathSplit";

/*
 * Renders question/option text with LaTeX math.
 *
 * Supports \( … \), \[ … \], $$ … $$ and $ … $ delimiters, plus bare commands
 * the AI provider sometimes emits without delimiters (e.g. "\frac{47}{30}").
 * KaTeX runs with trust disabled and maxExpand bounded, so question text can't
 * inject links, HTML or runaway macros; anything that fails to parse is shown
 * as the original text.
 */

function render(tex: string, display: boolean): string | null {
  try {
    return katex.renderToString(tex, {
      displayMode: display,
      throwOnError: true,
      trust: false,
      strict: "ignore",
      maxExpand: 200,
      maxSize: 20,
      output: "htmlAndMathml",
    });
  } catch {
    return null;
  }
}

export function MathText({ text }: { text: string }) {
  const parts = useMemo(() => splitMath(text ?? ""), [text]);
  return (
    <>
      {parts.map((p, i) => {
        if (!p.math) return <Fragment key={i}>{p.text}</Fragment>;
        const html = render(p.tex, p.display);
        if (html === null) return <Fragment key={i}>{p.tex}</Fragment>;
        // KaTeX output from untrusted-input-safe settings (trust: false).
        return <span key={i} className={p.display ? "math-block" : "math-inline"} dangerouslySetInnerHTML={{ __html: html }} />;
      })}
    </>
  );
}
