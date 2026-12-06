import type { Page } from "@playwright/test";
import { BORDER_COVERAGE } from "../../src/test/fixtures/coverage.js";
import { patchMetaFixture } from "./meta.js";
import { apiRoute, tilesRoute } from "./network.js";
import { solidPng } from "./png.js";

/**
 * Stand-in answers for the terrain tools: a height profile shaped like a
 * henge's ditch and bank, and coverage recorded at the Welsh border.
 */

export interface ProfileLog {
  /** The bodies of every `POST /terrain/profile`. */
  requests: Array<{ line: { coordinates: Array<[number, number]> }; samples: number }>;
}

/** Ground along a line: level, down into a ditch two-fifths of the way, up over a bank, then level. */
export function sectionHeight(fraction: number): number {
  const ditch = -6 * Math.exp(-(((fraction - 0.4) / 0.05) ** 2));
  const bank = 6 * Math.exp(-(((fraction - 0.55) / 0.06) ** 2));
  return Math.round((160 + ditch + bank + fraction * 3) * 100) / 100;
}

/** Answer `POST /terrain/profile` with `sectionHeight` along the straight line from the first point to the last. */
export async function serveProfile(page: Page, lengthM = 280): Promise<ProfileLog> {
  const log: ProfileLog = { requests: [] };
  await page.route(apiRoute("/terrain/profile"), (route) => {
    const body = route.request().postDataJSON() as ProfileLog["requests"][number];
    log.requests.push(body);
    const points = body.line.coordinates;
    const [first, last] = [points[0], points.at(-1)] as [[number, number], [number, number]];
    const count = Math.min(body.samples, 200);
    const samples = Array.from({ length: count }, (_, i) => {
      const t = i / (count - 1);
      return {
        distance_m: Math.round(t * lengthM * 100) / 100,
        elevation: sectionHeight(t),
        lon: first[0] + (last[0] - first[0]) * t,
        lat: first[1] + (last[1] - first[1]) * t,
      };
    });
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ length_m: lengthM, resolution_m: 1, samples }),
    });
  });
  return log;
}

/** Answer `GET /terrain/coverage` with the recording from the Welsh border, whatever box is asked about. */
export async function serveBorderCoverage(page: Page): Promise<void> {
  await page.route(apiRoute("/terrain/coverage"), (route) =>
    route.fulfill({ status: 200, contentType: "application/json", body: JSON.stringify(BORDER_COVERAGE) }),
  );
}

/** The address the composite view's tiles have once `drawCompositeHere` has run: this site's own, as the backend's are. */
export const OWN_COMPOSITE_TILES = "/tiles/lidar/composite/{z}/{x}/{y}.png?v=e2e";

/**
 * Give the fixture's composite view this site's own tile address, as the
 * backend's catalogue does, in place of the outside hillshade fixture mode
 * draws it from. Its tiles are then fetched through the patient protocol
 * (`map/patientTiles.ts`), which a test can answer with refusals.
 */
export async function drawCompositeHere(page: Page): Promise<void> {
  const patch = `\n;metaFixture.layers.views.find((view) => view.id === "composite").tiles = [${JSON.stringify(OWN_COMPOSITE_TILES)}];\n`;
  await patchMetaFixture(page, (body) => `${body}${patch}`);
}

/** How the server answers one composite tile: drawn, or refused with a status, a code and perhaps a wait. */
export type TileAnswer = "drawn" | { status: number; code: string; retryAfter?: number };

/** What the server's tile route says with each refusal (`terrain/refusals.py`). */
export const TILE_NOTES: Readonly<Record<string, string>> = {
  tiles_busy: "The terrain server is busy.",
  rate_limited: "The map has asked for a lot of terrain at once.",
  elevation_unavailable: "Some of the terrain here can't be read just now.",
  elevation_preparing: "Preparing the terrain here…",
  elevation_fetch_failed: "Some of the terrain here couldn't be fetched.",
  elevation_credentials_missing:
    "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank.",
  elevation_supply_refused: "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank.",
};

/** What the server's profile route says with each refusal it asks to be asked again after. */
export const PROFILE_NOTES: Readonly<Record<string, string>> = {
  rate_limited: "Too many height profiles have been asked for just now.",
  elevation_unavailable: "The heights along this line can't be read just now.",
  elevation_preparing: "The heights along this line are being added now.",
};

export interface TerrainTileLog {
  /** The address of every composite tile asked for, once per ask, including asks the map cancelled. */
  asked: string[];
  /**
   * The address of every composite tile whose ask was answered and reached
   * the page. An ask the map cancelled and made again is counted once, so
   * this is what to count when asking how often a tile was asked for.
   */
  finished: string[];
}

/** The addresses in `urls` that appear more than once, with how often. */
export function repeated(urls: readonly string[]): Array<[string, number]> {
  const counts = new Map<string, number>();
  for (const url of urls) counts.set(url, (counts.get(url) ?? 0) + 1);
  return [...counts.entries()].filter(([, count]) => count > 1);
}

const TERRAIN_TILE = solidPng(512, 512, [110, 110, 110]);

/**
 * Answer the composite view's own tiles (see `drawCompositeHere`) with
 * `answer`, which is told how often that tile has been asked for, counting
 * this ask, so a test can refuse a first ask and draw the next.
 */
export async function answerCompositeTiles(page: Page, answer: (asks: number) => TileAnswer): Promise<TerrainTileLog> {
  const log: TerrainTileLog = { asked: [], finished: [] };
  page.on("requestfinished", (request) => {
    if (new URL(request.url()).pathname.startsWith("/tiles/lidar/composite/")) log.finished.push(request.url());
  });
  await page.route(tilesRoute("/lidar/composite/"), (route) => {
    const url = route.request().url();
    log.asked.push(url);
    const outcome = answer(log.asked.filter((asked) => asked === url).length);
    if (outcome === "drawn") return route.fulfill({ status: 200, contentType: "image/png", body: TERRAIN_TILE });
    const headers: Record<string, string> =
      outcome.retryAfter === undefined ? {} : { "Retry-After": String(outcome.retryAfter) };
    return route.fulfill({
      status: outcome.status,
      contentType: "application/json",
      headers,
      body: JSON.stringify({ error: { code: outcome.code, message: "Not now.", note: TILE_NOTES[outcome.code] } }),
    });
  });
  return log;
}
