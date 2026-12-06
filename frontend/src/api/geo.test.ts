// @vitest-environment node
import { describe, expect, it } from "vitest";
import { GeoPointError, isFromFineData, parseGeoPoint } from "./geo.js";

describe("parseGeoPoint", () => {
  const answer = { grid_ref: "SU 1023 6996", nation: "england", elevation: 162.4, elevation_status: "ready" };

  it("reads the nearest place, and treats a missing or broken one as none", () => {
    expect(
      parseGeoPoint({ ...answer, place: { name: "Avebury", kind: "village", distance_m: 640, source: null } }),
    ).toEqual({ ...answer, elevation_note: null, place: { name: "Avebury", kind: "village", distance_m: 640 } });
    expect(parseGeoPoint({ ...answer, place: null }).place).toBeNull();
    expect(parseGeoPoint(answer).place).toBeNull();
    expect(parseGeoPoint({ ...answer, place: { name: "Avebury" } }).place).toBeNull();
  });

  it("keeps where the height came from, a status this build doesn't know among them", () => {
    for (const status of ["ready", "preparing", "failed", "not_mirrored", "none", "from_a_later_server"]) {
      expect(parseGeoPoint({ ...answer, elevation_status: status }).elevation_status).toBe(status);
    }
  });

  it("keeps the server's note on the height, and reads an older server's answer, which has none, as no note", () => {
    const note = "The one-metre LIDAR here is being fetched now.";
    expect(parseGeoPoint({ ...answer, elevation_status: "preparing", elevation_note: note }).elevation_note).toBe(note);
    expect(parseGeoPoint(answer).elevation_note).toBeNull();
    expect(parseGeoPoint({ ...answer, elevation_note: 3 }).elevation_note).toBeNull();
  });

  it("refuses an answer that doesn't say where its height came from", () => {
    const { elevation_status: _left, ...older } = answer;
    expect(() => parseGeoPoint(older)).toThrow(GeoPointError);
  });
});

describe("isFromFineData", () => {
  it("is true only for a height the one-metre data gave", () => {
    expect(isFromFineData({ elevation: 162.4, elevation_status: "ready" })).toBe(true);
    for (const status of ["preparing", "failed", "not_mirrored", "none", "from_a_later_server"]) {
      expect(isFromFineData({ elevation: 162.4, elevation_status: status })).toBe(false);
    }
    expect(isFromFineData({ elevation: null, elevation_status: "ready" })).toBe(false);
  });
});
