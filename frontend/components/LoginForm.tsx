"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { api, setToken } from "@/lib/api";
import { AuthLayout } from "./AuthLayout";
import { CollegeCard, CollegeSearch, lookupCollege, rememberCollege, rememberedCollege, type College } from "./CollegePicker";
import { Alert, Button, Field, Input } from "./ui";
import { LANG_KEY, effectiveLanguage, setLanguage, tr, useT } from "@/lib/i18n";


/** True when the identifier is an email (staff); otherwise it is a roll number. */
export function isEmail(identifier: string): boolean {
  return identifier.includes("@");
}

/**
 * One sign-in form for everyone (US-47): email or roll number plus password.
 * A roll number also needs the college: from the college link (`?college=`),
 * the last college used on this device, or "Find your college" (US-48).
 * Super Admins get the MFA step.
 */
export function LoginForm({
  initialCollege = "",
  onSignedIn,
}: {
  initialCollege?: string;
  onSignedIn: () => void;
}) {
  const { t } = useT();
  const [identifier, setIdentifier] = useState("");
  const [college, setCollege] = useState<College | null>(null);
  const [collegeReady, setCollegeReady] = useState(false);
  const [password, setPassword] = useState("");
  const [totp, setTotp] = useState("");
  const [mfaNeeded, setMfaNeeded] = useState(false);
  const [useRecovery, setUseRecovery] = useState(false);
  const [recovery, setRecovery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expired, setExpired] = useState(false);

  useEffect(() => {
    setExpired(new URLSearchParams(window.location.search).get("expired") === "1");
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      const fromLink = initialCollege.trim();
      const code = fromLink || rememberedCollege();
      if (code) {
        const found = await lookupCollege(code);
        if (!active) return;
        if (found) setCollege(found);
        else if (fromLink) setError(tr("login.linkUnknown"));
        else rememberCollege(null); // remembered college is gone or disabled
      }
      if (active) setCollegeReady(true);
    })();
    return () => {
      active = false;
    };
  }, [initialCollege]);

  useEffect(() => {
    if (!college) return;
    let saved: string | null = null;
    try {
      saved = window.localStorage.getItem(LANG_KEY);
    } catch {
      saved = null;
    }
    setLanguage(effectiveLanguage(saved, college.enabled_languages, college.default_language));
  }, [college]);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!isEmail(identifier) && !college) {
      setError(tr("login.chooseCollege"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ access_token: string; mfa_required: boolean }>(
        "/auth/login",
        {
          method: "POST",
          auth: false,
          body: {
            ...(isEmail(identifier)
              ? { email: identifier.trim() }
              : { institution_code: college!.code, register_number: identifier.trim() }),
            password,
            ...(useRecovery && recovery.trim()
              ? { recovery_code: recovery.trim() }
              : totp.trim()
                ? { totp_code: totp.trim() }
                : {}),
          },
        },
      );
      if (res.mfa_required) {
        setMfaNeeded(true);
        setError(tr("login.enterTotp"));
        return;
      }
      setToken(res.access_token);
      if (!isEmail(identifier) && college) rememberCollege(college.code);
      setPassword("");
      setTotp("");
      setRecovery("");
      onSignedIn();
    } catch (err) {
      const message = err instanceof Error ? err.message : tr("login.failed");
      // The API intentionally returns 401 after validating the password when
      // MFA is enabled but no TOTP code was supplied. Reveal the code field
      // for that response so the user can retry without changing the API
      // authentication contract or weakening password verification.
      if (message.toLowerCase().includes("mfa code required")) {
        setMfaNeeded(true);
        setError(tr("login.enterTotp"));
      } else if (message === "Invalid credentials") {
        setError(tr("login.incorrect")); // older API wording
      } else {
        setError(message);
      }
    } finally {
      setBusy(false);
    }
  }

  const rollNumber = identifier.trim() !== "" && !isEmail(identifier);
  const label = college ? t("login.rollNumber") : t("login.emailOrRoll");

  return (
    <AuthLayout
      eyebrow="MasterMinds"
      title={t("login.title")}
      subtitle={college ? t("login.subtitleCollege") : t("login.subtitle")}
      footer={
        <>
          <Link href="/forgot-password">{t("login.forgot")}</Link> · {t("login.newStudent")}{" "}
          <Link href="/student/register">{t("login.register")}</Link>
        </>
      }
    >
      <form className="stack gap-4" onSubmit={submit}>
        {college && (
          <CollegeCard
            college={college}
            onChange={() => {
              setCollege(null);
              rememberCollege(null);
              setError(null);
            }}
          />
        )}
        <Field label={label}>
          <Input
            autoComplete="username"
            autoCapitalize="none"
            spellCheck={false}
            required
            value={identifier}
            aria-label={label}
            onChange={(e) => setIdentifier(e.target.value)}
            placeholder={college ? t("login.rollPlaceholder") : t("login.identifierPlaceholder")}
          />
        </Field>
        {!college && collegeReady && rollNumber && (
          <CollegeSearch
            onPick={(c) => {
              setCollege(c);
              setError(null);
            }}
          />
        )}
        <Field label={t("login.password")}>
          <Input
            type="password"
            autoComplete="current-password"
            required
            value={password}
            aria-label={t("login.password")}
            onChange={(e) => setPassword(e.target.value)}
            placeholder="••••••••"
          />
        </Field>
        {mfaNeeded && !useRecovery && (
          <Field label={t("login.totp")} hint={t("login.totpHint")}>
            <Input
              inputMode="numeric"
              autoComplete="one-time-code"
              value={totp}
              aria-label={t("login.totp")}
              onChange={(e) => setTotp(e.target.value)}
              placeholder="123456"
            />
          </Field>
        )}
        {mfaNeeded && useRecovery && (
          <Field label={t("login.recovery")} hint={t("login.recoveryHint")}>
            <Input
              autoComplete="off"
              value={recovery}
              aria-label={t("login.recovery")}
              onChange={(e) => setRecovery(e.target.value)}
              placeholder="abcde-12345"
              className="mono"
            />
          </Field>
        )}
        {mfaNeeded && (
          <button
            type="button"
            className="link-button text-sm"
            style={{ width: "fit-content" }}
            onClick={() => {
              setUseRecovery((v) => !v);
              setError(null);
            }}
          >
            {useRecovery ? t("login.useApp") : t("login.useRecovery")}
          </button>
        )}
        {expired && !error && <Alert tone="info">{t("login.sessionExpired")}</Alert>}
        {error && <Alert tone={mfaNeeded ? "info" : "error"}>{error}</Alert>}
        <Button type="submit" block loading={busy} size="lg">
          {t("login.submit")}
        </Button>
      </form>
    </AuthLayout>
  );
}
