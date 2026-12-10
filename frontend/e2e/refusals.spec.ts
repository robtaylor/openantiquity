import type { Locator, Page } from "@playwright/test";
import { AVEBURY, drag, openMap, panelTitled } from "./support/app.js";
import { expect, test } from "./support/fixtures.js";
import { apiRoute } from "./support/network.js";
import { answerCompositeTiles, drawCompositeHere, PROFILE_NOTES, repeated, serveProfile } from "./support/terrain.js";

/**
 * What the map and the height profile say when the server refuses terrain:
 * a tile refused as the live site refuses one (too busy, over the rate
 * limit, or elevation it can't read just now), and a profile put off with a
 * wait. Fixture mode, with the composite view's tiles drawn by this site as
 * the backend's are (`drawCompositeHere`). Every refusal shows in the
 * console as a failed load, so only uncaught errors count against a test.
 */

test.use({ pageProblems: "page-errors" });

function notice(page: Page): Locator {
  return page.getByTestId("coverage-notice");
}

test.describe("a refused terrain tile", () => {
  test("says the server is busy while a tile it put off is asked for again, then draws it", async ({ page }) => {
    await drawCompositeHere(page);
    const log = await answerCompositeTiles(page, (asks) =>
      asks === 1 ? { status: 503, code: "tiles_busy", retryAfter: 1 } : "drawn",
    );
    await openMap(page, `/?panel=none${AVEBURY}`);
    await expect(notice(page)).toHaveText("The terrain server is busy. Asking again in a moment.");
    // Each tile is asked for twice, once refused and once drawn, and then there is nothing to say.
    await expect(page.locator(".fc-map__pane--main")).toHaveAttribute("data-map-idle", "true", { timeout: 20_000 });
    await expect(notice(page)).toHaveCount(0);
    expect(log.finished.length).toBe(new Set(log.finished).size * 2);
  });

  test("says so when the map has asked for terrain too quickly, and waits as it was told", async ({ page }) => {
    await drawCompositeHere(page);
    const log = await answerCompositeTiles(page, (asks) =>
      asks === 1 ? { status: 429, code: "rate_limited", retryAfter: 2 } : "drawn",
    );
    const started = Date.now();
    await openMap(page, `/?panel=none${AVEBURY}`);
    await expect(notice(page)).toHaveText("The map has asked for a lot of terrain at once. Asking again in a moment.");
    await expect(notice(page)).toHaveCount(0, { timeout: 20_000 });
    expect(Date.now() - started).toBeGreaterThan(2000);
    expect(log.finished.length).toBe(new Set(log.finished).size * 2);
  });

  test("says which parts are blank when the elevation can't be read, asks for none of them again itself, and offers Try again once the layer goes on failing", async ({
    page,
  }) => {
    await drawCompositeHere(page);
    const log = await answerCompositeTiles(page, () => ({
      status: 503,
      code: "elevation_unavailable",
      retryAfter: 60,
    }));
    await openMap(page, `/?panel=none${AVEBURY}`);
    await expect(notice(page)).toHaveText(
      "Some of the terrain here can't be read just now. Those parts are blank for now. Show the streets",
    );
    // The server said a minute, which is past what a tile waits, so the loader gives each tile up at its first
    // answer and asks for none again. Only the map's tile tracker does, once, a few seconds after the failures.
    await expect(page.locator(".fc-map__pane--main")).toHaveAttribute("data-map-idle", "true", { timeout: 20_000 });
    const firstLook = log.finished.length;
    expect(firstLook).toBeGreaterThan(0);
    expect(repeated(log.finished)).toEqual([]);
    // The tracker's one attempt is refused as well, so it says the layer isn't loading and offers Try again.
    const toast = page.getByRole("alert").filter({ hasText: "layer isn't loading" });
    await expect(toast).toBeVisible({ timeout: 20_000 });
    await expect(toast.getByRole("button", { name: "Try again" })).toBeVisible();
    expect(log.finished.length).toBeGreaterThan(firstLook);
    expect(repeated(log.finished).filter(([, count]) => count > 2)).toEqual([]);
    await expect(notice(page)).toHaveText(/Those parts are blank for now\. Show the streets$/);
  });

  test("puts the streets back in one press where blank terrain has left the map empty", async ({ page }) => {
    await drawCompositeHere(page);
    await answerCompositeTiles(page, () => ({ status: 503, code: "elevation_unavailable", retryAfter: 60 }));
    // This address has the streets, the records and the findings off, so nothing is drawn but the terrain.
    await openMap(page, `/?panel=none${AVEBURY}`);
    const streets = notice(page).getByRole("button", { name: "Show the streets" });
    // Pressed with the pointer: the notice lets drags through to the map, and the button takes the pointer itself.
    await streets.click();
    await expect(streets).toHaveCount(0);
    await expect(page).toHaveURL(/o=osm:80,/);
    // The terrain is as blank as it was, and focus went to the map and wasn't lost with the button.
    await expect(notice(page)).toHaveText(
      "Some of the terrain here can't be read just now. Those parts are blank for now.",
    );
    await expect(page.locator(".fc-map__pane--main canvas")).toBeFocused();
  });

  test("lets a drag that starts on the notice move the map under it", async ({ page }) => {
    await drawCompositeHere(page);
    await answerCompositeTiles(page, () => ({ status: 503, code: "elevation_unavailable", retryAfter: 60 }));
    await openMap(page, `/?panel=none${AVEBURY}`);
    await expect(notice(page)).toBeVisible();
    const place = () => /m=([^&]*)/.exec(page.url())?.[1];
    const before = place();
    expect(before).toBeDefined();
    const box = await notice(page).boundingBox();
    if (box === null) throw new Error("The notice has no box.");
    // On the words, clear of the button under them. A finger on the phone, the mouse on the desktop.
    const start = { x: box.x + box.width / 2, y: box.y + 14 };
    await drag(page, start, { x: start.x, y: start.y + 120 });
    await expect.poll(place).not.toBe(before);
  });
});

