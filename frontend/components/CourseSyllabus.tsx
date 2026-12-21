"use client";

/* US-43: syllabus PDFs and text files of a catalogue course. Faculty who teach
   the course, its Head of Department and College Admins can upload or delete;
   other staff can download. The extracted pages/sections feed AI generation. */
import { useRef, useState } from "react";
import { api, apiBlob, apiUpload } from "@/lib/api";
import { useSyllabi, type Syllabus } from "@/lib/syllabus";
import { Icon } from "@/components/icons";
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, Field, Input, Spinner, Table, useToast } from "@/components/ui";

const msg = (err: unknown, fallback: string) => (err instanceof Error ? err.message : fallback);

function size(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function CourseSyllabus({ institutionId, courseId }: { institutionId: number; courseId: number }) {
  const { data, error, reload } = useSyllabi(institutionId, courseId);
  const toast = useToast();
  const fileRef = useRef<HTMLInputElement>(null);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [deleting, setDeleting] = useState<Syllabus | null>(null);
  const base = `/institutions/${institutionId}/courses/${courseId}/syllabus`;

  async function upload(file: File) {
    setBusy(true);
    setUploadError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      if (title.trim()) form.append("title", title.trim());
      const doc = await apiUpload<Syllabus>(base, form, "POST");
      toast.push(
        doc.text_status === "ready"
          ? `${doc.title} uploaded: ${doc.sections.length} ${doc.sections.length === 1 ? "section" : "sections"} ready for AI generation.`
          : `${doc.title} uploaded, but no text could be read from it.`,
        doc.text_status === "ready" ? "success" : "info",
      );
      setTitle("");
      reload();
    } catch (err) {
      setUploadError(msg(err, "Could not upload the file."));
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  async function download(doc: Syllabus) {
    try {
      const url = URL.createObjectURL(await apiBlob(`${base}/${doc.id}/download`));
      const a = document.createElement("a");
      a.href = url;
      a.download = doc.filename;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      toast.push(msg(err, "Could not download the file."), "error");
    }
  }

  async function remove(doc: Syllabus) {
    setBusy(true);
    try {
      await api(`${base}/${doc.id}`, { method: "DELETE" });
      toast.push(`${doc.title} deleted.`, "success");
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push(msg(err, "Could not delete the file."), "error");
    } finally {
      setBusy(false);
    }
  }

  const canManage = data?.can_manage ?? false;
  const maxMb = data ? Math.floor(data.max_bytes / (1024 * 1024)) : 10;
  return (
    <Card pad={false}>
      <CardHeader title={data ? `Syllabus: ${data.course_code}` : "Syllabus"} />
      <div className="card-pad stack gap-3">
        {error && <Alert tone="error">{error}</Alert>}
        {!data && !error && <Spinner />}
        {data && data.documents.length === 0 && (
          <p className="muted" style={{ margin: 0 }}>
            No syllabus yet.{canManage ? " Upload the syllabus or unit notes to generate questions from what was taught." : ""}
          </p>
        )}
        {data && data.documents.length > 0 && (
          <Table columns={["Document", "Text", "Questions", ""]}>
            {data.documents.map((d) => (
              <tr key={d.id}>
                <td>
                  <div className="strong">{d.title}</div>
                  <div className="muted text-sm">
                    {d.filename} · {size(d.size_bytes)}
                    {d.page_count ? ` · ${d.page_count} ${d.page_count === 1 ? "page" : "pages"}` : ""}
                  </div>
                </td>
                <td>
                  {d.text_status === "ready" ? (
                    <span className="text-sm">
                      {d.sections.length} {d.sections.length === 1 ? "section" : "sections"} · {d.total_chars.toLocaleString("en-IN")} characters
                    </span>
                  ) : (
                    <Badge tone="warning">No text found</Badge>
                  )}
                </td>
                <td>{d.questions}</td>
                <td>
                  <div className="row gap-2">
                    <Button size="sm" variant="ghost" onClick={() => void download(d)} aria-label={`Download ${d.title}`}>
                      Download
                    </Button>
                    {canManage && (
                      <Button size="sm" variant="ghost" onClick={() => setDeleting(d)} aria-label={`Delete ${d.title}`}>
                        Delete
                      </Button>
                    )}
                  </div>
                </td>
              </tr>
            ))}
          </Table>
        )}
        {canManage && (
          <div className="stack gap-2">
            <Field label="Title (optional)" hint={`PDF or plain text, up to ${maxMb} MB. Scanned PDFs have no text to use. Do not upload documents with student names or marks.`}>
              <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder="CS301 syllabus, Unit 3 notes" aria-label="Syllabus title" />
            </Field>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
              hidden
              aria-label="Syllabus file"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void upload(f);
              }}
            />
            <div>
              <Button size="sm" variant="secondary" loading={busy} icon={<Icon.Upload size={14} />} onClick={() => fileRef.current?.click()}>
                Upload syllabus
              </Button>
            </div>
            {uploadError && <Alert tone="error">{uploadError}</Alert>}
          </div>
        )}
      </div>
      {deleting && (
        <ConfirmDialog
          open
          onClose={() => setDeleting(null)}
          onConfirm={() => void remove(deleting)}
          title={`Delete ${deleting.title}?`}
          message="The file is removed. Questions already generated from it are kept."
          confirmLabel="Delete"
          tone="danger"
          loading={busy}
        />
      )}
    </Card>
  );
}
