"use client";

/* US-128: the student's exams by month, in the device's time zone. A month
   grid on wide screens, a list by day on phones. */
import { useMemo, useState } from "react";
import { addToCalendar, type CalendarExam, canAdd, examCourse, loadExams, wasMoved } from "@/lib/examCalendar";
import { useT } from "@/lib/i18n";
import { Icon } from "@/components/icons";
import { StudentPage } from "@/components/StudentPage";
import { Alert, AsyncView, Badge, Button, Card, Dialog, StatusBadge, useAsync, useToast } from "@/components/ui";
import "../study.css";

type Planned = CalendarExam & { start: Date };
type Month = { year: number; month: number };

const monthOf = (d: Date): Month => ({ year: d.getFullYear(), month: d.getMonth() });
const step = (m: Month, by: number) => monthOf(new Date(m.year, m.month + by, 1));
const isIn = (d: Date, m: Month) => d.getFullYear() === m.year && d.getMonth() === m.month;
const dayKey = (d: Date) => `${d.getFullYear()}-${d.getMonth()}-${d.getDate()}`;

function zoneName(lang: string, at: Date, timeZone?: string): string {
  return new Intl.DateTimeFormat(lang, { timeZone, timeZoneName: "long" }).formatToParts(at).find((p) => p.type === "timeZoneName")?.value ?? "";
}

export default function CalendarPage() {
  const { t, lang } = useT();
  return (
    <StudentPage title={t("calendar.title")} subtitle={t("calendar.subtitle", { zone: zoneName(lang, new Date()) })}>
      {(institutionId, userId) => <ExamCalendar institutionId={institutionId} userId={userId} />}
    </StudentPage>
  );
}

function ExamCalendar({ institutionId, userId }: { institutionId: number; userId: number }) {
  const state = useAsync<CalendarExam[]>(loadExams, []);
  return (
    <AsyncView state={state}>
      {(all) => <Months exams={all.filter((e) => e.institution_id === institutionId && e.start_at)} userId={userId} />}
    </AsyncView>
  );
}

