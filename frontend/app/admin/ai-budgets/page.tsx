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
import { tr } from "@/lib/i18n";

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
const BUDGET_MSG = () => tr("adminAiBudgets.enterABudgetBetween0");
const TOPUP_MSG = () => tr("adminAiBudgets.enterATopUpBetween");
const REASON_MSG = () => tr("adminAiBudgets.aReasonIsRequired");
const PRICE_MSG = () => tr("adminAiBudgets.enterAPriceBetween0");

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
      toast.push(tr("adminAiBudgets.priceForRemoved", { model: deleting.model }), "success");
      await Promise.all([prices.reload(), overview.reload()]);
    } catch (err) {
      toast.push(err instanceof Error ? err.message : tr("adminAiBudgets.couldNotRemoveThePrice"), "error");
    } finally {
      setBusy(false);
      setDeleting(null);
    }
  }

  return (
    <>
      <PageHeader
        title={tr("adminAiBudgets.aiBudgets")}
        subtitle={tr("adminAiBudgets.monthlyAiBudgetForEach")}
      />

      <AsyncView state={overview}>
        {(o) => (
          <div className="stack gap-4">
            {!o.active_model_priced && (
              <Alert tone="warning">
                {tr("adminAiBudgets.theActiveModel")}{" "}<span className="mono">{o.active_provider} / {o.active_model}</span>{" "}{tr("adminAiBudgets.hasNoPriceSoColleges")}
              </Alert>
            )}

            <Card>
              <div className="row between wrap gap-3">
                <div className="stack">
                  <span className="muted text-sm">{tr("adminAiBudgets.defaultBudgetForNewColleges")}</span>
                  <span className="strong" style={{ fontSize: "1.4rem" }} data-testid="default-budget">
                    {tr("adminAiBudgets.aMonth", { rupees: rupees(o.default_college_budget_inr) })}
                  </span>
                  <span className="muted text-xs">{tr("adminAiBudgets.changingItDoesNotChange")}</span>
                </div>
                <Button variant="secondary" onClick={() => setDefaultOpen(true)}>
                  <Icon.Pencil size={14} />{" "}{tr("adminAiBudgets.changeDefault")}
                </Button>
              </div>
            </Card>

            <Card pad={false}>
              <div className="card-header">
                <span className="card-title">{tr("adminAiBudgets.collegeBudgets")}</span>
                <span className="muted text-sm">{tr("adminAiBudgets.spendIsForTheCurrent")}</span>
              </div>
              {o.colleges.length === 0 ? (
                <EmptyState icon={<Icon.Building size={24} />} title={tr("adminAiBudgets.noCollegesYet")}>
                  {tr("adminAiBudgets.collegesAppearHereOnceThey")}
                </EmptyState>
              ) : (
                <Table columns={[tr("adminAiBudgets.college"), tr("adminAiBudgets.monthlyBudget"), tr("adminAiBudgets.spentThisMonth"), tr("adminAiBudgets.jobs"), tr("adminAiBudgets.actions")]}>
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
                            <span className="muted text-xs">{" "}{tr("adminAiBudgets.default")}</span>
                          )}
                          {Number(c.topup_inr) > 0 && (
                            <div className="muted text-xs">{tr("adminAiBudgets.topUpThisMonth", { rupees: rupees(c.topup_inr) })}</div>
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
                              {Number(c.reserved_inr) > 0 && <>{" "}{tr("adminAiBudgets.heldByRunningJobs", { rupees: rupees(c.reserved_inr) })}</>}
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
                            aria-label={tr("adminAiBudgets.editBudgetFor", { name: c.name })}
                          >
                            <Icon.Pencil size={14} />{" "}{tr("adminAiBudgets.editBudget")}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            onClick={() => setToppingUp(c)}
                            aria-label={tr("adminAiBudgets.addTopUpFor", { name: c.name })}
                          >
                            <Icon.Plus size={14} />{" "}{tr("adminAiBudgets.addTopUp")}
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
          <span className="card-title">{tr("adminAiBudgets.modelPrices")}</span>
          <Button size="sm" onClick={() => setPriceForm("new")}>
            <Icon.Plus size={14} />{" "}{tr("adminAiBudgets.addPrice")}
          </Button>
        </div>
        <AsyncView
          state={prices}
          isEmpty={(d) => d.length === 0}
          empty={
            <EmptyState icon={<Icon.Sparkles size={24} />} title={tr("adminAiBudgets.noPricesYet")}>
              {tr("adminAiBudgets.addTheRupeePricePer")}
            </EmptyState>
          }
        >
          {(rows) => (
            <Table columns={[tr("adminAiBudgets.provider"), tr("adminAiBudgets.model"), tr("adminAiBudgets.inputPerMillionTokens"), tr("adminAiBudgets.outputPerMillionTokens"), tr("adminAiBudgets.actions")]}>
              {rows.map((p) => (
                <tr key={p.id}>
                  <td className="mono">{p.provider}</td>
                  <td className="mono break-any">{p.model}</td>
                  <td>{rupees(p.input_inr_per_million)}</td>
                  <td>{rupees(p.output_inr_per_million)}</td>
                  <td>
                    <div className="row gap-2">
                      <Button size="sm" variant="secondary" onClick={() => setPriceForm(p)} aria-label={tr("adminAiBudgets.editPriceFor", { model: p.model })}>
                        <Icon.Pencil size={14} />{" "}{tr("adminAiBudgets.edit")}
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setDeleting(p)} aria-label={tr("adminAiBudgets.removePriceFor", { model: p.model })}>
                        <Icon.Trash size={14} />{" "}{tr("adminAiBudgets.remove")}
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
          title={tr("adminAiBudgets.defaultBudgetForNewColleges")}
          label={tr("adminAiBudgets.monthlyBudget2")}
          initial={overview.data.default_college_budget_inr}
          onClose={() => setDefaultOpen(false)}
          onSave={async (value) => {
            await api("/admin/ai/default-budget", {
              method: "PUT",
              body: { default_college_budget_inr: value },
            });
            toast.push(tr("adminAiBudgets.defaultBudgetSaved"), "success");
            await overview.reload();
          }}
        />
      )}

      {editing && (
        <AmountDialog
          title={tr("adminAiBudgets.aiBudgetFor", { name: editing.name })}
          label={tr("adminAiBudgets.monthlyBudget2")}
          initial={editing.monthly_budget_inr}
          note={tr("adminAiBudgets.theNewBudgetAppliesFrom")}
          onClose={() => setEditing(null)}
          onSave={async (value) => {
            await api(`/admin/ai/budgets/${editing.institution_id}`, {
              method: "PUT",
              body: { monthly_budget_inr: value },
            });
            toast.push(tr("adminAiBudgets.budgetForSaved", { name: editing.name }), "success");
            await overview.reload();
          }}
        />
      )}

      {toppingUp && (
        <TopupDialog
          college={toppingUp}
          onClose={() => setToppingUp(null)}
          onSaved={async () => {
            toast.push(tr("adminAiBudgets.topUpAddedFor", { name: toppingUp.name }), "success");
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
            toast.push(tr("adminAiBudgets.priceSaved"), "success");
            await Promise.all([prices.reload(), overview.reload()]);
          }}
        />
      )}

      <ConfirmDialog
        open={deleting !== null}
        onClose={() => setDeleting(null)}
        onConfirm={removePrice}
        title={tr("adminAiBudgets.removePrice")}
        message={tr("adminAiBudgets.jobsOnCannotBeUsed", { v: deleting?.model ?? "this model" })}
        confirmLabel={tr("adminAiBudgets.remove")}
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
    const problem = amountError(value, MAX_BUDGET, 2, BUDGET_MSG());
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
      setError(err instanceof Error ? err.message : tr("adminAiBudgets.couldNotSave"));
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
            {tr("adminAiBudgets.cancel")}
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            {tr("adminAiBudgets.save")}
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
    if (!provider.trim()) next.provider = tr("adminAiBudgets.enterTheProvider");
    if (!model.trim()) next.model = tr("adminAiBudgets.enterTheModelName");
    const inErr = amountError(input, MAX_PRICE, 4, PRICE_MSG());
    const outErr = amountError(output, MAX_PRICE, 4, PRICE_MSG());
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
      setFormError(err instanceof Error ? err.message : tr("adminAiBudgets.couldNotSaveThePrice"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={price ? tr("adminAiBudgets.editModelPrice") : tr("adminAiBudgets.addModelPrice")}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            {tr("adminAiBudgets.cancel")}
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            {tr("adminAiBudgets.save")}
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="stack gap-3">
        {formError && <Alert tone="error">{formError}</Alert>}
        <Field label={tr("adminAiBudgets.provider")} htmlFor="price-provider" error={errors.provider} hint={tr("adminAiBudgets.forExampleNvidia")}>
          <Input id="price-provider" value={provider} onChange={(e) => setProvider(e.target.value)} />
        </Field>
        <Field label={tr("adminAiBudgets.model")} htmlFor="price-model" error={errors.model}>
          <Input id="price-model" value={model} onChange={(e) => setModel(e.target.value)} />
        </Field>
        <Field label={tr("adminAiBudgets.inputPricePerMillionTokens")} htmlFor="price-input" error={errors.input}>
          <Input id="price-input" inputMode="decimal" value={input} onChange={(e) => setInput(e.target.value)} />
        </Field>
        <Field label={tr("adminAiBudgets.outputPricePerMillionTokens")} htmlFor="price-output" error={errors.output}>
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
    const amountProblem = amountError(amount, MAX_BUDGET, 2, TOPUP_MSG());
    if (amountProblem || Number(amount.replace(/,/g, "")) <= 0) next.amount = TOPUP_MSG();
    const why = reason.trim();
    if (why.length < 3 || why.length > 500) next.reason = REASON_MSG();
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
      setFormError(err instanceof Error ? err.message : tr("adminAiBudgets.couldNotAddTheTop"));
    } finally {
      setSaving(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("adminAiBudgets.topUpFor", { name: college.name })}
      actions={
        <>
          <Button variant="secondary" onClick={onClose} disabled={saving}>
            {tr("adminAiBudgets.cancel")}
          </Button>
          <Button onClick={() => submit()} loading={saving}>
            {tr("adminAiBudgets.addTopUp")}
          </Button>
        </>
      }
    >
      <form onSubmit={submit} noValidate className="stack gap-3">
        <p className="muted text-sm">
          {tr("adminAiBudgets.addsToTheBudgetFor", { monthLabel: monthLabel(college.month), rupees: rupees(college.effective_budget_inr), rupees2: rupees(college.spent_inr) })}
        </p>
        {formError && <Alert tone="error">{formError}</Alert>}
        <Field label={tr("adminAiBudgets.topUpAmount")} htmlFor="topup-amount" error={errors.amount}>
          <Input id="topup-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
        </Field>
        <Field label={tr("adminAiBudgets.reason")} htmlFor="topup-reason" error={errors.reason}>
          <Textarea id="topup-reason" rows={3} maxLength={500} value={reason} onChange={(e) => setReason(e.target.value)} />
        </Field>
      </form>
    </Dialog>
  );
}
