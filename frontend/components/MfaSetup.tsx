"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import { Alert, Button, Card, CardHeader, Field, Input, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

/** Shows single-use recovery codes once, with copy and download (US-05). */
export function RecoveryCodes({ codes, onDone, doneLabel = tr("mfaSetup.done") }: { codes: string[]; onDone: () => void; doneLabel?: string }) {
  const toast = useToast();
  const [saved, setSaved] = useState(false);
  const text = `MasterMinds recovery codes\nEach code works once. Keep them somewhere safe.\n\n${codes.join("\n")}\n`;

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      toast.push(tr("mfaSetup.recoveryCodesCopied"), "success");
    } catch {
      toast.push(tr("mfaSetup.couldNotCopySelectThe"), "error");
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
        {tr("mfaSetup.saveTheseRecoveryCodesNow")}
      </Alert>
      <ul
        aria-label={tr("mfaSetup.recoveryCodes")}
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
        <Button variant="secondary" size="sm" onClick={copy}>{tr("mfaSetup.copyCodes")}</Button>
        <Button variant="secondary" size="sm" onClick={download}>{tr("mfaSetup.downloadTxt")}</Button>
      </div>
      <label className="row gap-2 text-sm">
        <input type="checkbox" checked={saved} onChange={(e) => setSaved(e.target.checked)} />{" "}{tr("mfaSetup.iHaveSavedMyRecovery")}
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
      setError(err instanceof Error ? err.message : tr("mfaSetup.couldNotStartMfaSetup"));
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
      toast.push(tr("mfaSetup.multiFactorAuthenticationEnabled"), "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("mfaSetup.couldNotEnableMfa"));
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
      toast.push(tr("mfaSetup.newRecoveryCodesCreatedThe"), "success");
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("mfaSetup.couldNotCreateNewCodes"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card pad={false}>
      <CardHeader title={tr("mfaSetup.multiFactorAuthentication")} action={<Icon.Shield size={18} />} />
      <div className="card-pad stack gap-4">
        {codes ? (
          <RecoveryCodes
            codes={codes}
            doneLabel={onEnabled ? tr("mfaSetup.continueToMasterminds") : tr("mfaSetup.done")}
            onDone={() => {
              setCodes(null);
              onEnabled?.();
            }}
          />
        ) : enabled ? (
          <>
            <Alert tone="success">{tr("mfaSetup.mfaIsEnabledOnYour")}</Alert>
            {regenerating ? (
              <form className="stack gap-3" onSubmit={regenerate}>
                <Field label={tr("mfaSetup.authenticatorCode")} hint={tr("mfaSetup.creatingNewCodesMakesAll")}>
                  <Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" aria-label={tr("mfaSetup.authenticatorCode")} />
                </Field>
                {error && <Alert tone="error">{error}</Alert>}
                <div className="row gap-2">
                  <Button type="submit" loading={busy} disabled={!code.trim()}>{tr("mfaSetup.createNewCodes")}</Button>
                  <Button variant="ghost" onClick={() => setRegenerating(false)}>{tr("mfaSetup.cancel")}</Button>
                </div>
              </form>
            ) : (
              <div>
                <Button variant="secondary" size="sm" onClick={() => { setError(null); setRegenerating(true); }}>
                  {tr("mfaSetup.newRecoveryCodes")}
                </Button>
              </div>
            )}
          </>
        ) : !setup ? (
          <>
            <p className="muted text-sm">
              {tr("mfaSetup.superAdminsMustProtectTheir")}
            </p>
            <div>
              <Button onClick={begin} loading={busy}>
                {tr("mfaSetup.setUpAuthenticator")}
              </Button>
            </div>
          </>
        ) : (
          <form className="stack gap-4" onSubmit={enable}>
            <Field label={tr("mfaSetup.secretKey")} hint={tr("mfaSetup.addThisToYourAuthenticator")}>
              <Input readOnly value={setup.secret} className="mono" onFocus={(e) => e.currentTarget.select()} aria-label={tr("mfaSetup.secretKey")} />
            </Field>
            <Field label={tr("mfaSetup.otpauthUri")}>
              <Input readOnly value={setup.otpauth_uri} className="mono text-xs" onFocus={(e) => e.currentTarget.select()} aria-label={tr("mfaSetup.otpauthUri")} />
            </Field>
            <Field label={tr("mfaSetup.verificationCode")} hint={tr("mfaSetup.enterThe6DigitCode")}>
              <Input inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} placeholder="123456" aria-label={tr("mfaSetup.verificationCode")} />
            </Field>
            {error && <Alert tone="error">{error}</Alert>}
            <div>
              <Button type="submit" loading={busy} disabled={!code.trim()}>
                {tr("mfaSetup.enableMfa")}
              </Button>
            </div>
          </form>
        )}
        {error && !setup && !regenerating && <Alert tone="error">{error}</Alert>}
      </div>
    </Card>
  );
}
