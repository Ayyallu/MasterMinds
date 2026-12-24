"use client";

/* US-63, US-65: staff ask the chatbot of a course, or of the college,
   a question, as students would. Nothing is saved; the cost counts against the college's AI budget. */
import { useId, useState } from "react";
import { api } from "@/lib/api";
import { tr } from "@/lib/i18n";
import { MathText } from "@/components/MathText";
import { Alert, Button, Field, Textarea } from "@/components/ui";

type Reply = {
  status: "answered" | "not_found" | "distress" | "declined" | "personal";
  answer: string;
  sources: { title: string; label: string }[];
};

const NO_ANSWER = {
  not_found: "tryChat.notFound",
  distress: "tryChat.distress",
  declined: "tryChat.declined",
  personal: "tryChat.personal",
} as const;

export function TryChat({ path }: { path: string }) {
  const id = useId();
  const [question, setQuestion] = useState("");
  const [reply, setReply] = useState<Reply | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function ask(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    setReply(null);
    try {
      setReply(await api<Reply>(path, {
        method: "POST",
        body: { question: question.trim() },
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : tr("tryChat.failed"));
    } finally {
      setBusy(false);
    }
  }

  return (
    <form className="stack gap-3" onSubmit={ask}>
      <Field label={tr("tryChat.title")} htmlFor={id} hint={tr("tryChat.hint")}>
        <Textarea id={id} rows={2} maxLength={1000} value={question} onChange={(e) => setQuestion(e.target.value)} />
      </Field>
      <div>
        <Button type="submit" size="sm" variant="secondary" loading={busy} disabled={!question.trim()}>
          {tr("tryChat.ask")}
        </Button>
      </div>
      <div aria-live="polite" className="stack gap-2">
        {reply?.status === "answered" && (
          <>
            <p className="break-any" style={{ margin: 0, whiteSpace: "pre-wrap" }}><MathText text={reply.answer} /></p>
            <p className="muted text-sm" style={{ margin: 0 }}>
              {tr("tryChat.from", { pages: reply.sources.map((s) => `${s.title}, ${s.label}`).join("; ") })}
            </p>
          </>
        )}
        {reply && reply.status !== "answered" && <Alert tone="info">{tr(NO_ANSWER[reply.status])}</Alert>}
      </div>
      {error && <Alert tone="error">{error}</Alert>}
    </form>
  );
}