function Months({ exams, userId }: { exams: CalendarExam[]; userId: number }) {
  const { t, lang } = useT();
  const [shown, setShown] = useState<Month>(() => monthOf(new Date()));
  const [open, setOpen] = useState<Planned | null>(null);
  const [, setAdded] = useState(0); // redraws after adding
  const planned = useMemo(
    () => exams.map((e): Planned => ({ ...e, start: new Date(e.start_at as string) })).sort((a, b) => a.start.getTime() - b.start.getTime()),
    [exams],
  );
  const monthName = (m: Month) => new Date(m.year, m.month, 1).toLocaleDateString(lang, { month: "long", year: "numeric" });
  const time = (e: Planned) => e.start.toLocaleTimeString(lang, { timeStyle: "short" });
  const here = planned.filter((e) => isIn(e.start, shown));
  const following = planned.find((e) => e.start >= new Date(shown.year, shown.month + 1, 1));
  const moved = planned.filter((e) => wasMoved(e, userId));
  const today = dayKey(new Date());

  // Weeks start on Monday; days of the neighbouring months stay empty.
  const first = new Date(shown.year, shown.month, 1);
  const blank = (first.getDay() + 6) % 7;
  const days = new Date(shown.year, shown.month + 1, 0).getDate();
  const cells = Array.from({ length: Math.ceil((blank + days) / 7) * 7 }, (_, i) => {
    const day = i - blank + 1;
    return day < 1 || day > days ? null : new Date(shown.year, shown.month, day);
  });
  const weeks = Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
  const weekday = (i: number, style: "short" | "long") => new Date(2024, 0, 1 + i).toLocaleDateString(lang, { weekday: style }); // 1 January 2024 was a Monday

  return (
    <div className="stack gap-4">
      {moved.length > 0 && (
        <Alert tone="warning">
          {t("calendar.movedList", { n: moved.length })}{" "}
          {moved.map((e) => (
            <Button key={e.id} size="sm" variant="secondary" onClick={() => setOpen(e)}>{e.title}</Button>
          ))}
        </Alert>
      )}
      <div className="row between wrap gap-2">
        <h2 aria-live="polite" style={{ margin: 0 }}>{monthName(shown)}</h2>
        <div className="row gap-2">
          <Button variant="secondary" size="sm" onClick={() => setShown(monthOf(new Date()))} disabled={isIn(new Date(), shown)}>{t("calendar.today")}</Button>
          <Button variant="secondary" size="sm" aria-label={t("calendar.previous")} icon={<Icon.ChevronLeft size={16} />} onClick={() => setShown(step(shown, -1))} />
          <Button variant="secondary" size="sm" aria-label={t("calendar.next")} icon={<Icon.ChevronRight size={16} />} onClick={() => setShown(step(shown, 1))} />
        </div>
      </div>

      {here.length === 0 && (
        <Card className="stack gap-3">
          <p style={{ margin: 0 }}>{t("calendar.none", { month: monthName(shown) })}</p>
          {following ? (
            <div><Button onClick={() => setShown(monthOf(following.start))}>{t("calendar.goTo", { month: monthName(monthOf(following.start)) })}</Button></div>
          ) : (
            <p className="muted text-sm" style={{ margin: 0 }}>{t("calendar.noneLater")}</p>
          )}
        </Card>
      )}

      <Card pad={false} className="month-grid">
        <table aria-label={monthName(shown)}>
          <thead>
            <tr>{weeks[0].map((_, i) => <th key={i} scope="col" abbr={weekday(i, "long")}>{weekday(i, "short")}</th>)}</tr>
          </thead>
          <tbody>
            {weeks.map((week, w) => (
              <tr key={w}>
                {week.map((day, i) => (
                  <td key={i} className={day && dayKey(day) === today ? "today" : undefined} aria-current={day && dayKey(day) === today ? "date" : undefined}>
                    {day && <span className="day-number">{day.getDate().toLocaleString(lang)}</span>}
                    {day && here.filter((e) => dayKey(e.start) === dayKey(day)).map((e) => (
                      <button key={e.id} type="button" className={`exam-chip ${e.practice ? "practice" : ""}`} onClick={() => setOpen(e)}>
                        <span className="strong">{time(e)}</span> {e.title}
                        <span className="exam-chip-more">
                          {[e.practice ? t("calendar.practice") : "", examCourse(e), t("common.minutes", { n: e.duration_minutes })].filter(Boolean).join(" · ")}
                        </span>
                      </button>
                    ))}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </Card>

      {here.length > 0 && (
        <ul className="month-list">
          {here.map((e, i) => (
            <li key={e.id}>
              {(i === 0 || dayKey(here[i - 1].start) !== dayKey(e.start)) && (
                <h3>{e.start.toLocaleDateString(lang, { weekday: "long", day: "numeric", month: "long" })}</h3>
              )}
              <button type="button" className={`exam-chip ${e.practice ? "practice" : ""}`} onClick={() => setOpen(e)}>
                <span className="strong">{time(e)}</span> {e.title}
                <span className="exam-chip-more">
                  {[e.practice ? t("calendar.practice") : "", examCourse(e), t("common.minutes", { n: e.duration_minutes })].filter(Boolean).join(" · ")}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {open && <Details exam={open} userId={userId} onClose={() => setOpen(null)} onAdded={() => setAdded((n) => n + 1)} />}
    </div>
  );
}

function Details({ exam, userId, onClose, onAdded }: { exam: Planned; userId: number; onClose: () => void; onAdded: () => void }) {
  const { t, lang } = useT();
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const moved = wasMoved(exam, userId);
  const at = (d: Date, timeZone?: string) => d.toLocaleString(lang, { dateStyle: "full", timeStyle: "short", timeZone });
  const end = exam.end_at ? new Date(exam.end_at) : null;
  // The college's zone matters only when its clock shows another time.
  const elsewhere = exam.time_zone && at(exam.start, exam.time_zone) !== at(exam.start) ? exam.time_zone : null;

  async function add() {
    setBusy(true);
    setError(null);
    try {
      await addToCalendar(exam, userId);
      toast.push(t("calendar.added"), "success");
      onAdded();
    } catch (err) {
      setError(err instanceof Error ? err.message : t("calendar.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog
      open
      onClose={onClose}
      title={exam.title}
      actions={
        <>
          <Button variant="ghost" onClick={onClose}>{t("integrity.close")}</Button>
          {canAdd(exam) && (
            <Button loading={busy} onClick={() => void add()} icon={<Icon.Calendar size={16} />}>{t(moved ? "calendar.addAgain" : "calendar.add")}</Button>
          )}
        </>
      }
    >
      <div className="stack gap-3">
        <div className="row gap-2 wrap">
          <Badge tone={exam.practice ? "success" : "accent"}>{t(exam.practice ? "calendar.practice" : "calendar.exam")}</Badge>
          <StatusBadge status={exam.status} />
        </div>
        {examCourse(exam) && <p style={{ margin: 0 }}>{examCourse(exam)}</p>}
        <dl className="profile-dl">
          <div className="profile-row"><dt className="muted text-sm">{t("calendar.starts")}</dt><dd className="text-sm">{at(exam.start)}, {zoneName(lang, exam.start)}</dd></div>
          {end && <div className="profile-row"><dt className="muted text-sm">{t("calendar.ends")}</dt><dd className="text-sm">{at(end)}</dd></div>}
          <div className="profile-row"><dt className="muted text-sm">{t("calendar.length")}</dt><dd className="text-sm">{t("common.minutes", { n: exam.duration_minutes })}</dd></div>
        </dl>
        {elsewhere && (
          <p className="muted text-sm" style={{ margin: 0 }}>
            {t("calendar.zoneNote", { zone: zoneName(lang, exam.start, elsewhere), when: at(exam.start, elsewhere) })}
          </p>
        )}
        {moved && <Alert tone="warning">{t("calendar.moved")}</Alert>}
        {error && <Alert tone="error">{error}</Alert>}
      </div>
    </Dialog>
  );
}
