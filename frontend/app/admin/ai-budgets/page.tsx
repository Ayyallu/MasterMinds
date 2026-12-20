"use client";

import { useState, type FormEvent } from "react";
import { api } from "@/lib/api";
import { Icon } from "@/components/icons";
import {
  Alert,
  AsyncView,
  Badge,
  Button,
  Card,
  ConfirmDialog,
  Dialog,
  EmptyState,
  Field,
  Input,
  PageHeader,
  Table,
  Textarea,
  useAsync,
  useToast,
} from "@/components/ui";

type CollegeBudget = {
  institution_id: number;
  name: string;
  code: string;
  status: string;
  time_zone: string;
  monthly_budget_inr: string;
  topup_inr: string;
  effective_budget_inr: string;
  uses_default: boolean;
  month: string;
  spent_inr: string;
  reserved_inr: string;
  job_count: number;
};

type Overview = {
  default_college_budget_inr: string;
  active_provider: string;
  active_model: string;
  active_model_priced: boolean;
  colleges: CollegeBudget[];
};

type Price = {
  id: number;
  provider: string;
  model: string;
  input_inr_per_million: string;
  output_inr_per_million: string;
};

const MAX_BUDGET = 10_000_000;
const MAX_PRICE = 1_000_000;
const BUDGET_MSG = "Enter a budget between 0 and 10000000 rupees";
const TOPUP_MSG = "Enter a top-up between 0.01 and 10000000 rupees";
const REASON_MSG = "A reason is required";
const PRICE_MSG = "Enter a price between 0 and 1000000 rupees per million tokens";

const inr = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });
function rupees(value: string | number): string {
  return inr.format(Number(value));
}

function monthLabel(iso: string): string {
  const [y, m] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleDateString("en-IN", {
    month: "long",
    year: "numeric",
    timeZone: "UTC",
  });
}

/** Mirrors the server rule: a number from 0 to max with at most `places` decimals. */
function amountError(raw: string, max: number, places: number, msg: string): string | null {
  const text = raw.replace(/,/g, "").trim();
  const re = new RegExp(`^\\d+(\\.\\d{1,${places}})?$`);
  if (!re.test(text)) return msg;
  const n = Number(text);
  return n < 0 || n > max ? msg : null;
}

