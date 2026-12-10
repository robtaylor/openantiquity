import { afterAll, describe, expect, it, vi } from "vitest";
import { formatDate } from "../features/finding/describe.js";
import { dateText as investigationDate } from "../features/investigations/describe.js";
import { joinedWords } from "../features/people/describe.js";

// A reader west of Greenwich. Set before the formatters are made, since each takes the zone it was made in.
vi.hoisted(() => vi.stubEnv("TZ", "America/Los_Angeles"));

afterAll(() => {
  vi.unstubAllEnvs();
});

// A source's date with no time is stored as midnight UTC.
const DATE_ONLY = "2019-06-01T00:00:00Z";
// Half past midnight in British Summer Time.
const JUST_AFTER_MIDNIGHT = "2026-07-01T23:30:00Z";

describe("dates", () => {
  it("are formatted in the zone of the reader under test, so the test means something", () => {
    expect(new Intl.DateTimeFormat().resolvedOptions().timeZone).toBe("America/Los_Angeles");
  });

  it("show a date with no time as the day written, wherever the reader is", () => {
    expect(formatDate(DATE_ONLY)).toBe("1 June 2019");
    expect(investigationDate(DATE_ONLY)).toBe("1 June 2019");
  });

  it("show a time in winter as its day in Britain, which is its UTC day", () => {
    // Greenwich Mean Time: the last half-hour of the day is still that day, here and in Britain.
    expect(formatDate("2026-12-05T23:30:00Z")).toBe("5 December 2026");
    expect(investigationDate("2026-12-05T23:30:00Z")).toBe("5 December 2026");
    expect(formatDate("2026-12-06T00:00:00Z")).toBe("6 December 2026");
  });

  it("show a time as its day in Britain, on a finding's page and in investigations alike", () => {
    expect(formatDate(JUST_AFTER_MIDNIGHT)).toBe("2 July 2026");
    expect(investigationDate(JUST_AFTER_MIDNIGHT)).toBe("2 July 2026");
    expect(joinedWords("2026-10-31T23:30:00Z")).toBe("Joined October 2026");
    expect(joinedWords("2026-09-30T23:30:00Z")).toBe("Joined October 2026");
  });
});
