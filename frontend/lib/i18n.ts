/**
 * Screen languages (owner decision 2026-12-22). The College Admin turns
 * languages on and picks a default; each user chooses among the enabled ones.
 * English is the source text: any message missing from another language falls
 * back to English. Urdu is right to left.
 */
"use client";

import { useEffect, useSyncExternalStore } from "react";
import en, { type MessageKey } from "@/messages/en";
import es from "@/messages/es";
import hi from "@/messages/hi";
import ur from "@/messages/ur";
import { LANG_KEY } from "./langBoot";

export type { MessageKey };
export type LangCode = "en" | "hi" | "ur" | "es";
/** Placeholder values; null, undefined and booleans show nothing, as in JSX. */
export type MessageVars = Record<string, string | number | boolean | null | undefined>;

/** Native names, so a reader finds their language whatever is on screen. */
export const LANGUAGES: { code: LangCode; label: string }[] = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी" },
  { code: "ur", label: "اردو" },
  { code: "es", label: "Español" },
];
export const RTL_LANGS = new Set<string>(["ur"]);
export { LANG_KEY };

const CATALOGUES: Record<LangCode, Partial<Record<MessageKey, string>>> = { en, hi, ur, es };


function isLang(v: unknown): v is LangCode {
  return v === "en" || v === "hi" || v === "ur" || v === "es";
}

let current: LangCode = "en";
const listeners = new Set<() => void>();
let booted = false;
// The server renders English, so the first client render must too; the
// saved language applies once the page has hydrated (see LanguageHydration).
let hydrated = false;

function boot(): void {
  if (booted || typeof window === "undefined") return;
  booted = true;
  try {
    const saved = window.localStorage.getItem(LANG_KEY);
    if (isLang(saved)) current = saved;
  } catch {
    /* storage blocked: stay on English */
  }
}

export function getLanguage(): LangCode {
  boot();
  return hydrated ? current : "en";
}

/** Mounted once in the root layout: switches to the saved language after hydration. */
export function LanguageHydration(): null {
  useEffect(() => {
    if (hydrated) return;
    hydrated = true;
    listeners.forEach((l) => l());
  }, []);
  return null;
}

/** Switch the screen language for this page and remember it on this device. */
export function setLanguage(code: string | null | undefined): void {
  boot();
  const next: LangCode = isLang(code) ? code : "en";
  try {
    window.localStorage.setItem(LANG_KEY, next);
  } catch {
    /* still applies to this page */
  }
  document.documentElement.lang = next;
  document.documentElement.dir = RTL_LANGS.has(next) ? "rtl" : "ltr";
  const changed = next !== current;
  current = next;
  if (changed && hydrated) listeners.forEach((l) => l());
}

/** The language a user sees: their own choice when the college has it on, else the college default. */
export function effectiveLanguage(
  userChoice: string | null | undefined,
  enabled: string[] | undefined,
  collegeDefault: string | undefined,
): LangCode {
  const on = enabled && enabled.length ? enabled : ["en"];
  if (userChoice && on.includes(userChoice) && isLang(userChoice)) return userChoice;
  if (collegeDefault && on.includes(collegeDefault) && isLang(collegeDefault)) return collegeDefault;
  return "en";
}

const PLURAL = /\{(\w+), plural,((?:\s*(?:zero|one|two|few|many|other) \{[^{}]*\})+)\s*\}/g;
const PLURAL_CASE = /(zero|one|two|few|many|other) \{([^{}]*)\}/g;

/** `{n, plural, one {# file} other {# files}}`: picks the form for this language; `#` is the number. */
function plurals(lang: LangCode, text: string, vars?: MessageVars): string {
  if (!text.includes(", plural,")) return text;
  return text.replace(PLURAL, (whole, name: string, body: string) => {
    const raw = vars?.[name];
    const n = typeof raw === "number" ? raw : Number(raw);
    if (!Number.isFinite(n)) return whole;
    const forms: Record<string, string> = {};
    for (const m of body.matchAll(PLURAL_CASE)) forms[m[1]] = m[2];
    let cat = "other";
    try {
      cat = new Intl.PluralRules(lang).select(n);
    } catch {
      cat = n === 1 ? "one" : "other";
    }
    const form = forms[cat] ?? forms.other ?? "";
    return form.split("#").join(String(raw));
  });
}

/** Look up a message and fill {placeholders} (and plural forms). */
export function translate(lang: LangCode, key: MessageKey, vars?: MessageVars): string {
  let text = plurals(lang, CATALOGUES[lang][key] ?? en[key], vars);
  if (vars)
    for (const [k, v] of Object.entries(vars))
      text = text.split(`{${k}}`).join(v === null || v === undefined || typeof v === "boolean" ? "" : String(v));
  return text;
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

/** `t("key")` in the current language; re-renders when the language changes. */
export function useT(): { t: (key: MessageKey, vars?: MessageVars) => string; lang: LangCode } {
  const lang = useSyncExternalStore(subscribe, getLanguage, () => "en" as LangCode);
  return { t: (key, vars) => translate(lang, key, vars), lang };
}

/**
 * Translate in the language shown right now. Fine in render under a subtree
 * that remounts on a language change (the shells key their content by
 * language), and in callbacks and effects anywhere.
 */
export function tr(key: MessageKey, vars?: MessageVars): string {
  return translate(getLanguage(), key, vars);
}
