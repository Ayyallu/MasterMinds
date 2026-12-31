/** A date without a time, whatever the time zone of the device. */
export function certificateDate(day: string, lang: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString(lang, { dateStyle: "long", timeZone: "UTC" });
}
