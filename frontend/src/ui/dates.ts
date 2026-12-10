/**
 * Every date the interface shows as a day is the day in Britain, whatever the reader's own zone.
 * A source's date with no time is stored as midnight UTC, which is that same day in Britain in
 * summer and winter alike, so it shows as the day written.
 */
export const BRITISH_TIME = "Europe/London";

const DAY = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "long",
  year: "numeric",
  timeZone: BRITISH_TIME,
});

/** "1 November 2026", or null when `iso` is empty or isn't a time. */
export function dayText(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : DAY.format(date);
}