test.describe("terrain the server can't fetch", () => {
  test("asks for each tile once, says why those parts stay blank, and offers no Try again", async ({ page }) => {
    test.slow();
    await drawCompositeHere(page);
    const log = await answerCompositeTiles(page, () => ({
      status: 503,
      code: "elevation_credentials_missing",
      retryAfter: 20,
    }));
    await openMap(page, `/?panel=none${AVEBURY}`);
    await expect(notice(page)).toHaveText(
      "No terrain here yet. This copy of the site can't fetch more, so these parts stay blank. Show the streets",
    );
    // Long past the map's own second attempt at a failing layer, with the map left where it is.
    await page.waitForTimeout(15_000);
    expect(log.finished.length).toBeGreaterThan(0);
    expect(repeated(log.finished)).toEqual([]);
    await expect(page.getByText(/isn't loading/)).toHaveCount(0);
    await expect(notice(page)).toHaveText(/No terrain here yet\./);
  });
});

test.describe("a refused height profile", () => {
  const LINE = "/profile?line=-1.8535,51.4286,-1.8495,51.4286";

  /**
   * How many profile requests reached the page with an answer. React's
   * development checks mount the panel twice, and the first request is
   * cancelled, so only those that finished are counted.
   */
  function answered(page: Page): { count: number } {
    const tally = { count: 0 };
    page.on("requestfinished", (request) => {
      if (new URL(request.url()).pathname === "/api/v1/terrain/profile") tally.count += 1;
    });
    return tally;
  }

  test("says why it waits when the server limits it, asks again once after the wait, and draws it", async ({
    page,
  }) => {
    const asked = answered(page);
    await serveProfile(page);
    await page.route(apiRoute("/terrain/profile"), (route) => {
      if (asked.count > 0) return route.fallback();
      return route.fulfill({
        status: 429,
        contentType: "application/json",
        headers: { "Retry-After": "2" },
        body: JSON.stringify({
          error: { code: "rate_limited", message: "Too many requests.", note: PROFILE_NOTES.rate_limited },
        }),
      });
    });
    await openMap(page, `${LINE}${AVEBURY}`);
    const profile = panelTitled(page, "Height profile");
    await expect(
      profile.getByText("Too many height profiles have been asked for just now. Asking again in 2 seconds."),
    ).toBeVisible();
    await expect(profile.getByRole("slider", { name: "Height along the line" })).toBeVisible();
    expect(asked.count).toBe(2);
  });

  test("offers Try again when the elevation still can't be read after the one wait", async ({ page }) => {
    let readable = false;
    const asked = answered(page);
    await serveProfile(page);
    await page.route(apiRoute("/terrain/profile"), (route) => {
      if (readable) return route.fallback();
      return route.fulfill({
        status: 503,
        contentType: "application/json",
        headers: { "Retry-After": "1" },
        body: JSON.stringify({
          error: {
            code: "elevation_unavailable",
            message: "Elevation isn't available.",
            note: PROFILE_NOTES.elevation_unavailable,
          },
        }),
      });
    });
    await openMap(page, `${LINE}${AVEBURY}`);
    const profile = panelTitled(page, "Height profile");
    await expect(profile.getByRole("heading", { name: "The heights couldn't be loaded" })).toBeVisible();
    await expect(
      profile.getByText("The heights along this line can't be read just now. Try again in a moment."),
    ).toBeVisible();
    expect(asked.count).toBe(2);
    // Nothing more is asked on its own.
    await page.waitForTimeout(1500);
    expect(asked.count).toBe(2);

    readable = true;
    await profile.getByRole("button", { name: "Try again" }).click();
    await expect(profile.getByRole("slider", { name: "Height along the line" })).toBeVisible();
  });
});
