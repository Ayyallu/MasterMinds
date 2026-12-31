"use client";

/* US-135: the text of a file, page by page, and reading its scanned pages. */
import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { pageRanges, type Syllabus } from "@/lib/syllabus";
import { Alert, Button, Dialog, Field, Select, Spinner, useToast } from "@/components/ui";

const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

/** What was read from each page, to compare with the file. */
export function CheckText({ base, doc, onClose }: { base: string; doc: Syllabus; onClose: () => void }) {
  const [at, setAt] = useState(0);
  const [text, setText] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const section = doc.sections[at];
  useEffect(() => {
    let live = true;
    setText(null);
    setError(null);
    api<{ text: string }>(`${base}/${doc.id}/sections/${section.id}`)
      .then((s) => live && setText(s.text))
      .catch((err) => live && setError(msg(err, "")));
    return () => {
      live = false;
    };
  }, [base, doc.id, section.id]);
  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("scans.checkAria", { title: doc.title })}
      actions={
        <>
          <Button variant="secondary" disabled={at === 0} onClick={() => setAt(at - 1)}>{tr("scans.previous")}</Button>
          <Button variant="secondary" disabled={at === doc.sections.length - 1} onClick={() => setAt(at + 1)}>{tr("scans.next")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p className="muted text-sm" style={{ margin: 0 }}>{tr("scans.checkHelp")}</p>
        {!!doc.unread_pages?.length && <Alert tone="warning">{tr("scans.unread", { pages: pageRanges(doc.unread_pages) })}</Alert>}
        <Field label={tr("scans.page")} htmlFor="check-page">
          <Select id="check-page" value={at} onChange={(e) => setAt(Number(e.target.value))}>
            {doc.sections.map((s, i) => <option key={s.id} value={i}>{s.label}</option>)}
          </Select>
        </Field>
        {error && <Alert tone="error">{error}</Alert>}
        {text === null && !error && <Spinner />}
        {text !== null && (
          <div
            role="region" aria-label={section.label} tabIndex={0} dir="auto" className="text-sm"
            style={{ whiteSpace: "pre-wrap", overflowWrap: "anywhere", maxHeight: "45vh", overflowY: "auto" }}
          >
            {text}
          </div>
        )}
      </div>
    </Dialog>
  );
}

/** Pictures of the pages go to the AI provider, so it needs a confirmation. */
export function ReadPages({ base, doc, onClose, onStarted }: {
  base: string; doc: Syllabus; onClose: () => void; onStarted: () => void;
}) {
  const toast = useToast();
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function start() {
    setBusy(true);
    setError(null);
    try {
      const r = await api<{ pages: number }>(`${base}/${doc.id}/scan`, { method: "POST", body: { rights_confirmed: confirmed } });
      toast.push(tr("scans.started", { title: doc.title, n: r.pages }), "success");
      onStarted();
    } catch (err) {
      setError(msg(err, tr("scans.couldNotRead")));
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={tr("scans.readAria", { title: doc.title })}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{tr("ui.cancel")}</Button>
          <Button loading={busy} disabled={!confirmed} onClick={() => void start()}>{tr("scans.read")}</Button>
        </>
      }
    >
      <div className="stack gap-3">
        <p style={{ margin: 0 }}>{tr("scans.readHelp", { pages: pageRanges(doc.unread_pages ?? []) })}</p>
        <label className="row gap-2">
          <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
          <span>{tr("scans.rights")}</span>
        </label>
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
