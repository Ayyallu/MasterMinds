"use client";

/* US-43: syllabus PDFs and text files of a catalogue course. Faculty who teach
   the course, its Head of Department and College Admins can upload or delete;
   other staff can download. The extracted pages/sections feed AI generation. */
import { useRef, useState } from "react";
import { api, apiBlob, apiUpload } from "@/lib/api";
import { pageRanges, useSyllabi, type Syllabus } from "@/lib/syllabus";
import { Icon } from "@/components/icons";
import { CheckText, ReadPages } from "@/components/ScannedPages";
import { TryChat } from "@/components/TryChat";
import { useMe } from "@/components/SessionProvider";
import { Alert, Badge, Button, Card, CardHeader, ConfirmDialog, Dialog, Field, Input, Spinner, Table, useToast } from "@/components/ui";
import { tr } from "@/lib/i18n";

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
  // US-61: sharing with the chatbot needs an explicit confirmation.
  const chat = useMe().chat_available ?? false;
  const [sharing, setSharing] = useState<Syllabus | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  // US-126: reading the file itself is a switch of its own, also without the chatbot.
  const [reading, setReading] = useState<Syllabus | null>(null);
  const [shareError, setShareError] = useState<string | null>(null);
  // US-134: a new chapter of the textbook, or a new file for one.
  const [chapter, setChapter] = useState<Syllabus | "new" | null>(null);
  const [chapterNo, setChapterNo] = useState("");
  const [chapterTitle, setChapterTitle] = useState("");
  const [chapterFile, setChapterFile] = useState<File | null>(null);
  // US-135
  const [checking, setChecking] = useState<Syllabus | null>(null);
  const [toRead, setToRead] = useState<Syllabus | null>(null);
  const base = `/institutions/${institutionId}/courses/${courseId}/syllabus`;

  function uploaded(doc: Syllabus) {
    toast.push(
      doc.text_status === "ready"
        ? tr("courseSyllabus.uploadedReadyForAiGeneration", { title: doc.title, length: doc.sections.length })
        : tr(doc.text_status === "reading" ? "scans.uploaded" : "courseSyllabus.uploadedButNoTextCould", { title: doc.title }),
      doc.text_status === "ready" ? "success" : "info",
    );
    reload();
  }

  async function upload(file: File) {
    setBusy(true);
    setUploadError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      if (title.trim()) form.append("title", title.trim());
      uploaded(await apiUpload<Syllabus>(base, form, "POST"));
      setTitle("");
    } catch (err) {
      setUploadError(msg(err, tr("courseSyllabus.couldNotUploadTheFile")));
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
      toast.push(msg(err, tr("courseSyllabus.couldNotDownloadTheFile")), "error");
    }
  }

  async function remove(doc: Syllabus) {
    setBusy(true);
    try {
      await api(`${base}/${doc.id}`, { method: "DELETE" });
      toast.push(tr("courseSyllabus.deleted", { title: doc.title }), "success");
      setDeleting(null);
      reload();
    } catch (err) {
      toast.push(msg(err, tr("courseSyllabus.couldNotDeleteTheFile")), "error");
    } finally {
      setBusy(false);
    }
  }

  async function setReadable(doc: Syllabus, readable: boolean) {
    setBusy(true);
    setShareError(null);
    try {
      await api(`${base}/${doc.id}/reading`, { method: "PUT", body: { readable, no_exam_questions: readable && confirmed } });
      toast.push(tr(readable ? "courseSyllabus.readOn" : "courseSyllabus.readOff", { title: doc.title }), "success");
      setReading(null);
      reload();
    } catch (err) {
      const text = msg(err, tr("courseSyllabus.couldNotShare"));
      if (readable) setShareError(text);
      else toast.push(text, "error");
    } finally {
      setBusy(false);
    }
  }

  async function setShared(doc: Syllabus, shared: boolean) {
    setBusy(true);
    setShareError(null);
    try {
      await api(`${base}/${doc.id}/sharing`, { method: "PUT", body: { shared, no_exam_questions: shared && confirmed } });
      toast.push(tr(shared ? "courseSyllabus.sharedToast" : "courseSyllabus.unsharedToast", { title: doc.title }), "success");
      setSharing(null);
      reload();
    } catch (err) {
      const text = msg(err, tr("courseSyllabus.couldNotShare"));
      if (shared) setShareError(text);
      else toast.push(text, "error");
    } finally {
      setBusy(false);
    }
  }

  function openChapter(target: Syllabus | "new") {
    const last = Math.max(0, ...(data?.documents.map((d) => d.chapter_no ?? 0) ?? []));
    setChapterNo(String(Math.min(100, last + 1)));
    setChapterTitle("");
    setChapterFile(null);
    setConfirmed(false);
    setShareError(null);
    setChapter(target);
  }

  async function saveChapter() {
    if (!chapter || !chapterFile) return;
    const no = Number(chapterNo);
    if (chapter === "new" && !(Number.isInteger(no) && no >= 1 && no <= 100)) {
      setShareError(tr("chapters.numberProblem"));
      return;
    }
    if (data && chapterFile.size > data.max_bytes) {
      setShareError(tr("chapters.tooLarge", { maxMb }));
      return;
    }
    setBusy(true);
    setShareError(null);
    try {
      const form = new FormData();
      form.append("file", chapterFile);
      form.append("rights_confirmed", String(confirmed));
      if (chapter === "new") {
        form.append("chapter_no", String(no));
        if (chapterTitle.trim()) form.append("title", chapterTitle.trim());
      }
      uploaded(
        chapter === "new"
          ? await apiUpload<Syllabus>(base, form, "POST")
          : await apiUpload<Syllabus>(`${base}/${chapter.id}/file`, form, "PUT"),
      );
      setChapter(null);
    } catch (err) {
      setShareError(msg(err, tr("courseSyllabus.couldNotUploadTheFile")));
    } finally {
      setBusy(false);
    }
  }

  const canManage = data?.can_manage ?? false;
  const maxMb = data ? Math.floor(data.max_bytes / (1024 * 1024)) : 10;
  return (
    <Card pad={false}>
      <CardHeader title={data ? tr("courseSyllabus.syllabus", { course_code: data.course_code }) : tr("courseSyllabus.syllabus2")} />
      <div className="card-pad stack gap-3">
        {error && <Alert tone="error">{error}</Alert>}
        {!data && !error && <Spinner />}
        {data && data.documents.length === 0 && (
          <p className="muted" style={{ margin: 0 }}>
            {tr("courseSyllabus.noSyllabusYet")}{canManage ? tr("courseSyllabus.uploadTheSyllabusOrUnit") : ""}
          </p>
        )}
        {data && data.documents.length > 0 && (
          <Table columns={[tr("courseSyllabus.document"), tr("courseSyllabus.text"), tr("courseSyllabus.questions"), ""]}>
            {data.documents.map((d) => (
              <tr key={d.id}>
                <td>
                  <div className="strong">{d.title}</div>
                  <div className="muted text-sm">
                    {d.filename} · {size(d.size_bytes)}
                    {d.page_count ? ` · ${d.page_count} ${d.page_count === 1 ? "page" : "pages"}` : ""}
                  </div>
                  {chat && d.shared_with_students && <Badge tone="info">{tr("courseSyllabus.studentsCanAsk")}</Badge>}
                  {d.readable_by_students && <Badge tone="success">{tr("courseSyllabus.readable")}</Badge>}
                </td>
                <td>
                  {d.text_status === "ready" ? (
                    <span className="text-sm">
                      {tr("courseSyllabus.sectionCount", { n: d.sections.length })}{" "}{tr("courseSyllabus.characters", { total_chars: d.total_chars.toLocaleString("en-IN") })}
                    </span>
                  ) : d.text_status === "reading" ? (
                    <Badge tone="info">{tr("scans.reading")}</Badge>
                  ) : (
                    <Badge tone="warning">
                      {tr(d.scan_error ? "scans.couldNotRead" : d.unread_pages?.length ? "scans.notRead" : "courseSyllabus.noTextFound")}
                    </Badge>
                  )}
                  {d.text_status === "reading" && <div className="muted text-sm">{tr("scans.readingLong")}</div>}
                  {d.text_status !== "reading" && !!d.unread_pages?.length && (
                    <div className="text-sm">
                      {tr("scans.unread", { pages: pageRanges(d.unread_pages) })}
                      {d.scan_error && <div className="muted">{d.scan_error}</div>}
                    </div>
                  )}
                </td>
                <td>{d.questions}</td>
                <td>
                  <div className="row gap-2 wrap">
                    <Button size="sm" variant="ghost" onClick={() => void download(d)} aria-label={tr("courseSyllabus.download2", { title: d.title })}>
                      {tr("courseSyllabus.download")}
                    </Button>
                    {d.sections.length > 0 && (
                      <Button size="sm" variant="ghost" onClick={() => setChecking(d)} aria-label={`${tr("scans.check")}: ${d.title}`}>
                        {tr("scans.check")}
                      </Button>
                    )}
                    {canManage && d.text_status !== "reading" && !!d.unread_pages?.length && (
                      <Button size="sm" variant="secondary" onClick={() => setToRead(d)} aria-label={`${tr("scans.read")}: ${d.title}`}>
                        {tr("scans.read")}
                      </Button>
                    )}
                    {canManage && d.chapter_no != null && (
                      <Button size="sm" variant="ghost" onClick={() => openChapter(d)} aria-label={`${tr("chapters.replace")}: ${d.title}`}>
                        {tr("chapters.replace")}
                      </Button>
                    )}
                    {canManage && (d.readable_by_students ? (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void setReadable(d, false)} aria-label={tr("courseSyllabus.stopReadAria", { title: d.title })}>
                        {tr("courseSyllabus.stopRead")}
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          setConfirmed(false);
                          setShareError(null);
                          setReading(d);
                        }}
                        aria-label={tr("courseSyllabus.letReadAria", { title: d.title })}
                      >
                        {tr("courseSyllabus.letRead")}
                      </Button>
                    ))}
                    {chat && canManage && d.shared_with_students && (
                      <Button size="sm" variant="ghost" disabled={busy} onClick={() => void setShared(d, false)} aria-label={tr("courseSyllabus.stopSharing2", { title: d.title })}>
                        {tr("courseSyllabus.stopSharing")}
                      </Button>
                    )}
                    {chat && canManage && !d.shared_with_students && d.text_status === "ready" && (
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => {
                          setConfirmed(false);
                          setShareError(null);
                          setSharing(d);
                        }}
                        aria-label={tr("courseSyllabus.share2", { title: d.title })}
                      >
                        {tr("courseSyllabus.share")}
                      </Button>
                    )}
                    {canManage && (
                      <Button size="sm" variant="ghost" onClick={() => setDeleting(d)} aria-label={tr("courseSyllabus.delete2", { title: d.title })}>
                        {tr("courseSyllabus.delete")}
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
            <Field label={tr("courseSyllabus.titleOptional")} hint={tr("courseSyllabus.pdfOrPlainTextUp", { maxMb })}>
              <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={200} placeholder={tr("courseSyllabus.cs301SyllabusUnit3Notes")} aria-label={tr("courseSyllabus.syllabusTitle")} />
            </Field>
            <input
              ref={fileRef}
              type="file"
              accept=".pdf,.txt,.md,application/pdf,text/plain,text/markdown"
              hidden
              aria-label={tr("courseSyllabus.syllabusFile")}
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void upload(f);
              }}
            />
            <div className="row gap-2 wrap">
              <Button size="sm" variant="secondary" loading={busy} icon={<Icon.Upload size={14} />} onClick={() => fileRef.current?.click()}>
                {tr("courseSyllabus.uploadSyllabus")}
              </Button>
              <Button size="sm" variant="secondary" disabled={busy} icon={<Icon.Plus size={14} />} onClick={() => openChapter("new")}>
                {tr("chapters.add")}
              </Button>
            </div>
            {uploadError && <Alert tone="error">{uploadError}</Alert>}
          </div>
        )}
        {chat && canManage && data?.documents.some((d) => d.shared_with_students) && (
          <TryChat key={courseId} path={`/institutions/${institutionId}/courses/${courseId}/chat/try`} />
        )}
      </div>
      {checking && <CheckText base={base} doc={checking} onClose={() => setChecking(null)} />}
      {toRead && (
        <ReadPages
          base={base}
          doc={toRead}
          onClose={() => setToRead(null)}
          onStarted={() => {
            setToRead(null);
            reload();
          }}
        />
      )}
      {sharing && (
        <Dialog
          open
          onClose={() => setSharing(null)}
          title={tr("courseSyllabus.shareTitle", { title: sharing.title })}
          actions={
            <>
              <Button variant="ghost" onClick={() => setSharing(null)}>{tr("ui.cancel")}</Button>
              <Button loading={busy} disabled={!confirmed} onClick={() => void setShared(sharing, true)}>
                {tr("courseSyllabus.share")}
              </Button>
            </>
          }
        >
          <div className="stack gap-3">
            <p style={{ margin: 0 }}>{tr("courseSyllabus.shareHelp")}</p>
            <label className="row gap-2">
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              <span>{tr("courseSyllabus.noExamQuestions")}</span>
            </label>
            {shareError && <Alert tone="error">{shareError}</Alert>}
          </div>
        </Dialog>
      )}
      {reading && (
        <Dialog
          open
          onClose={() => setReading(null)}
          title={tr("courseSyllabus.readTitle", { title: reading.title })}
          actions={
            <>
              <Button variant="ghost" onClick={() => setReading(null)}>{tr("ui.cancel")}</Button>
              <Button loading={busy} disabled={!confirmed} onClick={() => void setReadable(reading, true)}>
                {tr("courseSyllabus.letRead")}
              </Button>
            </>
          }
        >
          <div className="stack gap-3">
            <p style={{ margin: 0 }}>{tr("courseSyllabus.readHelp")}</p>
            <label className="row gap-2">
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              <span>{tr("courseSyllabus.noExamQuestions")}</span>
            </label>
            {shareError && <Alert tone="error">{shareError}</Alert>}
          </div>
        </Dialog>
      )}
      {chapter && (
        <Dialog
          open
          onClose={() => setChapter(null)}
          title={chapter === "new" ? tr("chapters.add") : tr("chapters.replaceAria", { title: chapter.title })}
          actions={
            <>
              <Button variant="ghost" onClick={() => setChapter(null)}>{tr("ui.cancel")}</Button>
              <Button loading={busy} disabled={!confirmed || !chapterFile} onClick={() => void saveChapter()}>
                {tr(chapter === "new" ? "chapters.add" : "chapters.replace")}
              </Button>
            </>
          }
        >
          <div className="stack gap-3">
            <p style={{ margin: 0 }}>{chapter === "new" ? tr("chapters.help", { maxMb }) : tr("chapters.replaceHelp")}</p>
            {chapter === "new" && (
              <>
                <Field label={tr("chapters.number")} htmlFor="chapter-no">
                  <Input id="chapter-no" type="number" min={1} max={100} value={chapterNo} onChange={(e) => setChapterNo(e.target.value)} style={{ width: 120 }} />
                </Field>
                <Field label={tr("courseSyllabus.titleOptional")} htmlFor="chapter-title">
                  <Input id="chapter-title" value={chapterTitle} maxLength={180} onChange={(e) => setChapterTitle(e.target.value)} />
                </Field>
              </>
            )}
            <Field label={tr("chapters.file")} htmlFor="chapter-file">
              <input id="chapter-file" type="file" accept=".pdf,application/pdf" onChange={(e) => setChapterFile(e.target.files?.[0] ?? null)} />
            </Field>
            <label className="row gap-2">
              <input type="checkbox" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
              <span>{tr("chapters.rights")}</span>
            </label>
            {shareError && <Alert tone="error">{shareError}</Alert>}
          </div>
        </Dialog>
      )}
      {deleting && (
        <ConfirmDialog
          open
          onClose={() => setDeleting(null)}
          onConfirm={() => void remove(deleting)}
          title={tr("courseSyllabus.delete3", { title: deleting.title })}
          message={tr("courseSyllabus.theFileIsRemovedQuestions")}
          confirmLabel={tr("courseSyllabus.delete")}
          tone="danger"
          loading={busy}
        />
      )}
    </Card>
  );
}
