// Checks the translated catalogues against messages/en.ts (+ en.screens.ts):
// every key exists in English, placeholders match, plural blocks are well formed.
// Run: npm run check:messages
import { readFileSync } from "node:fs";

const LINE = /^\s*("(?:[^"\\]|\\.)+")\s*:\s*("(?:[^"\\]|\\.)*"),?\s*$/;
const PLACEHOLDER = /\{(\w+)(?=\}|, plural,)/g;
const PLURAL = /\{(\w+), plural,((?:\s*(?:zero|one|two|few|many|other) \{[^{}]*\})+)\s*\}/g;

function load(file) {
  const out = new Map();
  for (const line of readFileSync(new URL(`../messages/${file}`, import.meta.url), "utf8").split("\n")) {
    const m = LINE.exec(line);
    if (m) out.set(JSON.parse(m[1]), JSON.parse(m[2]));
  }
  return out;
}

const names = (text) => [...new Set([...text.matchAll(PLACEHOLDER)].map((m) => m[1]))].sort().join(",");

function pluralProblem(text) {
  const stripped = text.replace(PLURAL, (_w, _n, body) => (body.includes("other {") ? "" : "\u0000"));
  if (stripped.includes("\u0000")) return "plural block without an 'other' form";
  if (stripped.includes(", plural,")) return "malformed plural block";
  return null;
}

const en = new Map([...load("en.screens.ts"), ...load("en.ts")]);
let problems = 0;
const report = (msg) => {
  problems += 1;
  console.error(msg);
};
for (const [key, text] of en) {
  const p = pluralProblem(text);
  if (p) report(`en ${key}: ${p}`);
}
for (const lang of ["hi", "ur", "es"]) {
  const cat = load(`${lang}.ts`);
  for (const [key, text] of cat) {
    if (!en.has(key)) report(`${lang} ${key}: not an English key`);
    else if (names(text) !== names(en.get(key)))
      report(`${lang} ${key}: placeholders {${names(text)}} differ from English {${names(en.get(key))}}`);
    const p = pluralProblem(text);
    if (p) report(`${lang} ${key}: ${p}`);
  }
  const missing = [...en.keys()].filter((k) => !cat.has(k));
  console.log(`${lang}: ${cat.size} of ${en.size} keys translated${missing.length ? `, ${missing.length} missing (shown in English)` : ""}`);
}
if (problems) {
  console.error(`${problems} problem(s) found.`);
  process.exit(1);
}
