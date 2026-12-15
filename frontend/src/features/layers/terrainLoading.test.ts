import { describe, expect, it } from "vitest";
import { shownRefusal, type TerrainRefusal } from "./terrainLoading.js";

const UNAVAILABLE: TerrainRefusal = {
  code: "elevation_unavailable",
  note: "Some of the terrain here can't be read just now.",
  retrying: false,
};
const NO_WORDS: TerrainRefusal = { code: "data_integrity_error", note: null, retrying: false };
const RE_SURVEYED: TerrainRefusal = { code: "a_later_code", note: "The terrain is being re-surveyed.", retrying: true };

describe("the refusal the map's notice speaks of", () => {
  it("is the main pane's, or else the comparison pane's", () => {
    expect(shownRefusal({ refusals: { main: UNAVAILABLE, compare: RE_SURVEYED } })).toBe(UNAVAILABLE);
    expect(shownRefusal({ refusals: { main: null, compare: RE_SURVEYED } })).toBe(RE_SURVEYED);
    expect(shownRefusal({ refusals: { main: null, compare: null } })).toBeNull();
  });

  it("is the comparison pane's when the main pane's has no words, so the notice still says why", () => {
    expect(shownRefusal({ refusals: { main: NO_WORDS, compare: UNAVAILABLE } })).toBe(UNAVAILABLE);
  });

  it("is the main pane's when neither has words", () => {
    const busy: TerrainRefusal = { code: "elevation_busy", note: null, retrying: false };
    expect(shownRefusal({ refusals: { main: NO_WORDS, compare: busy } })).toBe(NO_WORDS);
  });
});
