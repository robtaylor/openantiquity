import { describe, expect, it } from "vitest";
import { ApiError } from "../../../api/client.js";
import { MAX_WAIT_MS } from "../../../map/patientTiles.js";
import { PROFILE_NOTES } from "../../../test/fixtures/terrainNotes.js";
import { profileRefusal, profileWait } from "./api.js";

function putOff(
  waitMs: number | null,
  status = 429,
  code = "rate_limited",
  note: string | null = PROFILE_NOTES[code] ?? null,
): ApiError {
  return new ApiError(status, code, "Not now.", { retryAfterMs: waitMs, note });
}

describe("how long a refused profile waits", () => {
  it("waits the time the server named", () => {
    expect(profileWait(putOff(2000))).toBe(2000);
    expect(profileWait(putOff(MAX_WAIT_MS, 503, "elevation_unavailable"))).toBe(MAX_WAIT_MS);
  });

  it("isn't asked for again on its own when the server names a wait longer than a tile is waited for", () => {
    expect(profileWait(putOff(MAX_WAIT_MS + 1000))).toBeNull();
    expect(profileWait(putOff(60_000, 503, "elevation_unavailable"))).toBeNull();
    // It still says why, so the panel offers Try again with the reason at once.
    expect(profileRefusal(putOff(60_000))?.words).toBe("Too many height profiles have been asked for just now.");
  });

  it("isn't asked for again when the server names no wait, or for any other failure", () => {
    expect(profileWait(putOff(null))).toBeNull();
    expect(profileWait(new ApiError(500, "server_error", "Oops"))).toBeNull();
    expect(profileWait(new Error("Failed to fetch"))).toBeNull();
  });
});

describe("why a profile was put off", () => {
  it("is null words, with the wait still named, from a server that sends no note", () => {
    expect(profileRefusal(putOff(2000, 503, "elevation_preparing", null))).toEqual({ words: null, wait: 2000 });
    expect(profileWait(putOff(2000, 503, "elevation_preparing", null))).toBe(2000);
  });

  it("is read from the refusal's code, whatever status carries it", () => {
    expect(profileRefusal(putOff(2000, 503, "rate_limited"))?.words).toBe(
      "Too many height profiles have been asked for just now.",
    );
    expect(profileRefusal(putOff(2000, 429, "elevation_unavailable"))?.words).toBe(
      "The heights along this line can't be read just now.",
    );
    expect(profileRefusal(putOff(2000, 503, "elevation_busy"))?.words).toBe(
      "The heights along this line can't be read just now.",
    );
    expect(profileRefusal(putOff(2000, 503, "tiles_busy"))).toBeNull();
    expect(profileRefusal(putOff(2000, 502, "elevation_fetch_failed"))).toBeNull();
  });
});
