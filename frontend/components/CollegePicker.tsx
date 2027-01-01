"use client";

import { useEffect, useState } from "react";
import { API_BASE_URL, api } from "@/lib/api";
import { Icon } from "./icons";
import { Field, Input } from "./ui";
import { tr, useT } from "@/lib/i18n";

/** What the public lookup returns for an active college (US-48). */
export type College = {
  code: string;
  name: string;
  city: string | null;
  has_logo: boolean;
  /** The college's screen languages, so sign-in can show its default. */
  default_language?: string;
  enabled_languages?: string[];
};

const STORE_KEY = "mm_last_college";

export function rememberedCollege(): string | null {
  try {
    return window.localStorage.getItem(STORE_KEY);
  } catch {
    return null;
  }
}

export function rememberCollege(code: string | null): void {
  try {
    if (code) window.localStorage.setItem(STORE_KEY, code);
    else window.localStorage.removeItem(STORE_KEY);
  } catch {
    /* private mode: nothing to remember */
  }
}

export async function lookupCollege(code: string): Promise<College | null> {
  try {
    return await api<College>(`/public/colleges/${encodeURIComponent(code)}`, { auth: false });
  } catch {
    return null;
  }
}

function Logo({ college, size }: { college: College; size: number }) {
  return college.has_logo ? (
    // eslint-disable-next-line @next/next/no-img-element
    <img
      src={`${API_BASE_URL}/public/colleges/${encodeURIComponent(college.code)}/logo`}
      alt=""
      width={size}
      height={size}
      style={{ objectFit: "contain", borderRadius: 8, flexShrink: 0 }}
    />
  ) : (
    <span className="inst-logo inst-logo-fallback" style={{ width: size, height: size, borderRadius: Math.round(size * 0.28) }} aria-hidden="true">
      <Icon.GraduationCap size={Math.round(size * 0.55)} />
    </span>
  );
}

/** The chosen college, with a way to change it. */
export function CollegeCard({ college, onChange }: { college: College; onChange: () => void }) {
  const { t } = useT();
  return (
    <div className="row gap-3" style={{ alignItems: "center" }} aria-label={t("picker.yourCollege")}>
      <Logo college={college} size={44} />
      <div className="grow" style={{ minWidth: 0 }}>
        <div className="strong">{college.name}</div>
        {college.city && <div className="muted text-sm">{college.city}</div>}
      </div>
      <button type="button" className="link-button text-sm" onClick={onChange}>
        {t("picker.notYours")}
      </button>
    </div>
  );
}

/** "Find your college": name, city or code, from 3 letters. */
export function CollegeSearch({ onPick }: { onPick: (c: College) => void }) {
  const { t } = useT();
  const [term, setTerm] = useState("");
  const [results, setResults] = useState<College[]>([]);
  const [searching, setSearching] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    const q = term.trim();
    if (q.length < 3) {
      setResults([]);
      setNote(null);
      return;
    }
    let active = true;
    const timer = window.setTimeout(async () => {
      setSearching(true);
      try {
        const rows = await api<College[]>(`/public/colleges?q=${encodeURIComponent(q)}`, { auth: false });
        if (!active) return;
        setResults(rows);
        setNote(rows.length ? null : tr("picker.noMatch"));
      } catch (err) {
        if (active) setNote(err instanceof Error ? err.message : tr("picker.failed"));
      } finally {
        if (active) setSearching(false);
      }
    }, 250);
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [term]);

  return (
    <Field label={t("picker.find")} hint={t("picker.findHint")}>
      <Input
        value={term}
        onChange={(e) => setTerm(e.target.value)}
        aria-label={t("picker.find")}
        autoComplete="off"
        placeholder={t("picker.placeholder")}
      />
      {searching && <p className="muted text-sm">{t("picker.searching")}</p>}
      {note && !searching && <p className="muted text-sm">{note}</p>}
      {results.length > 0 && (
        <ul className="stack gap-2" style={{ listStyle: "none", padding: 0, margin: 0 }} aria-label={t("picker.matches")}>
          {results.map((c) => (
            <li key={c.code}>
              <button
                type="button"
                className="btn btn-secondary btn-block"
                style={{ justifyContent: "flex-start", textAlign: "start", gap: "var(--s-3)" }}
                onClick={() => onPick(c)}
                aria-label={c.city ? `${c.name}, ${c.city}` : c.name}
              >
                <Logo college={c} size={28} />
                <span>
                  {c.name}
                  {c.city && <span className="muted"> · {c.city}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </Field>
  );
}
