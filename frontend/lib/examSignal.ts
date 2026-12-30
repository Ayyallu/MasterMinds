/* US-112: tells the server every 30 seconds that the exam screen is still
   connected, for the staff's live view. A failed signal is not repeated: the
   next one follows soon, and the saving of answers must never wait for it. */
import { api } from "@/lib/api";

const EVERY_MS = 30_000;
/** A whole class starts in the same minute, so the first signals are spread. */
const FIRST_WITHIN_MS = 5_000;

export function sendSignals(attemptId: string | number): () => void {
  let timer: ReturnType<typeof setTimeout>;
  let stopped = false;
  const send = async () => {
    try {
      await api(`/attempts/${attemptId}/signal`, { method: "POST" });
    } catch {
      /* offline or the attempt has ended */
    }
    if (!stopped) timer = setTimeout(send, EVERY_MS);
  };
  timer = setTimeout(send, Math.random() * FIRST_WITHIN_MS);
  return () => {
    stopped = true;
    clearTimeout(timer);
  };
}
