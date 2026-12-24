/* Fonts are kept in this folder so a build never downloads anything (a bad
   Google Fonts response used to fail it). The files are
   the ones Google Fonts served (Inter 4.001, Plus Jakarta Sans 2.071), under the
   SIL Open Font License (see the LICENSE files). The npm @fontsource copies are
   built differently and space text slightly differently. next/font needs literal
   arguments, so the options cannot be shared between calls.

   Each "ext"/"greek" part is its own family limited by unicode-range, and the
   browser downloads it only when a page uses those characters. globals.css
   must list these parts before the main family, because the main family's
   variable ends with an Arial fallback that would otherwise win. */
import localFont from "next/font/local";

export const inter = localFont({
  src: [{ path: "./inter-latin.woff2", weight: "100 900", style: "normal" }],
  display: "swap",
  variable: "--font-inter",
});

// Accented Latin letters and currency signs, including the rupee sign.
export const interExt = localFont({
  src: [{ path: "./inter-latin-ext.woff2", weight: "100 900", style: "normal" }],
  display: "swap",
  variable: "--font-inter-ext",
  preload: false,
  adjustFontFallback: false,
  declarations: [{ prop: "unicode-range", value: "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF" }],
});

// Greek letters typed in question text.
export const interGreek = localFont({
  src: [{ path: "./inter-greek.woff2", weight: "100 900", style: "normal" }],
  display: "swap",
  variable: "--font-inter-greek",
  preload: false,
  adjustFontFallback: false,
  declarations: [{ prop: "unicode-range", value: "U+0370-0377, U+037A-037F, U+0384-038A, U+038C, U+038E-03A1, U+03A3-03FF" }],
});

// Display face for headings, stats and brand marks.
export const display = localFont({
  src: [
    { path: "./plus-jakarta-sans-latin.woff2", weight: "500", style: "normal" },
    { path: "./plus-jakarta-sans-latin.woff2", weight: "600", style: "normal" },
    { path: "./plus-jakarta-sans-latin.woff2", weight: "700", style: "normal" },
    { path: "./plus-jakarta-sans-latin.woff2", weight: "800", style: "normal" },
  ],
  display: "swap",
  variable: "--font-display-face",
});

export const displayExt = localFont({
  src: [
    { path: "./plus-jakarta-sans-latin-ext.woff2", weight: "500", style: "normal" },
    { path: "./plus-jakarta-sans-latin-ext.woff2", weight: "600", style: "normal" },
    { path: "./plus-jakarta-sans-latin-ext.woff2", weight: "700", style: "normal" },
    { path: "./plus-jakarta-sans-latin-ext.woff2", weight: "800", style: "normal" },
  ],
  display: "swap",
  variable: "--font-display-ext",
  preload: false,
  adjustFontFallback: false,
  declarations: [{ prop: "unicode-range", value: "U+0100-02BA, U+02BD-02C5, U+02C7-02CC, U+02CE-02D7, U+02DD-02FF, U+0304, U+0308, U+0329, U+1D00-1DBF, U+1E00-1E9F, U+1EF2-1EFF, U+2020, U+20A0-20AB, U+20AD-20C4, U+2113, U+2C60-2C7F, U+A720-A7FF" }],
});
