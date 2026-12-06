import type { Page } from "@playwright/test";
import { BARE_MAP, openMap } from "./support/app.js";
import { expect, test } from "./support/fixtures.js";
import { apiRoute, STUB_GRID_REF } from "./support/network.js";

/**
 * The ground height in the status bar, and where it came from. Only a height
 * from the one-metre LIDAR (`elevation_status: ready`) is shown as measured;
 * any other is the coarser national overview's, shown as approximate, or
 * none, and the title says why. Fixture mode, with `/geo/point` answered here.
 */

const AVEBURY = "#m=16/51.4286/-1.851/0/0&v=composite";

/** Answer every `/geo/point` with this height and status, and count the asks. */
async function answerPoint(
  page: Page,
  elevation: number | null,
  status: string,
  note: string | null = null,
): Promise<{ asked: number }> {
  const log = { asked: 0 };
  await page.route(apiRoute("/geo/point"), (route) => {
    log.asked += 1;
    return route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        grid_ref: STUB_GRID_REF,
        nation: "england",
        elevation,
        elevation_status: status,
        elevation_note: note,
      }),
    });
  });
  return log;
}

/** Rest the pointer on the map, clear of the panel, long enough for the server to be asked. */
async function restPointer(page: Page): Promise<void> {
  const box = await page.locator(".fc-map__pane--main canvas").boundingBox();
  if (!box) throw new Error("No map canvas");
  await page.mouse.move(box.x + box.width / 3, box.y + box.height / 2);
  await page.mouse.move(box.x + box.width / 3 + 4, box.y + box.height / 2 + 2);
}

test.describe("on a computer", () => {
  test.skip(({ viewport }) => (viewport?.width ?? 0) < 720, "the phone's status bar has no height");

  test("shows a height from the one-metre LIDAR as measured", async ({ page }) => {
    await answerPoint(page, 162.4, "ready");
    await openMap(page, `${BARE_MAP}${AVEBURY}`);
    await restPointer(page);
    const height = page.getByTestId("status-height");
    await expect(height).toHaveText("162.4 m");
    await expect(height).toHaveAttribute(
      "title",
      "Ground height under the pointer, in metres above sea level, from the one-metre LIDAR",
    );
  });

  for (const [status, why] of [
    ["not_mirrored", "The one-metre LIDAR here exists, but this site hasn't fetched it yet."],
    ["preparing", "The one-metre LIDAR here is being fetched now."],
    ["failed", "The one-metre LIDAR here couldn't be read the last time it was tried."],
    ["not_fetched", "The one-metre LIDAR here exists, but this copy of the site doesn't fetch it."],
    ["none", "There is no one-metre LIDAR here at all."],
  ] as const) {
    test(`shows a height that isn't from the one-metre LIDAR as approximate, and why, when it is ${status}`, async ({
      page,
    }) => {
      await answerPoint(page, 160.6, status, why);
      await openMap(page, `${BARE_MAP}${AVEBURY}`);
      await restPointer(page);
      const height = page.getByTestId("status-height");
      await expect(height).toHaveText("≈161 m");
      await expect(height).toHaveAttribute(
        "title",
        `Approximate ground height under the pointer, from the coarser national overview. ${why}`,
      );
    });
  }

  test("says why a height is approximate to someone who presses it with the keyboard, above the bar", async ({
    page,
  }) => {
    await answerPoint(
      page,
      160.6,
      "not_mirrored",
      "The one-metre LIDAR here exists, but this site hasn't fetched it yet.",
    );
    await openMap(page, `${BARE_MAP}${AVEBURY}`);
    const height = page.getByRole("button", { name: "≈161 m" });
    await expect(height).toBeVisible();
    await height.focus();
    await page.keyboard.press("Enter");
    const reason = page.getByText(
      "Approximate ground height at the centre of the map, from the coarser national overview. The one-metre LIDAR here exists, but this site hasn't fetched it yet.",
    );
    await expect(reason).not.toHaveClass(/fc-visually-hidden/);
    await expect(reason).toBeVisible();
    // Whole, and above the status bar, where the map would be.
    const box = await reason.boundingBox();
    const bar = await page.locator(".fc-status").boundingBox();
    const viewport = page.viewportSize();
    if (!box || !bar || !viewport) throw new Error("Nothing to measure");
    expect(box.y + box.height).toBeLessThanOrEqual(bar.y);
    expect(box.x).toBeGreaterThanOrEqual(0);
    expect(box.x + box.width).toBeLessThanOrEqual(viewport.width);
    await page.keyboard.press("Escape");
    await expect(height).toHaveAttribute("aria-expanded", "false");
    await expect(reason).toHaveClass(/fc-visually-hidden/);
  });

  test("shows a dash, and why, where nothing has a height", async ({ page }) => {
    await answerPoint(page, null, "none", "There is no one-metre LIDAR here at all.");
    await openMap(page, `${BARE_MAP}${AVEBURY}`);
    await restPointer(page);
    const height = page.getByTestId("status-height");
    await expect(height).toHaveAttribute(
      "title",
      "No height under the pointer. There is no one-metre LIDAR here at all.",
    );
    await expect(height).toHaveText("– m");
  });
});

test.describe("on a phone", () => {
  test.skip(({ viewport }) => (viewport?.width ?? 0) >= 720, "phone layout only");

  test("leaves the height out of the status bar, which keeps to the grid reference and credits, and asks for none", async ({
    page,
  }) => {
    const log = await answerPoint(page, 160.6, "not_mirrored");
    await openMap(page, `${BARE_MAP}${AVEBURY}`);
    await page.waitForTimeout(800);
    await expect(page.getByTestId("status-gridref")).toBeVisible();
    await expect(page.getByTestId("status-height")).toHaveCount(0);
    expect(log.asked).toBe(0);
  });
});
