"use client";

/* US-59: AI provider keys. The Super Admin manages the platform's keys; a
   College Admin manages the college's own. A saved key is never shown again. */
import Link from "next/link";
import { useId, useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { Icon } from "./icons";
import {
  Alert, AsyncView, Badge, Button, Card, CardHeader, ConfirmDialog, Dialog, Field, Input, Table, useAsync, useToast,
} from "./ui";

export type ProviderKey = {
  provider: string;
  label: string;
  default_model: string;
  saved: boolean;
  last4: string | null;
  model: string | null;
  /** US-63: null = the chatbot uses the same model. */
  chat_model?: string | null;
  /** US-135: null = scanned pages are read by the same model. */
  scan_model?: string | null;
  in_use: boolean;
  test_ok: boolean | null;
};

export type KeysState = {
  can_save: boolean;
  active: { provider: string; model: string; configured: boolean; source: "college" | "platform" | "server" };
  keys: ProviderKey[];
  allowed?: boolean;
  active_priced?: boolean;
  chat_available?: boolean;
  chat_priced?: boolean;
  scan_priced?: boolean;
  colleges?: {
    institution_id: number; name: string; code: string; allowed: boolean; provider: string | null; model: string | null;
  }[];
};

type TestResult = { ok: boolean; message: string | null };

const errorText = (err: unknown) => (err instanceof Error ? err.message : tr("aiKeys.failed"));

export function AiKeys({ base, college, children }: {
  /** /admin/ai/keys or /institutions/{id}/ai/keys */
  base: string;
  college: boolean;
  children?: (state: KeysState, reload: () => Promise<unknown>) => React.ReactNode;
}) {
  const toast = useToast();
  const state = useAsync<KeysState>(() => api<KeysState>(base), [base]);
  const [editing, setEditing] = useState<ProviderKey | null>(null);
  const [removing, setRemoving] = useState<ProviderKey | null>(null);
  const [testing, setTesting] = useState<string | null>(null);
  const [tested, setTested] = useState<(TestResult & { label: string }) | null>(null);
  const [busy, setBusy] = useState(false);

  async function test(k: ProviderKey) {
    setTesting(k.provider);
    setTested(null);
    try {
      const r = await api<TestResult>(`${base}/${k.provider}/test`, { method: "POST" });
      setTested({ ...r, label: k.label });
      await state.reload();
    } catch (err) {
      setTested({ ok: false, message: errorText(err), label: k.label });
    } finally {
      setTesting(null);
    }
  }

  async function remove() {
    if (!removing) return;
    setBusy(true);
    try {
      await api(`${base}/${removing.provider}`, { method: "DELETE" });
      toast.push(tr("aiKeys.removed", { label: removing.label }), "success");
      setTested(null);
      await state.reload();
    } catch (err) {
      toast.push(errorText(err), "error");
    } finally {
      setBusy(false);
      setRemoving(null);
    }
  }

  return (
    <>
      <AsyncView state={state}>
        {(s) => {
          const blocked = college && s.allowed === false;
          const activeLabel = s.keys.find((k) => k.provider === s.active.provider)?.label ?? s.active.provider;
          return (
            <div className="stack gap-4">
              {blocked && <Alert tone="info">{tr("aiKeys.notAllowed")}</Alert>}
              {!blocked && !s.can_save && (
                <Alert tone="warning">{college ? tr("aiKeys.notReadyCollege") : tr("aiKeys.notReady")}</Alert>
              )}
              <Card>
                <div className="stack gap-2">
                  <span className="muted text-sm">{tr("aiKeys.nowUsing")}</span>
                  <span className="row wrap gap-2" data-testid="ai-active">
                    {s.active.provider === "mock" ? (
                      <strong>{tr("aiKeys.demo")}</strong>
                    ) : (
                      <>
                        <strong>{activeLabel}</strong>
                        <span className="mono break-any">{s.active.model}</span>
                      </>
                    )}
                    <Badge tone={s.active.source === "college" ? "success" : "neutral"}>
                      {s.active.source === "college"
                        ? tr("aiKeys.sourceCollege")
                        : college
                          ? tr("aiKeys.sourceShared")
                          : s.active.source === "platform"
                            ? tr("aiKeys.sourcePortal")
                            : tr("aiKeys.sourceServer")}
                    </Badge>
                  </span>
                  {s.chat_available && s.chat_priced === false && (
                    <Alert tone="warning">
                      {tr("aiKeys.noChatPrice")} <Link href="/admin/ai-budgets">{tr("aiKeys.addPrice")}</Link>
                    </Alert>
                  )}
                  {s.active_priced !== false && s.scan_priced === false && (
                    <Alert tone="warning">
                      {tr("aiKeys.noScanPrice")} <Link href="/admin/ai-budgets">{tr("aiKeys.addPrice")}</Link>
                    </Alert>
                  )}
                  {s.active_priced === false && (
                    <Alert tone="warning">
                      {tr("aiKeys.noPrice")} <Link href="/admin/ai-budgets">{tr("aiKeys.addPrice")}</Link>
                    </Alert>
                  )}
                </div>
              </Card>

              {tested && (
                <Alert tone={tested.ok ? "success" : "error"}>
                  {tested.ok
                    ? tr("aiKeys.testOk", { label: tested.label })
                    : tr("aiKeys.testFailed", { label: tested.label, message: tested.message ?? "" })}
                </Alert>
              )}

              <Card pad={false}>
                <CardHeader title={college ? tr("aiKeys.ownKeys") : tr("aiKeys.platformKeys")} />
                <Table columns={[tr("aiKeys.provider"), tr("aiKeys.key"), tr("aiKeys.model"), tr("aiKeys.status"), tr("aiKeys.actions")]}>
                  {s.keys.map((k) => (
                    <tr key={k.provider}>
                      <td className="strong">{k.label}</td>
                      <td>
                        {k.saved ? (
                          <span>{tr("aiKeys.endsIn", { last4: k.last4 ?? "" })}</span>
                        ) : (
                          <span className="muted">{tr("aiKeys.notAdded")}</span>
                        )}
                      </td>
                      <td>
                        <span className="mono break-any">{k.model ?? "-"}</span>
                        {s.chat_available && k.chat_model && (
                          <div className="muted text-sm break-any">{tr("aiKeys.chatUses", { model: k.chat_model })}</div>
                        )}
                        {k.scan_model && (
                          <div className="muted text-sm break-any">{tr("aiKeys.scanUses", { model: k.scan_model })}</div>
                        )}
                      </td>
                      <td>
                        <div className="row wrap gap-2">
                          {k.saved && (
                            <Badge tone={k.in_use && !blocked ? "success" : "neutral"}>
                              {k.in_use && !blocked ? tr("aiKeys.inUse") : tr("aiKeys.notInUse")}
                            </Badge>
                          )}
                          {k.test_ok === true && <Badge tone="success">{tr("aiKeys.works")}</Badge>}
                          {k.test_ok === false && <Badge tone="danger">{tr("aiKeys.lastTestFailed")}</Badge>}
                        </div>
                      </td>
                      <td>
                        <div className="row wrap gap-2">
                          {!blocked && (
                            <Button size="sm" variant="secondary" disabled={!s.can_save} onClick={() => setEditing(k)}
                              aria-label={k.saved ? tr("aiKeys.editFor", { label: k.label }) : tr("aiKeys.addFor", { label: k.label })}>
                              {k.saved ? tr("aiKeys.edit") : tr("aiKeys.add")}
                            </Button>
                          )}
                          {k.saved && !blocked && (
                            <Button size="sm" variant="ghost" loading={testing === k.provider} disabled={testing !== null}
                              onClick={() => test(k)} aria-label={tr("aiKeys.testFor", { label: k.label })}>
                              {tr("aiKeys.test")}
                            </Button>
                          )}
                          {k.saved && (
                            <Button size="sm" variant="ghost" onClick={() => setRemoving(k)}
                              aria-label={tr("aiKeys.removeFor", { label: k.label })}>
                              <Icon.Trash size={14} /> {tr("aiKeys.remove")}
                            </Button>
                          )}
                        </div>
                      </td>
                    </tr>
                  ))}
                </Table>
              </Card>
              {children?.(s, state.reload)}
            </div>
          );
        }}
      </AsyncView>

      {editing && (
        <KeyDialog
          base={base}
          item={editing}
          chat={state.data?.chat_available ?? false}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            const k = editing;
            setEditing(null);
            toast.push(tr("aiKeys.saved", { label: k.label }), "success");
            await state.reload();
            await test(k);
          }}
        />
      )}
      <ConfirmDialog
        open={removing !== null}
        onClose={() => setRemoving(null)}
        onConfirm={remove}
        title={tr("aiKeys.removeTitle", { label: removing?.label ?? "" })}
        message={
          !removing?.in_use ? tr("aiKeys.removeUnused") : college ? tr("aiKeys.removeCollege") : tr("aiKeys.removePlatform")
        }
        confirmLabel={tr("aiKeys.remove")}
        tone="danger"
        loading={busy}
      />
    </>
  );
}

