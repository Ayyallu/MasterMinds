"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import { Alert, Button, Card, CardHeader, Field, Input, useToast } from "@/components/ui";

/** Shows single-use recovery codes once, with copy and download (US-05). */
export function RecoveryCodes({ codes, onDone, doneLabel = "Done" }: { codes: string[]; onDone: () => void; doneLabel?: string }) {
  const toast = useToast();
  const [saved, setSaved] = useState(false);
  const text = `MasterMinds recovery codes\nEach code works once. Keep them somewhere safe.\n\n${codes.join("\n")}\n`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      toast.push("Recovery codes copied.", "success");
    } catch {
      toast.push("Could not copy. Select the codes and copy them manually.", "error");
    }
  }

  function download() {
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = "masterminds-recovery-codes.txt";
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="stack gap-4">
      <Alert tone="warning">
        Save these recovery codes now. They are shown only once. Each code signs you in once if you lose your authenticator.
      </Alert>
      <ul
        aria-label="Recovery codes"
        className="mono"
        style={{ display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: "var(--s-2)", listStyle: "none", padding: 0, margin: 0 }}
      >
        {codes.map((c) => (
          <li key={c} style={{ padding: "var(--s-2)", border: "1px solid var(--border)", borderRadius: "var(--radius-sm, 6px)", textAlign: "center" }}>
            {c}
          </li>
        ))}
      </ul>
      <div className="row gap-2 wrap">
        <Button variant="secondary" size="sm" onClick={copy}>Copy codes</Button>
        <Button variant="secondary" size="sm" onClick={download}>Download .txt</Button>
      </div>
      <label className="row gap-2 text-sm">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} /> I have saved my recovery codes
      </label>
      <div>
        <Button onClick={onDone} disabled={!saved}>{doneLabel}</Button>
      </div>
    </div>
  );
}

/**
 * Authenticator setup for Super Admins. Used on the Security page and as the
 * only screen a Super Admin sees until MFA is on.
 */
export function MfaCard({ enabled: initiallyEnabled, onEnabled }: { enabled: boolean; onEnabled?: () => void }) {
  const toast = useToast();
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null);
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [enabled, setEnabled] = useState(initiallyEnabled);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [regenerating, setRegenerating] = useState(false);

  async function begin() {
    setBusy(true);
    setError(null);
    try {
      setSetup(await api("/auth/mfa/setup", { method: "POST" }));
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not start MFA setup.");
    } finally {
      setBusy(false);
    }
  }

  async function enable(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ recovery_codes: string[] }>("/auth/mfa/enable", { method: "POST", body: { totp_code: code.trim() } });
      setEnabled(true);
      setSetup(null);
      setCode("");
      setCodes(res.recovery_codes);
      toast.push("Multi-factor authentication enabled.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not enable MFA.");
    } finally {
      setBusy(false);
    }
  }

  async function regenerate(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ recovery_codes: string[] }>("/auth/mfa/recovery-codes", { method: "POST", body: { totp_code: code.trim() } });
      setCode("");
      setRegenerating(false);
      setCodes(res.recovery_codes);
      toast.push("New recovery codes created. The old ones no longer work.", "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not create new codes.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader title="Multi-factor authentication" action={<Icon.Shield size={18} />} />
      <div className="card-pad stack gap-4">
        {codes ? (
          <RecoveryCodes
            codes={codes}
            doneLabel={onEnabled ? "Continue to MasterMinds" : "Done"}
            onDone={() => {
              setCodes(null);
              onEnabled?.();
            }}
          />
        ) : enabled ? (
          <>
            <Alert tone="success">MFA is enabled on your account.</Alert>
            {regenerating ? (
              <form className="stack gap-3" onSubmit={regenerate}>
                <Field label="Authenticator code" hint="Creating new codes makes all old recovery codes stop working.">
                  <Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" aria-label="Authenticator code" />
                </Field>
                {error && <Alert tone="error">{error}</Alert>}
                <div className="row gap-2">
                  <Button type="submit" loading={busy} disabled={!code.trim()}>Create new codes</Button>
                  <Button variant="ghost" onClick={() => setRegenerating(false)}>Cancel</Button>
                </div>
              </form>
            ) : (
              <div>
                <Button variant="secondary" size="sm" onClick={() => { setError(null); setRegenerating(true); }}>
                  New recovery codes
                </Button>
              </div>
            )}
          </>
        ) : !setup ? (
          <>
            <p className="muted text-sm">
              Super Admins must protect their account with a time-based one-time password (TOTP) from an
              authenticator app. You will also get recovery codes in case you lose your phone.
            </p>
            <div>
              <Button onClick={begin} loading={busy}>
                Set up authenticator
              </Button>
            </div>
          </>
        ) : (
          <form className="stack gap-4" onSubmit={enable}>
            <Field label="Secret key" hint="Add this to your authenticator app, or use the URI below.">
              <Input readOnly value={setup.secret} className="mono" onFocus={(e) => e.currentTarget.select()} aria-label="Secret key" />
            </Field>
            <Field label="otpauth URI">
              <Input readOnly value={setup.otpauth_uri} className="mono text-xs" onFocus={(e) => e.currentTarget.select()} aria-label="otpauth URI" />
            </Field>
            <Field label="Verification code" hint="Enter the 6-digit code to confirm.">
              <Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" aria-label="Verification code" />
            </Field>
            {error && <Alert tone="error">{error}</Alert>}
            <div>
              <Button type="submit" loading={busy} disabled={!code.trim()}>
                Enable MFA
              </Button>
            </div>
          </form>
        )}
        {error && !setup && !regenerating && <Alert tone="error">{error}</Alert>}
      </div>
    </Card>
  );
}