export default function AiBudgetsPage() {
  const toast = useToast();
  const overview = useAsync<Overview>(() => api<Overview>("/admin/ai/budgets"), []);
  const prices = useAsync<Price[]>(() => api<Price[]>("/admin/ai/prices"), []);

  const [defaultOpen, setDefaultOpen] = useState(false);
  const [editing, setEditing] = useState<CollegeBudget | null>(null);
  const [toppingUp, setToppingUp] = useState<CollegeBudget | null>(null);
  const [priceForm, setPriceForm] = useState<Price | "new" | null>(null);
  const [deleting, setDeleting] = useState<Price | null>(null);
  const [busy, setBusy] = useState(false);

  async function removePrice() {
    if (!deleting) return;
    setBusy(true);
    try {
      await api(`/admin/ai/prices/${deleting.id}`, { method: "DELETE" });
      toast.push(`Price for ${deleting.model} removed.`, "success");
      await Promise.all([prices.reload(), overview.reload()]);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : "Could not remove the price.", "error");
    } finally {
      setBusy(false);
      setDeleting(null);
    }
  }

  return (
    <>
      <PageHeader
        title="AI budgets"
        subtitle="Monthly AI budget for each college in rupees, the default for new colleges, and the price of each AI model."
      />

      <AsyncView state={overview}>
        {(o) => (
          <div className="stack gap-4">
            {!o.active_model_priced && (
              <Alert tone="warning">
                The active model <span className="mono">{o.active_provider} / {o.active_model}</span> has no price, so
                colleges cannot generate questions with it. Add a price below.
              </Alert>
            )}

            <Card>
              <div className="row between wrap gap-3">
                <div className="stack">
                  <span className="muted text-sm">Default budget for new colleges</span>
                  <span className="strong" style={{ fontSize: "1.4rem" }} data-testid="default-budget">
                    {rupees(o.default_college_budget_inr)} a month
                  </span>
                  <span className="muted text-xs">Changing it does not change colleges that already exist.</span>
                </div>
                <Button variant="secondary" onClick={() => setDefaultOpen(true)}>
                  <Icon.Pencil size={14} /> Change default
                </Button>
              </div>
            </Card>

            <Card pad={false}>
              <div className="card-header">
                <span className="card-title">College budgets</span>
                <span className="muted text-sm">Spend is for the current month in each college&apos;s time zone.</span>
              </div>
              {o.colleges.length === 0 ? (
                <EmptyState icon={<Icon.Building size={24} />} title="No colleges yet">
                  Colleges appear here once they are created.
                </EmptyState>
              ) : (
                <Table columns={["College", "Monthly budget", "Spent this month", "Jobs", "Actions"]}>
                  {o.colleges.map((c) => {
                    const budget = Number(c.effective_budget_inr);
                    const spent = Number(c.spent_inr) + Number(c.reserved_inr);
                    const pct = budget > 0 ? Math.round((spent / budget) * 100) : spent > 0 ? 100 : 0;
                    return (
                      <tr key={c.institution_id}>
                        <td>
                          <div className="stack">
                            <span className="strong">{c.name}</span>
                            <span className="muted text-xs mono">{c.code}</span>
                          </div>
                        </td>
                        <td>
                          {rupees(c.monthly_budget_inr)}
                          {c.uses_default && (
                            <span className="muted text-xs"> (default)</span>
                          )}
                          {Number(c.topup_inr) > 0 && (
                            <div className="muted text-xs">+ {rupees(c.topup_inr)} top-up this month</div>
                          )}
                        </td>
                        <td>
                          <div className="stack">
                            <span>
                              {rupees(c.spent_inr)}{" "}
                              <Badge tone={pct >= 100 ? "danger" : pct >= 80 ? "warning" : "neutral"}>{pct}%</Badge>
                            </span>
                            <span className="muted text-xs">
                              {monthLabel(c.month)}
                              {Number(c.reserved_inr) > 0 && <> · {rupees(c.reserved_inr)} held by running jobs</>}
                            </span>
                          </div>
                        </td>
                        <td>{c.job_count}</td>
                        <td>
                          <div className="row gap-2">
                          <Button
                            size="sm"
                            variant="secondary"
                            onClick={() => setEditing(c)}
                            aria-label={`Edit budget for ${c.name}`}
                          >
                            <Icon.Pencil size={14} /> Edit budget
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setToppingUp(c)}
                            aria-label={`Add top-up for ${c.name}`}
                          >
                            <Icon.Plus size={14} /> Add top-up
                          </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </Table>
              )}
            </Card>
          </div>
        )}
      </AsyncView>

      <div style={{ height: "var(--s-4)" }} />

      <Card pad={false}>
        <div className="card-header">
          <span className="card-title">Model prices</span>
          <Button size="sm" onClick={() => setPriceForm("new")}>
            <Icon.Plus size={14} /> Add price
          </Button>
        </div>
        <AsyncView
          state={prices}
          isEmpty={(d) => d.length === 0}
          empty={
            <EmptyState icon={<Icon.Sparkles size={24} />} title="No prices yet">
              Add the rupee price per million tokens for each model you use.
            </EmptyState>
          }
        >
          {(rows) => (
            <Table columns={["Provider", "Model", "Input (₹ per million tokens)", "Output (₹ per million tokens)", "Actions"]}>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td className="mono">{p.provider}</td>
                  <td className="mono break-any">{p.model}</td>
                  <td>{rupees(p.input_inr_per_million)}</td>
                  <td>{rupees(p.output_inr_per_million)}</td>
                  <td>
                    <div className="row gap-2">
                      <Button size="sm" variant="secondary" onClick={() => setPriceForm(p)} aria-label={`Edit price for ${p.model}`}>
                        <Icon.Pencil size={14} /> Edit
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setDeleting(p)} aria-label={`Remove price for ${p.model}`}>
                        <Icon.Trash size={14} /> Remove
                      </Button>
                    </div>
                  </td>
                </tr>
              ))}
            </Table>
          )}
        </AsyncView>
      </Card>

      {defaultOpen && overview.data && (
        <AmountDialog
          title="Default budget for new colleges"
          label="Monthly budget (₹)"
          initial={overview.data.default_college_budget_inr}
          onClose={() => setDefaultOpen(false)}
          onSave={async (value) => {
            await api("/admin/ai/default-budget", {
              method: "PUT",
              body: { default_college_budget_inr: value },
            });
            toast.push("Default budget saved.", "success");
            await overview.reload();
          }}
        />
      )}

      {editing && (
        <AmountDialog
          title={`AI budget for ${editing.name}`}
          label="Monthly budget (₹)"
          initial={editing.monthly_budget_inr}
          note="The new budget applies from now."
          onClose={() => setEditing(null)}
          onSave={async (value) => {
            await api(`/admin/ai/budgets/${editing.institution_id}`, {
              method: "PUT",
              body: { monthly_budget_inr: value },
            });
            toast.push(`Budget for ${editing.name} saved.`, "success");
            await overview.reload();
          }}
        />
      )}

      {toppingUp && (
        <TopupDialog
          college={toppingUp}
          onClose={() => setToppingUp(null)}
          onSaved={async () => {
            toast.push(`Top-up added for ${toppingUp.name}.`, "success");
            await overview.reload();
          }}
        />
      )}

      {priceForm && (
        <PriceDialog
          price={priceForm === "new" ? null : priceForm}
          defaults={overview.data ? { provider: overview.data.active_provider, model: overview.data.active_model } : null}
          onClose={() => setPriceForm(null)}
          onSaved={async () => {
            toast.push("Price saved.", "success");
            await Promise.all([prices.reload(), overview.reload()]);
          }}
        />
      )}

      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        onConfirm={removePrice}
        title="Remove price?"
        message={`Jobs on ${deleting?.model ?? "this model"} cannot be used by colleges until a price is added again.`}
        confirmLabel="Remove"
        tone="danger"
        loading={busy}
      />
    </>
  );
}

