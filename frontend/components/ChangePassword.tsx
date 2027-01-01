"use client";

import { useState } from "react";
import { api } from "@/lib/api";
import { tr, useT } from "@/lib/i18n";
import { Alert, Button, Card, CardHeader, Field, Input, useToast } from "./ui";

/** The form alone: in a card (staff Security page) or under a line that opens (student home). */
export function PasswordForm({ onChanged }: { onChanged?: () => void } = {}) {
  const { t } = useT();
  const toast = useToast();
  const [current, setCurrent] = useState("");
  const [next, setNext] = useState("");
  const [confirm, setConfirm] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (next !== confirm) {
      setError(tr("password.mismatch"));
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/change", {
        method: "POST",
        body: { current_password: current, new_password: next },
      });
      setCurrent("");
      setNext("");
      setConfirm("");
      toast.push(tr("password.updated"), "success");
      onChanged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("password.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="card-pad stack gap-4" onSubmit={submit}>
      <Field label={t("password.current")}>
        <Input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} aria-label={t("password.current")} />
      </Field>
      <Field label={t("password.new")} hint={t("password.newHint")}>
        <Input type="password" autoComplete="new-password" minLength={8} required value={next} onChange={(e) => setNext(e.target.value)} aria-label={t("password.new")} />
      </Field>
      <Field label={t("password.confirm")}>
        <Input type="password" autoComplete="new-password" minLength={8} required value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label={t("password.confirm")} />
      </Field>
      {error && <Alert tone="error">{error}</Alert>}
      <div>
        <Button type="submit" loading={busy}>
          {t("password.submit")}
        </Button>
      </div>
    </form>
  );
}

/** Change your own password (US-52). */
export function PasswordCard(props: { onChanged?: () => void }) {
  const { t } = useT();
  return (
    <Card pad={false}>
      <CardHeader title={t("password.title")} />
      <PasswordForm {...props} />
    </Card>
  );
}
