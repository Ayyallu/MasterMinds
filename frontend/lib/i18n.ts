/**
 * Screen languages (owner decision 2026-12-22). The College Admin turns
 * languages on and picks a default; each user chooses among the enabled ones.
 * English is the source text: any message missing from another language falls
 * back to English. Urdu is right to left.
 */
"use client";

import { useSyncExternalStore } from "react";
import en, { type MessageKey } from "@/messages/en";
import es from "@/messages/es";
import hi from "@/messages/hi";
import ur from "@/messages/ur";

export type { MessageKey };
export type LangCode = "en" | "hi" | "ur" | "es";

/** Native names, so a reader finds their language whatever is on screen. */
export const LANGUAGES: { code: LangCode; label: string }[] = [
  { code: "en", label: "English" },
  { code: "hi", label: "हिन्दी" },
  { code: "ur", label: "اردو" },
  { code: "es", label: "Español" },
];
export const RTL_LANGS = new Set<string>(["ur"]);
export const LANG_KEY = "mm_lang";

const CATALOGUES: Record<LangCode, Partial<Record<MessageKey, string>>> = { en, hi, ur, es };

/** Inline in <head>: sets lang/dir before first paint from the last language used here. */
export const LANG_BOOT_SCRIPT = `(function(){try{var l=localStorage.getItem("${LANG_KEY}");if(l&&/^(en|hi|ur|es)$/.test(l)){document.documentElement.lang=l;document.documentElement.dir=l==="ur"?"rtl":"ltr";}}catch(e){}})();`;

function isLang(v: unknown): v is LangCode {
  return v === "en" || v === "hi" || v === "ur" || v === "es";
}

let current: LangCode = "en";
const listeners = new Set<() => void>();
let booted = false;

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
  return current;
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
  if (next === current) return;
  current = next;
  listeners.forEach((l) => l());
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

/** Look up a message and fill {placeholders}. */
export function translate(lang: LangCode, key: MessageKey, vars?: Record<string, string | number>): string {
  let text = CATALOGUES[lang][key] ?? en[key];
  if (vars) for (const [k, v] of Object.entries(vars)) text = text.split(`{${k}}`).join(String(v));
  return text;
}

function subscribe(cb: () => void): () => void {
  listeners.add(cb);
  return () => listeners.delete(cb);
}

/** `t("key")` in the current language; re-renders when the language changes. */
export function useT(): { t: (key: MessageKey, vars?: Record<string, string | number>) => string; lang: LangCode } {
  const lang = useSyncExternalStore(subscribe, getLanguage, () => "en" as LangCode);
  return { t: (key, vars) => translate(lang, key, vars), lang };
}

/** For callbacks and effects: translate in the language shown right now. */
export function tr(key: MessageKey, vars?: Record<string, string | number>): string {
  return translate(getLanguage(), key, vars);
}