function KeyDialog({ base, item, chat, onClose, onSaved }: {
  base: string;
  item: ProviderKey;
  chat: boolean;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const id = useId();
  const [key, setKey] = useState("");
  const [model, setModel] = useState(item.model ?? item.default_model);
  const [chatModel, setChatModel] = useState(item.chat_model ?? "");
  const [scanModel, setScanModel] = useState(item.scan_model ?? "");
  const [inUse, setInUse] = useState(item.saved ? item.in_use : true);
  const [models, setModels] = useState<string[] | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function loadModels() {
    setLoading(true);
    setError(null);
    try {
      const r = await api<{ models: string[] }>(`${base}/${item.provider}/models`, {
        method: "POST",
        body: { api_key: key.trim() || null },
      });
      setModels(r.models);
    } catch (err) {
      setError(errorText(err));
    } finally {
      setLoading(false);
    }
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!item.saved && !key.trim()) return setError(tr("aiKeys.enterKey"));
    if (!model.trim()) return setError(tr("aiKeys.enterModel"));
    setBusy(true);
    setError(null);
    try {
      await api(`${base}/${item.provider}`, {
        method: "PUT",
        body: {
          api_key: key.trim() || null, model: model.trim(), in_use: inUse,
          scan_model: scanModel.trim(),
          ...(chat ? { chat_model: chatModel.trim() } : {}),
        },
      });
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
      return;
    }
    await onSaved();
  }

  const hasKey = item.saved || key.trim() !== "";
  return (
    <Dialog open onClose={onClose} title={tr("aiKeys.dialogTitle", { label: item.label })}>
      <form className="stack gap-3" onSubmit={save}>
        <Field label={tr("aiKeys.apiKey")} htmlFor={`${id}-key`}
          hint={item.saved ? tr("aiKeys.keepHint", { last4: item.last4 ?? "" }) : tr("aiKeys.keyHint")}>
          <Input id={`${id}-key`} type="password" autoComplete="new-password" spellCheck={false} value={key}
            onChange={(e) => { setKey(e.target.value); setModels(null); }} />
        </Field>
        <Field label={tr("aiKeys.model")} htmlFor={`${id}-model`}
          hint={models ? tr("aiKeys.modelsFound", { n: models.length }) : tr("aiKeys.modelHint")}>
          <Input id={`${id}-model`} list={`${id}-models`} spellCheck={false} autoComplete="off" value={model}
            onChange={(e) => setModel(e.target.value)} />
          <datalist id={`${id}-models`}>{models?.map((m) => <option key={m} value={m} />)}</datalist>
        </Field>
        <div>
          <Button size="sm" variant="secondary" onClick={loadModels} loading={loading} disabled={!hasKey || busy}>
            {tr("aiKeys.loadModels")}
          </Button>
        </div>
        {chat && (
          <Field label={tr("aiKeys.chatModel")} htmlFor={`${id}-chat`} hint={tr("aiKeys.chatModelHint")}>
            <Input id={`${id}-chat`} list={`${id}-models`} spellCheck={false} autoComplete="off" value={chatModel}
              onChange={(e) => setChatModel(e.target.value)} />
          </Field>
        )}
        <Field label={tr("aiKeys.scanModel")} htmlFor={`${id}-scan`} hint={tr("aiKeys.scanModelHint")}>
          <Input id={`${id}-scan`} list={`${id}-models`} spellCheck={false} autoComplete="off" value={scanModel}
            onChange={(e) => setScanModel(e.target.value)} />
        </Field>
        <label className="row gap-2" style={{ alignItems: "center" }}>
          <input type="checkbox" checked={inUse} onChange={(e) => setInUse(e.target.checked)} />
          <span>{tr("aiKeys.useIt")}</span>
        </label>
        {error && <Alert tone="error">{error}</Alert>}
        <div className="dialog-actions">
          <Button variant="secondary" onClick={onClose} disabled={busy}>{tr("aiKeys.cancel")}</Button>
          <Button type="submit" loading={busy}>{tr("aiKeys.saveAndTest")}</Button>
        </div>
      </form>
    </Dialog>
  );
}

