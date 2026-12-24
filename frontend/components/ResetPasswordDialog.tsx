"use client";

/* US-57: an administrator resets someone's password, either with a one-time
   link or by setting a new password the user must replace at sign-in. Used by
   the Super Admin (Users) and College Admins (Student records). */
import { useState } from "react";
import { api } from "@/lib/api";
import { tokenLink } from "@/lib/urlToken";
import { tr } from "@/lib/i18n";
import { Alert, Button, Dialog, Field, Input, Textarea } from "./ui";

type Result = { method: "link" | "set_by_admin"; email_sent: boolean; sent_to?: string; token?: string; expires_at?: string };

/** 12 characters without look-alikes (0/O, 1/l/I). */
function randomPassword(): string {
  const chars = "ABCDEFGHJKMNPQRSTUVWXYZabcdefghjkmnpqrstuvwxyz23456789";
  const out: string[] = [];
  while (out.length < 12) {
    const [n] = crypto.getRandomValues(new Uint8Array(1));
    if (n < 256 - (256 % chars.length)) out.push(chars[n % chars.length]);
  }
  return out.join("");
}

export function ResetPasswordDialog({
  path, name, onClose,
}: {
  /** The reset endpoint for this user. */
  path: string;
  name: string;
  onClose: () => void;
}) {
  const [method, setMethod] = useState<"link" | "set">("link");
  const [password, setPassword] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<Result | null>(null);

  async function submit() {
    setBusy(true);
    setError(null);
    try {
      setResult(
        await api<Result>(path, {
          method: "POST",
          body: { reason: reason.trim(), ...(method === "set" ? { new_password: password } : {}) },
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("adminReset.failed"));
    } finally {
      setBusy(false);
    }
  }

  if (result) {
    return (
      <Dialog open onClose={onClose} title={tr("adminReset.doneTitle", { name })}
        actions={<Button onClick={onClose}>{tr("adminReset.done")}</Button>}>
        <div className="stack gap-3">
          <Alert tone="success">{tr("adminReset.oldStopped")}</Alert>
          {result.method === "set_by_admin" ? (
            <>
              <p style={{ margin: 0 }}>{tr("adminReset.givePassword")}</p>
              <Input readOnly value={password} aria-label={tr("adminReset.newPassword")} />
            </>
          ) : result.token ? (
            <>
              <p style={{ margin: 0 }}>{tr("adminReset.giveLink")}</p>
              <Input readOnly value={tokenLink("/reset-password", result.token)} aria-label={tr("adminReset.link")} />
            </>
          ) : (
            <p style={{ margin: 0 }}>{tr("adminReset.linkEmailed", { sent_to: result.sent_to ?? "" })}</p>
          )}
        </div>
      </Dialog>
    );
  }

  const ready = reason.trim().length >= 3 && (method === "link" || password.length >= 8);
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminReset.title", { name })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={busy}>{tr("adminReset.cancel")}</Button>
          <Button variant="danger" loading={busy} disabled={!ready} onClick={() => void submit()}>{tr("adminReset.button")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p style={{ margin: 0 }}>{tr("adminReset.explain")}</p>
        <div className="stack gap-2" role="radiogroup" aria-label={tr("adminReset.how")}>
          <label className="row gap-2">
            <input type="radio" name="reset-method" checked={method === "link"} onChange={() => setMethod("link")} />
            {tr("adminReset.byLink")}
          </label>
          <label className="row gap-2">
            <input type="radio" name="reset-method" checked={method === "set"} onChange={() => setMethod("set")} />
            {tr("adminReset.bySetting")}
          </label>
        </div>
        {method === "set" && (
          <Field label={tr("adminReset.newPassword")} hint={tr("adminReset.newHint")}>
            <div className="row gap-2">
              <Input value={password} onChange={(e) => setPassword(e.target.value)} maxLength={128} autoComplete="off"
                spellCheck={false} aria-label={tr("adminReset.newPassword")} />
              <Button variant="secondary" onClick={() => setPassword(randomPassword())}>{tr("adminReset.generate")}</Button>
            </div>
          </Field>
        )}
        <Field label={tr("adminReset.reason")} hint={tr("adminReset.reasonHint")}>
          <Textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} aria-label={tr("adminReset.reason")} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
