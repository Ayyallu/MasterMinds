/* US-127: the demo of the exam screen. Its questions belong to MasterMinds;
   nothing about it is sent to the server. */
import type { Answer, Question } from "@/components/ExamScreen";
import type { MessageKey } from "@/lib/i18n";

export const DEMO_SECONDS = 5 * 60;

export function demoQuestions(t: (key: MessageKey) => string): Question[] {
  const options = (...texts: string[]) => texts.map((text, i) => ({ id: i + 1, text }));
  const all: Pick<Question, "type" | "text" | "options">[] = [
    { type: "single_mcq", text: t("demo.q1"), options: options(t("demo.q1a"), t("demo.q1b"), t("demo.q1c")) },
    { type: "multi_mcq", text: t("demo.q2"), options: options("2", "5", "8", "11") },
    { type: "true_false", text: t("demo.q3"), options: options(t("demo.true"), t("demo.false")) },
    { type: "numerical", text: t("demo.q4"), options: [] },
    { type: "short_answer", text: t("demo.q5"), options: [] },
  ];
  return all.map((q, i) => ({ ...q, question_version_id: i + 1, marks: 1, answer: null as Answer | null }));
}

const key = (userId: number) => `mm_demo_done_${userId}`;

export function demoDone(userId: number): boolean {
  try {
    return window.localStorage.getItem(key(userId)) !== null;
  } catch {
    return false;
  }
}

export function rememberDemo(userId: number): void {
  try {
    window.localStorage.setItem(key(userId), "1");
  } catch {
    /* storage unavailable: it is offered again */
  }
}
