/* US-128: which exams this person has put into their own calendar, kept on this
   device only. Times are the ones that were added, so a moved exam is noticed. */
import { api, apiBlob } from "@/lib/api";
import { saveBlob } from "@/lib/files";

export type CalendarExam = {
  id: number;
  institution_id: number;
  title: string;
  course_code?: string | null;
  course_name?: string | null;
  offering_name?: string | null;
  status: string;
  start_at: string | null;
  end_at: string | null;
  time_zone?: string;
  duration_minutes: number;
  practice?: boolean;
};
type Added = Record<string, { start: number; end: number }>;

const key = (userId: number) => `mm_calendar_${userId}`;

function load(userId: number): Added {
  try {
    const found: unknown = JSON.parse(window.localStorage.getItem(key(userId)) ?? "{}");
    return found && typeof found === "object" ? (found as Added) : {};
  } catch {
    return {};
  }
}

const times = (exam: CalendarExam) => ({ start: Date.parse(exam.start_at ?? ""), end: Date.parse(exam.end_at ?? "") });

export const canAdd = (exam: CalendarExam) =>
  (exam.status === "scheduled" || exam.status === "live") && !!exam.start_at && !!exam.end_at;

/** Added on this device, and then planned for another time. */
export function wasMoved(exam: CalendarExam, userId: number): boolean {
  const added = load(userId)[exam.id];
  const now = times(exam);
  return !!added && canAdd(exam) && (added.start !== now.start || added.end !== now.end);
}

export async function addToCalendar(exam: CalendarExam, userId: number): Promise<void> {
  const file = await apiBlob(`/student/exams/${exam.id}/calendar.ics`);
  saveBlob(file, `exam-${exam.id}.ics`);
  try {
    window.localStorage.setItem(key(userId), JSON.stringify({ ...load(userId), [exam.id]: times(exam) }));
  } catch {
    /* storage unavailable: a later move is then not noticed */
  }
}

export const loadExams = () => api<CalendarExam[]>("/student/exams");

export const examCourse = (exam: CalendarExam) =>
  exam.course_code ? `${exam.course_code} ${exam.course_name ?? ""}`.trim() : exam.offering_name ?? "";
