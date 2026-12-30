"use client";

/* US-116 to US-118 and US-121: suggestions about MasterMinds. */
import { useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { Icon } from "./icons";
import { useMe } from "./SessionProvider";
import {
  Alert, AsyncView, Badge, Button, Card, ConfirmDialog, Dialog, EmptyState, Field, Input, PageHeader, Select, Tabs,
  Textarea, useAsync, useToast, type BadgeTone,
} from "./ui";

const KINDS = ["feature", "improvement", "problem"] as const;
const AREAS = ["exams", "questions", "results", "people", "courses", "ai", "app", "other"] as const;
const STATUSES = ["new", "under_review", "planned", "done", "not_planned"] as const;
const TONES: Record<string, BadgeTone> = {
  new: "neutral", under_review: "warning", planned: "accent", done: "success", not_planned: "neutral",
};

type Basic = { id: number; kind: string; area: string | null; title: string; text: string; status: string; answer: string | null };
type Mine = Basic & { created_at: string; author_name: string | null; mine: boolean; can_withdraw: boolean };
type Shared = Basic & { votes: number; voted: boolean; open: boolean };
type PlatformRow = Basic & {
  note: string | null; created_at: string; author_name: string | null; institution_name: string; institution_code: string;
  votes: number; colleges: number; shared: { title: string; text: string; answer: string | null } | null;
};
type Found = { items: PlatformRow[]; total: number; page: number; pages: number; new: number };

const kindText = (k: string) => tr(`ideas.kind.${k}` as Parameters<typeof tr>[0]);
const areaText = (a: string) => tr(`ideas.area.${a}` as Parameters<typeof tr>[0]);
const statusText = (s: string) => tr(`ideas.status.${s}` as Parameters<typeof tr>[0]);
const day = (iso: string) => new Date(iso).toLocaleDateString(undefined, { dateStyle: "medium" });
const why = (err: unknown) => (err instanceof Error ? err.message : tr("ui.somethingWentWrong"));
const newId = () => `${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
const pre = { margin: 0, whiteSpace: "pre-wrap" } as const;

function Head({ row, extra }: { row: Basic; extra: (string | null | undefined)[] }) {
  return (
    <>
      <div className="row between wrap gap-2">
        <h2 className="strong break-any" style={{ margin: 0, fontSize: "var(--text-md)" }}>{row.title}</h2>
        <Badge tone={TONES[row.status] ?? "neutral"} dot>{statusText(row.status)}</Badge>
      </div>
      <span className="muted text-sm">
        {[kindText(row.kind), row.area && areaText(row.area), ...extra].filter(Boolean).join(" · ")}
      </span>
      <p className="break-any" style={pre}>{row.text}</p>
    </>
  );
}

function Answer({ text }: { text: string | null }) {
  if (!text) return null;
  return (
    <div className="stack gap-1">
      <span className="muted text-sm">{tr("ideas.answer")}</span>
      <p className="break-any" style={pre}>{text}</p>
    </div>
  );
}

function List({ children }: { children: React.ReactNode }) {
  return <ul className="stack gap-4" style={{ margin: 0, padding: 0, listStyle: "none" }}>{children}</ul>;
}

/* ---------------------------------------------------------------- A college */

export function CollegeSuggestions() {
  const me = useMe();
  const base = `/institutions/${me.active_institution_id}/suggestions`;
  const isAdmin = me.roles.includes("institution_admin");
  const [tab, setTab] = useState<"ours" | "shared">("ours");
  const [writing, setWriting] = useState(false);
  const [sent, setSent] = useState(0);
  if (!me.active_institution_id) return null;
  return (
    <>
      <PageHeader
        title={tr("ideas.title")}
        subtitle={tr("ideas.subtitle")}
        actions={!writing && <Button icon={<Icon.Plus size={18} />} onClick={() => setWriting(true)}>{tr("ideas.new")}</Button>}
      />
      <div className="stack gap-4" style={{ maxWidth: 860 }}>
        {writing && (
          <SuggestionForm
            url={base}
            onClose={() => setWriting(false)}
            onSent={() => {
              setWriting(false);
              setTab("ours");
              setSent((n) => n + 1);
            }}
          />
        )}
        <Tabs
          tabs={[
            { id: "ours", label: tr(isAdmin ? "ideas.ours" : "ideas.mine") },
            { id: "shared", label: tr("ideas.shared") },
          ]}
          value={tab}
          onChange={setTab}
        />
        {tab === "ours" ? <Ours key={sent} base={base} /> : <SharedIdeas base={base} />}
      </div>
    </>
  );
}

function SuggestionForm({ url, onClose, onSent }: { url: string; onClose: () => void; onSent: () => void }) {
  const toast = useToast();
  // The same id when it is sent again, so a slow connection saves it once.
  const [clientId] = useState(newId);
  const [kind, setKind] = useState<string>("feature");
  const [area, setArea] = useState("");
  const [title, setTitle] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [wrong, setWrong] = useState<{ title?: string; text?: string; other?: string }>({});

  async function send(e: React.FormEvent) {
    e.preventDefault();
    const problems = {
      ...(title.trim().length < 3 ? { title: tr("ideas.titleWrong") } : {}),
      ...(text.trim().length < 10 ? { text: tr("ideas.textWrong") } : {}),
    };
    setWrong(problems);
    if (Object.keys(problems).length) return;
    setBusy(true);
    try {
      await api(url, { method: "POST", body: { client_id: clientId, kind, area: area || null, title, text } });
      toast.push(tr("ideas.sent"), "success");
      onSent();
    } catch (err) {
      setWrong({ other: why(err) });
      setBusy(false);
    }
  }

  return (
    <Card>
      <form className="stack gap-4" onSubmit={send} noValidate>
        <h2 style={{ margin: 0, fontSize: "var(--text-lg)" }}>{tr("ideas.new")}</h2>
        <div className="row gap-4 wrap">
          <Field label={tr("ideas.kind")} htmlFor="s-kind">
            <Select id="s-kind" value={kind} onChange={(e) => setKind(e.target.value)}>
              {KINDS.map((k) => <option key={k} value={k}>{kindText(k)}</option>)}
            </Select>
          </Field>
          <Field label={tr("ideas.area")} htmlFor="s-area">
            <Select id="s-area" value={area} onChange={(e) => setArea(e.target.value)}>
              <option value="">{tr("ideas.noArea")}</option>
              {AREAS.map((a) => <option key={a} value={a}>{areaText(a)}</option>)}
            </Select>
          </Field>
        </div>
        <Field label={tr("ideas.titleLabel")} htmlFor="s-title" error={wrong.title}>
          <Input id="s-title" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label={tr("ideas.text")} htmlFor="s-text" error={wrong.text} hint={tr("ideas.privacy")}>
          <Textarea id="s-text" rows={6} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        {wrong.other && <Alert tone="error">{wrong.other}</Alert>}
        <div className="row gap-2 wrap">
          <Button type="submit" loading={busy}>{tr("ideas.send")}</Button>
          <Button type="button" variant="ghost" disabled={busy} onClick={onClose}>{tr("ui.cancel")}</Button>
        </div>
      </form>
    </Card>
  );
}

function Ours({ base }: { base: string }) {
  const toast = useToast();
  const state = useAsync(() => api<Mine[]>(base), [base]);
  const [taking, setTaking] = useState<Mine | null>(null);
  const [busy, setBusy] = useState(false);

  async function withdraw() {
    if (!taking) return;
    setBusy(true);
    try {
      await api(`${base}/${taking.id}`, { method: "DELETE" });
      toast.push(tr("ideas.withdrawn"), "info");
    } catch (err) {
      toast.push(why(err), "error");
    } finally {
      setBusy(false);
      setTaking(null);
      void state.reload();
    }
  }

  return (
    <>
      <AsyncView
        state={state}
        isEmpty={(rows) => rows.length === 0}
        empty={<Card><EmptyState title={tr("ideas.none")}>{tr("ideas.noneHint")}</EmptyState></Card>}
      >
        {(rows) => (
          <List>
            {rows.map((r) => (
              <li key={r.id}>
                <Card className="stack gap-3">
                  <Head row={r} extra={[r.mine ? null : r.author_name, day(r.created_at)]} />
                  <Answer text={r.answer} />
                  {r.can_withdraw && (
                    <div><Button size="sm" variant="ghost" onClick={() => setTaking(r)}>{tr("ideas.withdraw")}</Button></div>
                  )}
                </Card>
              </li>
            ))}
          </List>
        )}
      </AsyncView>
      <ConfirmDialog
        open={taking != null}
        onClose={() => setTaking(null)}
        onConfirm={() => void withdraw()}
        title={tr("ideas.withdrawTitle")}
        message={tr("ideas.withdrawText")}
        confirmLabel={tr("ideas.withdraw")}
        tone="danger"
        loading={busy}
      />
    </>
  );
}

function SharedIdeas({ base }: { base: string }) {
  const toast = useToast();
  const state = useAsync(() => api<Shared[]>(`${base}/shared`), [base]);
  // Votes given on this page; the order of the list stays until it is loaded again.
  const [given, setGiven] = useState<Record<number, { votes: number; voted: boolean }>>({});
  const [busy, setBusy] = useState<number | null>(null);

  async function vote(row: Shared, voted: boolean) {
    setBusy(row.id);
    try {
      const now = await api<{ votes: number; voted: boolean }>(`${base}/shared/${row.id}/vote`, { method: "PUT", body: { voted } });
      setGiven((all) => ({ ...all, [row.id]: now }));
    } catch (err) {
      toast.push(why(err), "error");
      setGiven({});
      void state.reload();
    } finally {
      setBusy(null);
    }
  }

  return (
    <AsyncView
      state={state}
      isEmpty={(rows) => rows.length === 0}
      empty={<Card><EmptyState title={tr("ideas.noneShared")}>{tr("ideas.noneSharedHint")}</EmptyState></Card>}
    >
      {(rows) => (
        <List>
          {rows.map((r) => {
            const { votes, voted } = given[r.id] ?? r;
            return (
              <li key={r.id}>
                <Card className="stack gap-3">
                  <Head row={r} extra={[]} />
                  <Answer text={r.answer} />
                  <div className="row gap-3 wrap">
                    {r.open && (
                      <Button
                        size="sm" variant={voted ? "primary" : "secondary"} aria-pressed={voted} loading={busy === r.id}
                        icon={voted ? <Icon.Check size={16} /> : undefined} onClick={() => void vote(r, !voted)}
                      >
                        {tr(voted ? "ideas.voted" : "ideas.vote")}
                      </Button>
                    )}
                    <span className="muted text-sm">{tr("ideas.votes", { n: votes })}</span>
                  </div>
                </Card>
              </li>
            );
          })}
        </List>
      )}
    </AsyncView>
  );
}

/* ----------------------------------------------------------- The Super Admin */

export function PlatformSuggestions() {
  const toast = useToast();
  const [filters, setFilters] = useState({ status: "", kind: "", area: "", q: "", sort: "newest" });
  const [word, setWord] = useState("");
  const [page, setPage] = useState(1);
  const query = new URLSearchParams(
    Object.entries({ ...filters, page: String(page) }).filter(([, v]) => v),
  ).toString();
  const state = useAsync(() => api<Found>(`/admin/suggestions?${query}`), [query]);
  const [open, setOpen] = useState<{ row: PlatformRow; what: "answer" | "share" | "unshare" | "delete" } | null>(null);
  const [busy, setBusy] = useState(false);

  const set = (change: Partial<typeof filters>) => {
    setFilters({ ...filters, ...change });
    setPage(1);
  };
  const done = (text: string) => {
    toast.push(text, "success");
    setOpen(null);
    void state.reload();
  };

  async function remove() {
    if (!open) return;
    setBusy(true);
    try {
      const all = open.what === "delete";
      await api(`/admin/suggestions/${open.row.id}${all ? "" : "/share"}`, { method: "DELETE" });
      done(tr(all ? "ideas.deleted" : "ideas.unshared"));
    } catch (err) {
      toast.push(why(err), "error");
      setOpen(null);
      void state.reload();
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <PageHeader title={tr("ideas.platformTitle")} subtitle={tr("ideas.platformSubtitle")} />
      <div className="stack gap-4">
        <Card>
          <form className="filters" style={{ margin: 0 }} onSubmit={(e) => { e.preventDefault(); set({ q: word.trim() }); }}>
            <Pick label={tr("ideas.status")} value={filters.status} onChange={(status) => set({ status })} options={STATUSES.map((s) => [s, statusText(s)])} />
            <Pick label={tr("ideas.kind")} value={filters.kind} onChange={(kind) => set({ kind })} options={KINDS.map((k) => [k, kindText(k)])} />
            <Pick label={tr("ideas.area")} value={filters.area} onChange={(area) => set({ area })} options={AREAS.map((a) => [a, areaText(a)])} />
            <Field label={tr("ideas.sort")} htmlFor="s-sort">
              <Select id="s-sort" value={filters.sort} onChange={(e) => set({ sort: e.target.value })}>
                <option value="newest">{tr("ideas.newest")}</option>
                <option value="votes">{tr("ideas.mostVotes")}</option>
              </Select>
            </Field>
            <Field label={tr("ideas.search")} htmlFor="s-q">
              <Input id="s-q" maxLength={100} value={word} onChange={(e) => setWord(e.target.value)} />
            </Field>
            <Button type="submit" variant="secondary" icon={<Icon.Search size={16} />}>{tr("ideas.find")}</Button>
          </form>
        </Card>
        <AsyncView state={state}>
          {(found) =>
            found.items.length === 0 ? (
              <Card><EmptyState title={tr("ideas.nothingFound")} /></Card>
            ) : (
              <>
                <span className="muted text-sm">{tr("ideas.count", { n: found.total, fresh: found.new })}</span>
                <List>
                  {found.items.map((r) => (
                    <li key={r.id}>
                      <Card className="stack gap-3">
                        <Head row={r} extra={[`${r.institution_name} (${r.institution_code})`, r.author_name, day(r.created_at)]} />
                        <Answer text={r.answer} />
                        {r.note && (
                          <div className="stack gap-1">
                            <span className="muted text-sm">{tr("ideas.note")}</span>
                            <p className="break-any" style={pre}>{r.note}</p>
                          </div>
                        )}
                        {r.shared && (
                          <div className="row gap-2 wrap">
                            <Badge tone="accent">{tr("ideas.isShared")}</Badge>
                            <span className="muted text-sm">
                              {tr("ideas.votes", { n: r.votes })} · {tr("ideas.fromColleges", { n: r.colleges })}
                            </span>
                          </div>
                        )}
                        <div className="row gap-2 wrap">
                          <Button size="sm" onClick={() => setOpen({ row: r, what: "answer" })}>{tr("ideas.decide")}</Button>
                          <Button size="sm" variant="secondary" onClick={() => setOpen({ row: r, what: "share" })}>
                            {tr(r.shared ? "ideas.changeShared" : "ideas.share")}
                          </Button>
                          {r.shared && (
                            <Button size="sm" variant="ghost" onClick={() => setOpen({ row: r, what: "unshare" })}>{tr("ideas.unshare")}</Button>
                          )}
                          <Button size="sm" variant="ghost" onClick={() => setOpen({ row: r, what: "delete" })}>{tr("ideas.delete")}</Button>
                        </div>
                      </Card>
                    </li>
                  ))}
                </List>
                {found.pages > 1 && (
                  <div className="row gap-3">
                    <Button size="sm" variant="secondary" disabled={page <= 1} onClick={() => setPage(page - 1)}>{tr("ideas.previous")}</Button>
                    <span className="muted text-sm">{tr("ideas.page", { page: found.page, pages: found.pages })}</span>
                    <Button size="sm" variant="secondary" disabled={page >= found.pages} onClick={() => setPage(page + 1)}>{tr("ideas.next")}</Button>
                  </div>
                )}
              </>
            )
          }
        </AsyncView>
      </div>
      {open?.what === "answer" && <AnswerDialog row={open.row} onClose={() => setOpen(null)} onDone={() => done(tr("ideas.saved"))} />}
      {open?.what === "share" && <ShareDialog row={open.row} onClose={() => setOpen(null)} onDone={() => done(tr("ideas.nowShared"))} />}
      <ConfirmDialog
        open={open?.what === "delete" || open?.what === "unshare"}
        onClose={() => setOpen(null)}
        onConfirm={() => void remove()}
        title={tr(open?.what === "unshare" ? "ideas.unshare" : "ideas.deleteTitle")}
        message={tr(open?.what === "unshare" ? "ideas.unshareText" : "ideas.deleteText")}
        confirmLabel={tr(open?.what === "unshare" ? "ideas.unshare" : "ideas.delete")}
        tone="danger"
        loading={busy}
      />
    </>
  );
}

function Pick({ label, value, onChange, options }: {
  label: string; value: string; onChange: (v: string) => void; options: (readonly [string, string])[];
}) {
  return (
    <Field label={label}>
      <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)}>
        <option value="">{tr("ideas.any")}</option>
        {options.map(([v, text]) => <option key={v} value={v}>{text}</option>)}
      </Select>
    </Field>
  );
}

type DialogProps = { row: PlatformRow; onClose: () => void; onDone: () => void };

/** Sends one change; what is wrong stays in the dialog with the entries. */
function useSave(url: string, onDone: () => void) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async (body: object) => {
    setBusy(true);
    setError(null);
    try {
      await api(url, { method: "PUT", body });
      onDone();
    } catch (err) {
      setError(why(err));
      setBusy(false);
    }
  };
  return { busy, error, setError, save };
}

function AnswerDialog({ row, onClose, onDone }: DialogProps) {
  const [status, setStatus] = useState(row.status);
  const [answer, setAnswer] = useState(row.answer ?? "");
  const [note, setNote] = useState(row.note ?? "");
  const { busy, error, setError, save } = useSave(`/admin/suggestions/${row.id}`, onDone);
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("ideas.decide")}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button
            loading={busy}
            onClick={() =>
              status === "not_planned" && !answer.trim()
                ? setError(tr("ideas.reasonNeeded"))
                : void save({ status, answer, note })
            }
          >
            {tr("ideas.save")}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <span className="strong break-any">{row.title}</span>
        <Field label={tr("ideas.status")} htmlFor="a-status">
          <Select id="a-status" value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map((s) => <option key={s} value={s}>{statusText(s)}</option>)}
          </Select>
        </Field>
        <Field label={tr("ideas.answer")} htmlFor="a-answer" hint={tr("ideas.answerHint")}>
          <Textarea id="a-answer" rows={4} maxLength={1000} value={answer} onChange={(e) => setAnswer(e.target.value)} />
        </Field>
        <Field label={tr("ideas.note")} htmlFor="a-note" hint={tr("ideas.noteHint")}>
          <Textarea id="a-note" rows={2} maxLength={1000} value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}

function ShareDialog({ row, onClose, onDone }: DialogProps) {
  const [title, setTitle] = useState(row.shared?.title ?? row.title);
  const [text, setText] = useState(row.shared?.text ?? row.text);
  const [answer, setAnswer] = useState(row.shared ? row.shared.answer ?? "" : row.answer ?? "");
  const { busy, error, save } = useSave(`/admin/suggestions/${row.id}/share`, onDone);
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("ideas.share")}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button loading={busy} disabled={title.trim().length < 3 || text.trim().length < 10} onClick={() => void save({ title, text, answer })}>
            {tr("ideas.share")}
          </Button>
        </>
      }
    >
      <div className="stack gap-3">
        <Alert tone="warning">{tr("ideas.shareCheck")}</Alert>
        <Field label={tr("ideas.titleLabel")} htmlFor="h-title">
          <Input id="h-title" maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
        </Field>
        <Field label={tr("ideas.text")} htmlFor="h-text">
          <Textarea id="h-text" rows={5} maxLength={2000} value={text} onChange={(e) => setText(e.target.value)} />
        </Field>
        <Field label={tr("ideas.publicAnswer")} htmlFor="h-answer">
          <Textarea id="h-answer" rows={3} maxLength={1000} value={answer} onChange={(e) => setAnswer(e.target.value)} />
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
