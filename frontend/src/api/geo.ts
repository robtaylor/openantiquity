import { apiFetch } from "./client.js";
import { isFiniteNumber, isRecord } from "./guards.js";
import type { components } from "./schema.js";

/** Where a point's height came from, each value the generated schema knows. */
export type KnownElevationStatus = components["schemas"]["GeoPoint"]["elevation_status"];

/**
 * `GET /geo/point?lon=&lat=`: what the server knows about one spot, read
 * from the parts the frontend uses:
 *
 *     {"grid_ref": "SU 10235 69874", "nation": "england", "elevation": 162.4,
 *      "elevation_status": "ready",
 *      "place": {"name": "Avebury", "kind": "village", "distance_m": 640}}
 *
 * `elevation` is the ground height in metres, or null where nothing has a
 * height. It is from the one-metre data only when `elevation_status` is
 * `ready`. Otherwise it is the coarser national overview's, or there is
 * none, and the status says why: `none` where there is no one-metre data,
 * `not_mirrored` where it exists but isn't in the server's copy, `preparing`
 * while it is being added and `failed` while it couldn't be read lately. A
 * status a later server adds is kept as it is sent (`KnownElevationStatus`
 * lists the ones this build knows). `place` is the nearest settlement within
 * 10 km, or null. Other fields the server leaves out come back as null.
 */
export interface GeoPoint {
  grid_ref: string | null;
  nation: string | null;
  elevation: number | null;
  elevation_status: string;
  /** Why the height isn't from the one-metre data, in the server's words, or null. Absent from an older server. */
  elevation_note: string | null;
  place: NearbyPlace | null;
}

/** True when the height is from the one-metre data, not the overview's. */
export function isFromFineData(point: Pick<GeoPoint, "elevation" | "elevation_status">): boolean {
  return point.elevation !== null && point.elevation_status === "ready";
}

export interface NearbyPlace {
  name: string;
  kind: string;
  distance_m: number;
}

function parsePlace(value: unknown): NearbyPlace | null {
  if (!isRecord(value) || typeof value.name !== "string" || value.name === "") return null;
  if (!isFiniteNumber(value.distance_m)) return null;
  return { name: value.name, kind: typeof value.kind === "string" ? value.kind : "", distance_m: value.distance_m };
}

export class GeoPointError extends Error {
  constructor(message: string) {
    super(`Unexpected /geo/point answer: ${message}`);
    this.name = "GeoPointError";
  }
}

export function parseGeoPoint(value: unknown): GeoPoint {
  if (!isRecord(value)) throw new GeoPointError("not an object");
  const {
    grid_ref: gridRef,
    nation,
    elevation,
    elevation_status: elevationStatus,
    elevation_note: elevationNote,
    place,
  } = value;
  if (gridRef !== undefined && gridRef !== null && typeof gridRef !== "string") {
    throw new GeoPointError('"grid_ref" is not text');
  }
  if (elevation !== undefined && elevation !== null && !isFiniteNumber(elevation)) {
    throw new GeoPointError('"elevation" is not a number');
  }
  if (typeof elevationStatus !== "string" || elevationStatus === "") {
    throw new GeoPointError('"elevation_status" is missing');
  }
  return {
    grid_ref: typeof gridRef === "string" && gridRef !== "" ? gridRef : null,
    nation: typeof nation === "string" ? nation : null,
    elevation: typeof elevation === "number" ? elevation : null,
    elevation_status: elevationStatus,
    elevation_note: typeof elevationNote === "string" && elevationNote !== "" ? elevationNote : null,
    place: parsePlace(place),
  };
}

export async function fetchGeoPoint(lng: number, lat: number, signal?: AbortSignal): Promise<GeoPoint> {
  const body = await apiFetch<unknown>("/geo/point", {
    query: { lon: lng, lat },
    signal,
  });
  return parseGeoPoint(body);
}
