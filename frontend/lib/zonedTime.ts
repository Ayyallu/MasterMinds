/* Date helpers that work in an explicit IANA time zone (the exam's or the
   institution's), not the viewer's browser zone. No dependencies. */

function partsIn(date: Date, timeZone: string) {
  const fmt = new Intl.DateTimeFormat("en-US", {
    timeZone,
    hourCycle: "h23",
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
  const get = (type: string) => Number(fmt.formatToParts(date).find((p) => p.type === type)?.value ?? 0);
  return { y: get("year"), mo: get("month"), d: get("day"), h: get("hour"), mi: get("minute"), s: get("second") };
}

/** Milliseconds to add to UTC to get wall-clock time in `timeZone` at `date`. */
function offsetMs(date: Date, timeZone: string): number {
  const p = partsIn(date, timeZone);
  return Date.UTC(p.y, p.mo - 1, p.d, p.h, p.mi, p.s) - Math.floor(date.getTime() / 1000) * 1000;
}

export function safeZone(timeZone: string | null | undefined): string {
  if (!timeZone) return "UTC";
  try {
    new Intl.DateTimeFormat("en-US", { timeZone });
    return timeZone;
  } catch {
    return "UTC";
  }
}

/** "12 Dec 2026, 09:30" shown in the given zone. */
export function formatInZone(iso: string | null | undefined, timeZone: string): string {
  if (!iso) return "—";
  return new Intl.DateTimeFormat(undefined, {
    timeZone: safeZone(timeZone),
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(iso));
}

/** Converts a `<input type="datetime-local">` value, read as wall time in `timeZone`, to an ISO UTC string. */
export function zonedLocalToIso(local: string, timeZone: string): string {
  const [datePart, timePart = "00:00"] = local.split("T");
  const [y, mo, d] = datePart.split("-").map(Number);
  const [h, mi] = timePart.split(":").map(Number);
  const zone = safeZone(timeZone);
  const asUtc = Date.UTC(y, mo - 1, d, h, mi);
  // Two passes settle the offset across DST changes.
  let guess = asUtc - offsetMs(new Date(asUtc), zone);
  guess = asUtc - offsetMs(new Date(guess), zone);
  return new Date(guess).toISOString();
}

/** ISO UTC string -> `datetime-local` value showing wall time in `timeZone`. */
export function isoToZonedLocal(iso: string, timeZone: string): string {
  const p = partsIn(new Date(iso), safeZone(timeZone));
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${p.y}-${pad(p.mo)}-${pad(p.d)}T${pad(p.h)}:${pad(p.mi)}`;
}
