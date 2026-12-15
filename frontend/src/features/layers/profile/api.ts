import { ApiError, apiFetch } from "../../../api/client.js";
import type { components, operations } from "../../../api/schema.js";
import { MAX_WAIT_MS } from "../../../map/patientTiles.js";
import type { ItemIn } from "../../investigations/api.js";
import { type LngLat, lineLengthM, sampleCount } from "./line.js";

/** `POST /terrain/profile`, as the generated schema has it. */
export type ProfileOut = operations["terrain_profile"]["responses"][200]["content"]["application/json"];
export type ProfileSample = components["schemas"]["ProfileSample"];
/** The request, with `samples` optional as the route has it: it defaults when left out. */
type ProfileRequest = Omit<components["schemas"]["ProfileRequest"], "samples"> & { samples?: number };

/**
 * The samples a profile asks for, `ProfileData` for an investigation as well as the request. With no limit
 * from the server, none is named and the server's own number is used, as the schema's default says.
 */
export function profileSamples(points: readonly LngLat[], maxSamples: number | null): { samples?: number } {
  const samples = sampleCount(lineLengthM(points), maxSamples);
  return samples === null ? {} : { samples };
}

/**
 * The notebook item for a profile. The generated type marks `samples`
 * required because the route gives it a default, which is the one reason
 * for the cast: the route accepts the item with it left out.
 */
export function profileItem(points: readonly LngLat[], maxSamples: number | null): ItemIn {
  const line = { type: "LineString" as const, coordinates: points.map(([lng, lat]): [number, number] => [lng, lat]) };
  return { kind: "profile", profile: { line, ...profileSamples(points, maxSamples) } } as ItemIn;
}

export function fetchProfile(
  points: readonly LngLat[],
  maxSamples: number | null,
  signal?: AbortSignal,
): Promise<ProfileOut> {
  if (points.length < 2) throw new Error("A profile needs at least two points");
  const body: ProfileRequest = {
    line: { type: "LineString", coordinates: points.map(([lng, lat]): [number, number] => [lng, lat]) },
    ...profileSamples(points, maxSamples),
  };
  return apiFetch<ProfileOut>("/terrain/profile", { method: "POST", body, signal });
}

/**
 * The refusals a profile is asked for again after: the server limits how
 * many profiles one person asks for, can't read the elevation just now,
 * gave up waiting for another process adding it (`elevation_busy`), or in
 * development is still adding it (`profileWait`). Which of them it was is
 * said in the words the server sent with it.
 */
const PUT_OFF: ReadonlySet<string> = new Set([
  "rate_limited",
  "elevation_unavailable",
  "elevation_busy",
  "elevation_preparing",
]);

/**
 * Why the server put a profile off, in its words, or null when it gave none
 * (as a server older than its notes gives none), and the wait it named; or
 * null for any other failure.
 */
export function profileRefusal(error: unknown): { words: string | null; wait: number | null } | null {
  if (!(error instanceof ApiError) || !PUT_OFF.has(error.code)) return null;
  return { words: error.note, wait: error.retryAfterMs };
}

/**
 * How long to wait before asking for a refused profile again, or null when
 * it isn't asked for again on its own: asking again won't help, or the
 * server named a wait longer than a terrain tile is waited for in all. The
 * panel then says why at once and offers Try again. While the page is
 * hidden, TanStack Query holds the retry until it is seen again.
 */
export function profileWait(error: unknown): number | null {
  const wait = profileRefusal(error)?.wait ?? null;
  return wait !== null && wait <= MAX_WAIT_MS ? wait : null;
}
