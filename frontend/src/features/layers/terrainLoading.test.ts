import { describe, expect, it } from "vitest";
import { COARSE_MARK } from "../../map/style.js";
import { refusalIsOf, shownRefusal, type TerrainRefusal } from "./terrainLoading.js";

const UNAVAILABLE: TerrainRefusal = {
  code: "elevation_unavailable",
  note: "Some of the terrain here can't be read just now.",
  retrying: false,
};
const NO_WORDS: TerrainRefusal = { code: "data_integrity_error", note: null, retrying: false };
const RE_SURVEYED: TerrainRefusal = { code: "a_later_code", note: "The terrain is being re-surveyed.", retrying: true };

describe("whose a refused tile is", () => {
  const PREFIX = "https://fieldclub.test/tiles/lidar/composite/";

  it("is the view's when its address starts as the view's do", () => {
    expect(refusalIsOf(PREFIX, `${PREFIX}14/8106/5444.png?v=t1`)).toBe(true);
  });

  it("isn't the view's when it is another view's, or the pane shows no terrain", () => {
    expect(refusalIsOf(PREFIX, "https://fieldclub.test/tiles/lidar/slope/14/8106/5444.png?v=t1")).toBe(false);
    expect(refusalIsOf(null, `${PREFIX}14/8106/5444.png?v=t1`)).toBe(false);
  });

  it("isn't the view's when it is a tile of the coarse stand-in under it, which leaves nothing blank", () => {
    expect(refusalIsOf(PREFIX, `${PREFIX}12/2026/1361.png?v=t1${COARSE_MARK}`)).toBe(false);
  });
});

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