function AmountDialog({
  title,
  label,
  initial,
  note,
  onClose,
  onSave,
}: {
  title: string;
  label: string;
  initial: string;
  note?: string;
  onClose: () => void;
  onSave: (value: string) => Promise<void>;
}) {
  const [value, setValue] = useState(initial);
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    const problem = amountError(value, MAX_BUDGET, 2, BUDGET_MSG);
    if (problem) {
      setError(problem);
      return;
    }
    setSaving(true);
    setError(null);
    try {
      await onSave(value.replace(/,/g, "").trim());
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={title}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            Save
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate>
        <Field label={label} htmlFor="amount" error={error} hint={note}>
          <Input id="amount" inputMode="decimal" value={value} onChange={(e) => setValue(e.target.value)} autoFocus />
        </Field>
      </form>
    </Dialog>
  );
}

function PriceDialog({
  price,
  defaults,
  onClose,
  onSaved,
}: {
  price: Price | null;
  defaults: { provider: string; model: string } | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [provider, setProvider] = useState(price?.provider ?? defaults?.provider ?? "");
  const [model, setModel] = useState(price?.model ?? defaults?.model ?? "");
  const [input, setInput] = useState(price?.input_inr_per_million ?? "");
  const [output, setOutput] = useState(price?.output_inr_per_million ?? "");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    const next: Record<string, string> = {};
    if (!provider.trim()) next.provider = "Enter the provider";
    if (!model.trim()) next.model = "Enter the model name";
    const inErr = amountError(input, MAX_PRICE, 4, PRICE_MSG);
    const outErr = amountError(output, MAX_PRICE, 4, PRICE_MSG);
    if (inErr) next.input = inErr;
    if (outErr) next.output = outErr;
    setErrors(next);
    if (Object.keys(next).length) return;
    setSaving(true);
    setFormError(null);
    try {
      const body = {
        provider: provider.trim(),
        model: model.trim(),
        input_inr_per_million: input.replace(/,/g, "").trim(),
        output_inr_per_million: output.replace(/,/g, "").trim(),
      };
      if (price) await api(`/admin/ai/prices/${price.id}`, { method: "PUT", body });
      else await api("/admin/ai/prices", { method: "POST", body });
      await onSaved();
      onClose();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not save the price.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={price ? "Edit model price" : "Add model price"}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            Save
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="stack gap-3">
        {formError && <Alert tone="error">{formError}</Alert>}
        <Field label="Provider" htmlFor="price-provider" error={errors.provider} hint="For example nvidia">
          <Input id="price-provider" value={provider} onChange={(e) => setProvider(e.target.value)} />
        </Field>
        <Field label="Model" htmlFor="price-model" error={errors.model}>
          <Input id="price-model" value={model} onChange={(e) => setModel(e.target.value)} />
        </Field>
        <Field label="Input price (₹ per million tokens)" htmlFor="price-input" error={errors.input}>
          <Input id="price-input" inputMode="decimal" value={input} onChange={(e) => setInput(e.target.value)} />
        </Field>
        <Field label="Output price (₹ per million tokens)" htmlFor="price-output" error={errors.output}>
          <Input id="price-output" inputMode="decimal" value={output} onChange={(e) => setOutput(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}

function TopupDialog({
  college,
  onClose,
  onSaved,
}: {
  college: CollegeBudget;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  async function submit(e?: FormEvent) {
    e?.preventDefault();
    const next: Record<string, string> = {};
    const amountProblem = amountError(amount, MAX_BUDGET, 2, TOPUP_MSG);
    if (amountProblem || Number(amount.replace(/,/g, "")) <= 0) next.amount = TOPUP_MSG;
    const why = reason.trim();
    if (why.length < 3 || why.length > 500) next.reason = REASON_MSG;
    setErrors(next);
    if (Object.keys(next).length) return;
    setSaving(true);
    setFormError(null);
    try {
      await api(`/admin/ai/budgets/${college.institution_id}/topups`, {
        method: "POST",
        body: { amount_inr: amount.replace(/,/g, "").trim(), reason: why },
      });
      await onSaved();
      onClose();
    } catch (err) {
      setFormError(err instanceof Error ? err.message : "Could not add the top-up.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={`Top-up for ${college.name}`}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            Cancel
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            Add top-up
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="stack gap-3">
        <p className="muted text-sm">
          Adds to the budget for {monthLabel(college.month)} only. Currently {rupees(college.effective_budget_inr)} with{" "}
          {rupees(college.spent_inr)} spent. The reason is kept in the audit log.
        </p>
        {formError && <Alert tone="error">{formError}</Alert>}
        <Field label="Top-up amount (₹)" htmlFor="topup-amount" error={errors.amount}>
          <Input id="topup-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
        </Field>
        <Field label="Reason" htmlFor="topup-reason" error={errors.reason}>
          <Textarea id="topup-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
