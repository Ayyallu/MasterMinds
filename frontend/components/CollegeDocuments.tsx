"use client";

/* US-65: documents about the college itself (exam rules, dates, contacts).
   Students get answers from a document only while it is published. */
import { useRef, useState } from "react";
import { api, apiUpload } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { Icon } from "@/components/icons";
import { TryChat } from "@/components/TryChat";
import {
  Alert, AsyncView, Badge, Button, Card, CardHeader, ConfirmDialog, Dialog, Field, Input, Table, useAsync, useToast,
} from "@/components/ui";

type Doc = { id: number; title: string; filename: string; text_status: string; published_at: string | null };
type Listed = { max_bytes: number; documents: Doc[] };

const msg = (err: unknown) => (err instanceof Error ? err.message : tr("collegeDocs.failed"));

export function CollegeDocuments({ institutionId }: { institutionId: number }) {
  const base = `/institutions/${institutionId}/chat/documents`;
  const state = useAsync<Listed>(() => api<Listed>(base), [base]);
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [publishing, setPublishing] = useState<Doc | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const [deleting, setDeleting] = useState<Doc | null>(null);

  /** Runs one change, then loads the list again. */
  async function change(work: () => Promise<unknown>, done: string) {
    setBusy(true);
    setError(null);
    try {
      await work();
      toast.push(done, "success");
      state.reload();
    } catch (err) {
      setError(msg(err));
    } finally {
      setPublishing(null);
      setDeleting(null);
      setBusy(false);
    }
  }

  function upload(file: File) {
    const form = new FormData();
    form.append("file", file);
    if (title.trim()) form.append("title", title.trim());
    void change(() => apiUpload(base, form, "POST").then(() => setTitle("")), tr("collegeDocs.uploaded"));
    if (fileRef.current) fileRef.current.value = "";
  }

  const publish = (doc: Doc, published: boolean) =>
    change(
      () => api(`${base}/${doc.id}`, { method: "PUT", body: { published, no_exam_questions: published && confirmed } }),
      tr(published ? "collegeDocs.publishedToast" : "collegeDocs.unpublishedToast", { title: doc.title }),
    );

  return (
    <Card pad={false}>
      <CardHeader title={tr("collegeDocs.title")} />
      <div className="card-pad stack gap-3">
        <p style={{ margin: 0 }}>{tr("collegeDocs.help")}</p>
        <AsyncView state={state}>
          {(data) => (
            <>
              {data.documents.length === 0 ? (
                <p className="muted" style={{ margin: 0 }}>{tr("collegeDocs.none")}</p>
              ) : (
                <Table columns={[tr("collegeDocs.document"), tr("collegeDocs.status"), ""]}>
                  {data.documents.map((d) => (
                    <tr key={d.id}>
                      <td>
                        <div className="strong break-any">{d.title}</div>
                        <div className="muted text-sm break-any">{d.filename}</div>
                      </td>
                      <td>
                        {d.published_at ? (
                          <Badge tone="success">
                            {tr("collegeDocs.publishedOn", { date: new Date(d.published_at).toLocaleDateString(undefined, { dateStyle: "medium" }) })}
                          </Badge>
                        ) : d.text_status === "ready" ? (
                          <Badge>{tr("collegeDocs.notPublished")}</Badge>
                        ) : (
                          <Badge tone="warning">{tr("courseSyllabus.noTextFound")}</Badge>
                        )}
                      </td>
                      <td>
                        <div className="row wrap gap-2">
                          {d.published_at && (
                            <Button size="sm" variant="ghost" disabled={busy} onClick={() => void publish(d, false)} aria-label={tr("collegeDocs.unpublishNamed", { title: d.title })}>
                              {tr("collegeDocs.unpublish")}
                            </Button>
                          )}
                          {!d.published_at && d.text_status === "ready" && (
                            <Button
                              size="sm"
                              variant="ghost"
                              disabled={busy}
                              onClick={() => {
                                setConfirmed(false);
                                setPublishing(d);
                              }}
                              aria-label={tr("collegeDocs.publishNamed", { title: d.title })}
                            >
                              {tr("collegeDocs.publish")}
                            </Button>
                          )}
                          <Button size="sm" variant="ghost" disabled={busy} onClick={() => setDeleting(d)} aria-label={tr("courseSyllabus.delete2", { title: d.title })}>
                            {tr("courseSyllabus.delete")}
                          </Button>
                        </div>
                      </td>
                    </tr>
                  ))}
                </Table>
              )}
              <Field
                label={tr("courseSyllabus.titleOptional")}
                htmlFor="college-doc-title"
                hint={tr("courseSyllabus.pdfOrPlainTextUp", { maxMb: Math.floor(data.max_bytes / (1024 * 1024)) })}
              >
                <Input id="college-doc-title" value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder={tr("collegeDocs.example")} />
              </Field>
              <input
                ref={fileRef}
                type="file"
                accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
                hidden
                aria-label={tr("collegeDocs.file")}
                onChange={(e) => {
                  const f = e.target.files?.[0];
                  if (f) upload(f);
                }}
              />
              <div>
                <Button size="sm" variant="secondary" loading={busy} icon={<Icon.Upload size={14} />} onClick={() => fileRef.current?.click()}>
                  {tr("collegeDocs.upload")}
                </Button>
              </div>
              {error && <Alert tone="error">{error}</Alert>}
              {data.documents.some((d) => d.published_at) && <TryChat path={`/institutions/${institutionId}/chat/try`} />}
            </>
          )}
        </AsyncView>
      </div>
      {publishing && (
        <Dialog
          open
          onClose={() => setPublishing(null)}
          title={tr("collegeDocs.publishTitle", { title: publishing.title })}
          actions={
            <>
              <Button variant="ghost" onClick={() => setPublishing(null)}>{tr("ui.cancel")}</Button>
              <Button loading={busy} disabled={!confirmed} onClick={() => void publish(publishing, true)}>{tr("collegeDocs.publish")}</Button>
            </>
          }
        >
          <div className="stack gap-3">
            <p style={{ margin: 0 }}>{tr("collegeDocs.publishHelp")}</p>
            <label className="row gap-2">
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              <span>{tr("collegeDocs.confirm")}</span>
            </label>
          </div>
        </Dialog>
      )}
      {deleting && (
        <ConfirmDialog
          open
          onClose={() => setDeleting(null)}
          onConfirm={() => void change(() => api(`${base}/${deleting.id}`, { method: "DELETE" }), tr("courseSyllabus.deleted", { title: deleting.title }))}
          title={tr("courseSyllabus.delete3", { title: deleting.title })}
          message={tr("collegeDocs.deleteHelp")}
          confirmLabel={tr("courseSyllabus.delete")}
          tone="danger"
          loading={busy}
        />
      )}
    </Card>
  );
}
