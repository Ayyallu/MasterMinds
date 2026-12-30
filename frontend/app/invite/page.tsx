"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import { api, getToken, signOutSession } from "@/lib/api";
import { takeUrlToken } from "@/lib/urlToken";
import { AuthLayout } from "@/components/AuthLayout";
import { Alert, Button, Field, Input, LoadingState } from "@/components/ui";
import { tr } from "@/lib/i18n";

/** Keeps the invitation of this tab while the person signs in. */
const PENDING_KEY = "mm_invitation";
const BACK = `/login?next=${encodeURIComponent("/invite")}`;

function pending(value?: string | null): string {
  try {
    if (value === null) window.sessionStorage.removeItem(PENDING_KEY);
    else if (value) window.sessionStorage.setItem(PENDING_KEY, value);
    return window.sessionStorage.getItem(PENDING_KEY) ?? "";
  } catch {
    return "";
  }
}

type Me = { full_name: string; email: string | null };
type Joined = { college: string; role: string };

export default function AcceptInvitationPage() {
  const [linked, setLinked] = useState(false);
  const [token, setToken] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [done, setDone] = useState(false);
  // A person with an account joins the college with it.
  const [account, setAccount] = useState<Me | null>(null);
  const [checking, setChecking] = useState(false);
  const [joined, setJoined] = useState<Joined | null>(null);

  const loadAccount = useCallback(async () => {
    setChecking(true);
    setError(null);
    try {
      setAccount(await api<Me>("/auth/me"));
    } catch (err) {
      // An ended session goes to sign-in by itself and comes back here.
      setError(err instanceof Error ? err.message : tr("invite.couldNotAcceptTheInvitation"));
    } finally {
      setChecking(false);
    }
  }, []);

  useEffect(() => {
    const fromLink = takeUrlToken();
    if (fromLink) {
      pending(null); // a new link, not the one kept while signing in
      setToken(fromLink);
      setLinked(true);
      return;
    }
    const kept = pending();
    if (!kept) return;
    setToken(kept);
    setLinked(true);
    if (getToken()) void loadAccount();
  }, [loadAccount]);

  function withMyAccount() {
    pending(token.trim());
    if (getToken()) void loadAccount();
    else window.location.assign(BACK);
  }

  async function otherAccount() {
    setBusy(true);
    await signOutSession();
    window.location.assign(BACK);
  }

  async function join() {
    setBusy(true);
    setError(null);
    try {
      setJoined(await api<Joined>("/invitations/accept-signed-in", { method: "POST", body: { token: token.trim() } }));
      pending(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("invite.couldNotAcceptTheInvitation"));
    } finally {
      setBusy(false);
    }
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (password !== confirm) {
      setError(tr("invite.theTwoPasswordsDontMatch"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/invitations/accept", {
        method: "POST",
        auth: false,
        body: { token: token.trim(), full_name: fullName.trim(), password },
      });
      pending(null);
      setDone(true);
      setPassword("");
      setConfirm("");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("invite.couldNotAcceptTheInvitation"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <AuthLayout
      eyebrow={tr("invite.invitation")}
      title={tr("invite.joinYourInstitution")}
      subtitle={account ? undefined : tr("invite.setYourNameAndA")}
    >
      {joined ? (
        <div className="stack gap-4">
          <Alert tone="success">{tr("invite.joined", { college: joined.college })}</Alert>
          <a className="btn btn-primary btn-lg btn-block" href={joined.role === "student" ? "/student" : "/admin"}>{tr("invite.continue")}</a>
        </div>
      ) : done ? (
        <div className="stack gap-4">
          <Alert tone="success">{tr("invite.yourAccountIsReadySign")}</Alert>
          <div className="row gap-3 wrap">
            <Link className="btn btn-primary" href="/login">{tr("invite.signIn")}</Link>
          </div>
        </div>
      ) : checking ? (
        <LoadingState />
      ) : account ? (
        <div className="stack gap-4">
          <p style={{ margin: 0 }}>
            {tr("invite.signedInAs", { name: account.email ? `${account.full_name} (${account.email})` : account.full_name })}
          </p>
          {error && <Alert tone="error">{error}</Alert>}
          <Button block size="lg" loading={busy} onClick={() => void join()}>{tr("invite.joinWithThis")}</Button>
          <Button block variant="secondary" disabled={busy} onClick={() => void otherAccount()}>{tr("invite.otherAccount")}</Button>
          <Button block variant="ghost" disabled={busy} onClick={() => { setAccount(null); setError(null); }}>{tr("invite.newAccount")}</Button>
        </div>
      ) : (
        <form className="stack gap-4" onSubmit={submit}>
          {!linked && (
            <Field label={tr("invite.invitationCode")} hint={tr("invite.pasteTheCodeFromYour")}>
              <Input required value={token} onChange={(e) => setToken(e.target.value)} className="mono" aria-label={tr("invite.invitationCode")} />
            </Field>
          )}
          <Field label={tr("invite.fullName")}>
            <Input required maxLength={255} autoComplete="name" value={fullName} onChange={(e) => setFullName(e.target.value)} aria-label={tr("invite.fullName")} />
          </Field>
          <Field label={tr("invite.password")} hint={tr("invite.useAtLeast8Characters")}>
            <Input type="password" minLength={8} required autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} aria-label={tr("invite.password")} />
          </Field>
          <Field label={tr("invite.confirmPassword")}>
            <Input type="password" minLength={8} required autoComplete="new-password" value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label={tr("invite.confirmPassword")} />
          </Field>
          {error && <Alert tone="error">{error}</Alert>}
          <Button type="submit" block size="lg" loading={busy} disabled={!token.trim()}>
            {tr("invite.activateAccount")}
          </Button>
          <Button type="button" block variant="secondary" disabled={busy || !token.trim()} onClick={withMyAccount}>
            {tr("invite.haveAccount")}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}