/** Super Admin: which colleges may use, or do use, their own key. */
export function CollegeOwnKeys({ state, reload }: { state: KeysState; reload: () => Promise<unknown> }) {
  const toast = useToast();
  const [busy, setBusy] = useState<number | null>(null);

  async function setAllowed(id: number, allowed: boolean) {
    setBusy(id);
    try {
      await api(`/admin/ai/keys/colleges/${id}`, { method: "PUT", body: { allowed } });
      await reload();
    } catch (err) {
      toast.push(errorText(err), "error");
    } finally {
      setBusy(null);
    }
  }

  const labels = Object.fromEntries(state.keys.map((k) => [k.provider, k.label]));
  return (
    <Card pad={false}>
      <CardHeader title={tr("aiKeys.colleges")} />
      <p className="muted text-sm card-pad" style={{ margin: 0 }}>{tr("aiKeys.collegesHint")}</p>
      <Table columns={[tr("aiKeys.college"), tr("aiKeys.ownKey"), tr("aiKeys.mayUse"), tr("aiKeys.actions")]}>
        {(state.colleges ?? []).map((c) => (
          <tr key={c.institution_id}>
            <td><span className="strong">{c.name}</span> <span className="muted mono text-sm">{c.code}</span></td>
            <td>
              {c.provider ? (
                <>{labels[c.provider] ?? c.provider} <span className="mono text-sm break-any">{c.model}</span></>
              ) : (
                <span className="muted">{tr("aiKeys.none")}</span>
              )}
            </td>
            <td><Badge tone={c.allowed ? "success" : "neutral"}>{c.allowed ? tr("aiKeys.allowed") : tr("aiKeys.off")}</Badge></td>
            <td>
              <Button size="sm" variant="secondary" loading={busy === c.institution_id} disabled={busy !== null}
                onClick={() => setAllowed(c.institution_id, !c.allowed)}
                aria-label={c.allowed ? tr("aiKeys.turnOffFor", { name: c.name }) : tr("aiKeys.allowFor", { name: c.name })}>
                {c.allowed ? tr("aiKeys.turnOff") : tr("aiKeys.allow")}
              </Button>
            </td>
          </tr>
        ))}
      </Table>
    </Card>
  );
}
