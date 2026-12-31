"use client";

/* US-126: files that faculty let the students of a course read. Each one is
   loaded when it is opened; the server checks the right to it every time. */
import { useEffect, useState } from "react";
import { api, apiBlob, examLock } from "@/lib/api";
import { saveBlob } from "@/lib/files";
import { useT } from "@/lib/i18n";
import { Icon } from "@/components/icons";
import { StudentPage } from "@/components/StudentPage";
import { Alert, AsyncView, Button, Card, CardHeader, EmptyState, useAsync, useToast } from "@/components/ui";

type File = { id: number; title: string; filename: string; content_type: string; size_bytes: number; page_count: number | null };
type Course = { id: number; code: string; name: string; locked: boolean; locked_until: string | null; files: File[] };

const LOCK_CHECK_MS = 60_000;

function size(bytes: number): string {
  return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function MaterialPage() {
  const { t } = useT();
  return (
    <StudentPage title={t("material.title")} subtitle={t("material.subtitle")}>
      {(institutionId) => <Material institutionId={institutionId} />}
    </StudentPage>
  );
}

function Material({ institutionId }: { institutionId: number }) {
  const { t, lang } = useT();
  const toast = useToast();
  const state = useAsync<{ courses: Course[] }>(() => api(`/student/material?institution_id=${institutionId}`), [institutionId]);
  const { reload } = state;
  const [busy, setBusy] = useState<string | null>(null);

  // An exam may begin or end while the page is open.
  useEffect(() => {
    const timer = window.setInterval(reload, LOCK_CHECK_MS);
    const onVisible = () => {
      if (document.visibilityState === "visible") reload();
    };
    document.addEventListener("visibilitychange", onVisible);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisible);
    };
  }, [reload]);

  async function load(file: File, how: "open" | "save") {
    // The tab is made at once: browsers block one that opens after a wait.
    const tab = how === "open" ? window.open("", "_blank") : null;
    setBusy(`${how}-${file.id}`);
    try {
      const blob = await apiBlob(`/student/material/${file.id}`);
      if (tab) {
        const type = file.content_type === "application/pdf" ? file.content_type : "text/plain;charset=utf-8";
        tab.location.href = URL.createObjectURL(new Blob([blob], { type }));
      } else {
        saveBlob(blob, file.filename);
      }
    } catch (err) {
      tab?.close();
      toast.push(err instanceof Error ? err.message : t("material.failed"), "error");
      if (examLock(err)) reload();
    } finally {
      setBusy(null);
    }
  }

  return (
    <AsyncView state={state}>
      {({ courses }) =>
        courses.length === 0 ? (
          <Card>
            <EmptyState icon={<Icon.Book size={24} />} title={t("material.none")}>{t("material.noneBody")}</EmptyState>
          </Card>
        ) : (
          <div className="stack gap-6">
            {courses.map((course) => (
              <Card key={course.id} pad={false}>
                <CardHeader title={`${course.code} ${course.name}`} />
                {course.locked ? (
                  <div className="card-pad">
                    <Alert tone="info">
                      {course.locked_until
                        ? t("material.lockedUntil", { when: new Date(course.locked_until).toLocaleString(lang, { dateStyle: "medium", timeStyle: "short" }) })
                        : t("material.locked")}
                    </Alert>
                  </div>
                ) : (
                  <ul className="dash-list">
                    {course.files.map((file) => (
                      <li key={file.id} className="dash-row">
                        <div className="stack" style={{ minWidth: 0 }}>
                          <span className="strong break-any">{file.title}</span>
                          <span className="muted text-sm">
                            {[
                              file.content_type === "application/pdf" ? "PDF" : "TXT",
                              file.page_count ? t("material.pages", { n: file.page_count }) : "",
                              size(file.size_bytes),
                            ].filter(Boolean).join(" · ")}
                          </span>
                        </div>
                        <div className="row gap-2">
                          <Button size="sm" loading={busy === `open-${file.id}`} disabled={busy !== null} onClick={() => void load(file, "open")} aria-label={t("material.openAria", { title: file.title })}>
                            {t("material.open")}
                          </Button>
                          <Button size="sm" variant="secondary" loading={busy === `save-${file.id}`} disabled={busy !== null} onClick={() => void load(file, "save")} aria-label={t("material.saveAria", { title: file.title })}>
                            {t("material.save")}
                          </Button>
                        </div>
                      </li>
                    ))}
                  </ul>
                )}
              </Card>
            ))}
          </div>
        )
      }
    </AsyncView>
  );
}
