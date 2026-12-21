import type { Page, Route } from "@playwright/test";
import { openMap } from "./support/app.js";
import { expect, test } from "./support/fixtures.js";
import { tilesRoute } from "./support/network.js";
import { colourDistance, decodePng, pixelAt, type Rgb, solidPng } from "./support/png.js";
import { drawCompositeHere, OWN_COMPOSITE_TILES } from "./support/terrain.js";

/**
 * The coarse first look at the terrain (Decision 0063): from the zoom where
 * the one-metre data starts, a terrain view's own zoom-12 tiles are drawn
 * enlarged under it until its sharp tiles arrive over them. Fixture mode,
 * with the composite view's tiles drawn by this site (`drawCompositeHere`).
 */

/** The fixture's `terrain.fine_minzoom` is 13, so the stand-in's tiles are those of zoom 12. */
const COARSE_ZOOM = 12;
const COARSE: Rgb = [200, 120, 40];
const SHARP: Rgb = [40, 120, 200];

/** Avebury on the composite view, with nothing drawn over the terrain. */
function at(zoom: number): string {
  return `/?panel=none#m=${zoom}/51.4286/-1.851/0/0&v=composite&o=osm:80:h,records:100:h,findings:100:h`;
}

/**
 * The map's zoom, and the zoom of the sharp tiles the view asks for there. MapLibre rounds a raster
 * source's zoom, so at 12.7 the view already asks for the slow tiles of zoom 13.
 */
const STARTS = [
  { zoom: 14, sharpZoom: 14 },
  // Here the desktop screen wants more sharp tiles than the sixteen MapLibre asks for at once, and
  // none is answered: the coarse tiles are still asked for, because their source is declared first.
  { zoom: 12.7, sharpZoom: 13 },
];

interface Held {
  /** Every composite tile asked for, by zoom. */
  asked: Map<number, string[]>;
  /** Answer every sharp tile held back so far, and every one asked for after. */
  release: () => Promise<void>;
}

/** Answer the composite view's coarse tiles at once in one colour, and hold its sharp tiles back. */
async function holdSharpTiles(page: Page): Promise<Held> {
  const asked = new Map<number, string[]>();
  const held: Route[] = [];
  let released = false;
  const sharp = (route: Route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: solidPng(512, 512, SHARP) });
  await page.route(tilesRoute("/lidar/composite/"), (route) => {
    const url = route.request().url();
    const zoom = Number(new URL(url).pathname.split("/")[4]);
    asked.set(zoom, [...(asked.get(zoom) ?? []), url]);
    if (zoom <= COARSE_ZOOM) {
      return route.fulfill({ status: 200, contentType: "image/png", body: solidPng(512, 512, COARSE) });
    }
    if (released) return sharp(route);
    held.push(route);
    return undefined;
  });
  return {
    asked,
    release: async () => {
      released = true;
      // A tile the map has stopped waiting for can't be answered, and needn't be.
      await Promise.all(held.splice(0).map((route) => sharp(route).catch(() => undefined)));
    },
  };
}

/** The colour the main map has drawn at its middle. */
async function colourAtCentre(page: Page): Promise<Rgb> {
  const box = await page.locator(".fc-map__pane--main canvas").boundingBox();
  if (!box) throw new Error("The map is not on screen");
  return pixelAt(decodePng(await page.screenshot()), box.x + box.width / 2, box.y + box.height / 2);
}

for (const { zoom, sharpZoom } of STARTS) {
  test(`at zoom ${zoom}, shows the view's own zoom-12 tiles while its sharp tiles are on their way, then the sharp ones over them`, async ({
    page,
  }) => {
    const SHARP_ZOOM = sharpZoom;
    await drawCompositeHere(page);
    const tiles = await holdSharpTiles(page);
    await openMap(page, at(zoom));

    // The stand-in asks for the very addresses the view itself uses at zoom 12, version token and all.
    await expect.poll(() => tiles.asked.get(COARSE_ZOOM)?.length ?? 0).toBeGreaterThan(0);
    await expect.poll(() => tiles.asked.get(SHARP_ZOOM)?.length ?? 0).toBeGreaterThan(0);
    for (const url of tiles.asked.get(COARSE_ZOOM) ?? []) {
      const { pathname, search } = new URL(url);
      const [x, y] = pathname.split("/").slice(5);
      expect(pathname + search).toBe(
        OWN_COMPOSITE_TILES.replace("{z}/{x}/{y}", `${COARSE_ZOOM}/${x}/${y?.replace(".png", "")}`),
      );
    }

    // With the sharp tiles held back, the coarse ones are drawn.
    await expect(async () => {
      expect(colourDistance(await colourAtCentre(page), COARSE), "the coarse tile").toBeLessThanOrEqual(12);
    }).toPass({ timeout: 15_000 });
    await expect(page.locator(".fc-map__pane--main")).toHaveAttribute("data-map-idle", "false");

    // Once they arrive, the sharp tiles are drawn over them.
    await tiles.release();
    await expect(async () => {
      expect(colourDistance(await colourAtCentre(page), SHARP), "the sharp tile").toBeLessThanOrEqual(12);
    }).toPass({ timeout: 15_000 });
    await expect(page.locator(".fc-map__pane--main")).toHaveAttribute("data-map-idle", "true");
    // Nothing was asked for between the two: no zoom-13 tile from either source.
    expect([...tiles.asked.keys()].sort()).toEqual([COARSE_ZOOM, SHARP_ZOOM]);
  });
}
