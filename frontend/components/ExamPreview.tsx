import { tr } from "@/lib/i18n";

/* Sample content, in English like the stored questions of a college. */
const OPTIONS = ["Round robin", "First come, first served", "Shortest job first", "First in, first out"];
const CHOSEN = 2;
const TOTAL = 12;
const CURRENT = 4;

/** A still of the exam screen: what a student sees while writing. Decoration only. */
export function ExamPreview() {
  return (
    <div className="exam-preview" aria-hidden="true">
      <div className="exam-preview-head">
        <strong><bdi>Operating Systems, <span style={{ whiteSpace: "nowrap" }}>CIA-1</span></bdi></strong>
        <span className="row gap-4">
          <span className="exam-preview-meta">{tr("exam.saved")}</span>
          <span className="exam-preview-time">24:18</span>
        </span>
      </div>
      <div className="exam-preview-body">
        <div className="row between exam-preview-meta">
          <span>{tr("exam.questionOf", { n: CURRENT, total: TOTAL })}</span>
          <span>{tr("exam.marks", { n: 2 })}</span>
        </div>
        <div dir="ltr">
          <p className="exam-preview-q">Which scheduling method can keep a long process waiting forever?</p>
          {OPTIONS.map((text, i) => (
            <div key={text} className={`exam-preview-option ${i === CHOSEN ? "on" : ""}`}>
              <span className="bubble">{"ABCD"[i]}</span>
              {text}
            </div>
          ))}
        </div>
        <div className="row between exam-preview-nav">
          <span>{tr("exam.previous")}</span>
          <span>{tr("exam.next")}</span>
        </div>
        <div className="exam-preview-map">
          {Array.from({ length: TOTAL }, (_, i) => i + 1).map((n) => (
            <span key={n} className={`bubble ${n <= CURRENT ? "done" : ""} ${n === CURRENT ? "now" : ""}`}>{n}</span>
          ))}
        </div>
      </div>
    </div>
  );
}
