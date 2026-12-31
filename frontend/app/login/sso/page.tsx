"use client";

/* US-53: Google and Microsoft send people back here. */
import Link from "next/link";
import { useCallback, useEffect, useRef, useState } from "react";
import { AuthLayout } from "@/components/AuthLayout";
import { rememberCollege } from "@/components/CollegePicker";
import { SecondFactorFields, secondFactorBody } from "@/components/SecondFactor";
import { Alert, Button, LoadingState } from "@/components/ui";
import { api, setToken } from "@/lib/api";
import { homeFor, safeNext } from "@/lib/loginRedirect";
import { takeBegun } from "@/lib/sso";
import { tr, useT } from "@/lib/i18n";

type Result = { access_token: string | null; mfa_ticket: string | null };
type Me = { roles: string[]; is_super_admin: boolean };

export default function SsoPage() {
  const { t } = useT();
  const started = useRef(false);
  const begun = useRef<ReturnType<typeof takeBegun>>(null);
  const [error, setError] = useState<string | null>(null);
  const [ticket, setTicket] = useState<string | null>(null);
  const [code, setCode] = useState({ value: "", recovery: false });
  const [busy, setBusy] = useState(false);

  const signedIn = useCallback(async (token: string) => {
    setToken(token);
    if (begun.current?.college) rememberCollege(begun.current.college);
    const me = await api<Me>("/auth/me");
    window.location.replace(safeNext(begun.current?.next) ?? homeFor(me));
  }, []);

  useEffect(() => {
    if (started.current) return; // a code works once
    started.current = true;
    const answer = new URLSearchParams(window.location.search);
    // The code goes out of the address and the history.
    window.history.replaceState(null, "", "/login/sso");
    begun.current = takeBegun();
    const given = answer.get("code");
    const state = answer.get("state");
    if (!given || !state || !begun.current) {
      // Cancelled there, or opened without having begun here.
      setError(tr("sso.notFinished"));
      return;
    }
    api<Result>("/auth/sso/finish", {
      method: "POST",
      auth: false,
      body: { code: given, state, ticket: begun.current.ticket },
    })
      .then((r) => (r.mfa_ticket ? setTicket(r.mfa_ticket) : signedIn(r.access_token!)))
      .catch((err) => setError(err instanceof Error ? err.message : tr("login.failed")));
  }, [signedIn]);

  async function submitCode(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const r = await api<Result>("/auth/sso/second-factor", {
        method: "POST",
        auth: false,
        body: { ticket, ...secondFactorBody(code) },
      });
      await signedIn(r.access_token!);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("login.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow="MasterMinds"
      title={t("login.title")}
      subtitle={ticket ? t("login.enterTotp") : t("sso.checking")}
      footer={<Link href="/login">{t("sso.back")}</Link>}
    >
      {ticket ? (
        <form className="stack gap-4" onSubmit={submitCode}>
          <SecondFactorFields code={code} onChange={setCode} />
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy}>{t("login.submit")}</Button>
        </form>
      ) : error ? (
        <Alert tone="error">{error}</Alert>
      ) : (
        <LoadingState label={t("sso.checking")} />
      )}
    </AuthLayout>
  );
}
