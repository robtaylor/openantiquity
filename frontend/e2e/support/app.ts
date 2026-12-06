import { expect, type Locator, type Page } from "@playwright/test";

/** The bare map, with no panel open. `/` itself opens the Explore panel. */
export const BARE_MAP = "/?panel=none";

/**
 * How long a map tilted into 3D may take to settle. The test browser draws terrain in software,
 * which takes most of a minute alone and longer while other suites are running. On a slow CI
 * runner one of two panes took 56 seconds, so the limit is twice that.
 */
export const SLOW_MAP = { timeout: 120_000 } as const;

/**
 * Open the app, at the bare map unless told otherwise, and wait for the map to be on screen.
 * Pass `SLOW_MAP` for an address that opens in 3D.
 */
export async function openMap(page: Page, path = BARE_MAP, wait?: { timeout: number }): Promise<void> {
  await page.goto(path);
  await expect(page.locator(".fc-map")).toHaveAttribute("data-ready", "true", wait);
  await expect(page.locator(".fc-map__pane--main canvas")).toBeVisible(wait);
}

/**
 * Avebury on the composite view at zoom 16, with the street map, the
 * records and the findings switched on but hidden, so the terrain shows
 * alone. Add it after a path, such as `/?panel=none${AVEBURY}`.
 */
export const AVEBURY = "#m=16/51.4286/-1.851/0/0&v=composite&o=osm:80:h,records:100:h,findings:100:h";

/** The panel, or on a phone the sheet, whose title is `title`. */
export function panelTitled(page: Page, title: string | RegExp): Locator {
  return page.locator(".fc-panel").filter({ has: page.getByRole("heading", { name: title, level: 2 }) });
}

/**
 * The badge of the step a finding is on, at the head of its page. The class
 * alone won't do: the timeline further down draws a small badge for each
 * step the finding took.
 */
export function tierBadge(panel: Locator): Locator {
  return panel.getByRole("region", { name: "About this finding" }).locator(".fc-tier-badge");
}

/** True at phone width, where the panel is a sheet and the map takes taps. */
export function isPhone(page: Page): boolean {
  return (page.viewportSize()?.width ?? 0) < 720;
}

/** A tap where the project has a finger, a click where it has a mouse, at a point on the page. */
export async function tapMap(page: Page, x: number, y: number): Promise<void> {
  if (isPhone(page)) await page.touchscreen.tap(x, y);
  else await page.mouse.click(x, y);
}

/** The same, at a point on the main map's canvas. */
export async function pressMap(page: Page, position: { x: number; y: number }): Promise<void> {
  const canvas = page.locator(".fc-map__pane--main canvas");
  if (isPhone(page)) await canvas.tap({ position });
  else await canvas.click({ position });
}

/** On a phone, press the sheet's grip until the sheet is at `stop`. Nothing on a desktop. */
export async function sheetTo(page: Page, stop: "peek" | "half" | "full"): Promise<void> {
  if (!isPhone(page)) return;
  const handle = page.getByRole("button", { name: /Press to resize/ });
  for (let i = 0; i < 3; i++) {
    if ((await page.locator(".fc-shell").getAttribute("data-sheet")) === stop) return;
    await handle.click();
  }
}

/**
 * Scroll the panel so `locator` is at its top. A part the page has just
 * opened brings itself into view on the next frame (`useReveal` in
 * `FindingPanel.tsx`), so this waits two frames first, or the page's own
 * scroll could land after this one, and by a little more or less each run.
 */
export async function scrollTo(locator: Locator): Promise<void> {
  await locator.evaluate(
    (element) =>
      new Promise<void>((resolve) => {
        requestAnimationFrame(() =>
          requestAnimationFrame(() => {
            element.scrollIntoView({ block: "start" });
            resolve();
          }),
        );
      }),
  );
}

export interface Box {
  x: number;
  y: number;
  width: number;
  height: number;
}

export async function boxOf(locator: Locator): Promise<Box> {
  const box = await locator.boundingBox();
  if (!box) throw new Error(`Nothing on screen for ${locator}`);
  return box;
}

export function overlaps(a: Box, b: Box): boolean {
  return a.x < b.x + b.width && b.x < a.x + a.width && a.y < b.y + b.height && b.y < a.y + a.height;
}

/** What the focused element is, in words, for failure messages. */
export function describeFocus(page: Page): Promise<string> {
  return page.evaluate(() => {
    const element = document.activeElement;
    if (!element || element === document.body) return "nothing";
    const name = element.getAttribute("aria-label") ?? element.textContent?.trim().slice(0, 40) ?? "";
    return `${element.tagName.toLowerCase()}.${element.className} "${name}"`;
  });
}

/** Press Tab until `target` has focus. Fails if it never arrives. */
export async function tabTo(page: Page, target: Locator, limit = 60): Promise<number> {
  for (let presses = 1; presses <= limit; presses++) {
    await page.keyboard.press("Tab");
    if (await target.evaluate((element) => element === document.activeElement)) return presses;
  }
  throw new Error(`Tab never reached ${target}. Focus ended on ${await describeFocus(page)}.`);
}

/**
 * After a sign-in from this tab, the drafts made before it wait to be sent (Decision 0024): open the
 * drafts bar and send them, as the person would. `count` is how many are waiting.
 */
export async function sendDraftsFromBeforeSignIn(page: Page, count = 1): Promise<void> {
  const bar = page.getByRole("region", { name: "Drafts" });
  const noun = count === 1 ? "draft" : "drafts";
  await expect(bar.getByRole("status")).toHaveText(`${count} ${noun} to send`);
  await bar.getByRole("button", { name: "Check" }).click();
  await bar.getByRole("button", { name: count === 1 ? "Send it" : "Send all", exact: true }).click();
}

/** Drag with a finger on a phone and the mouse on a desktop, in small steps as a hand would. */
export async function drag(page: Page, from: { x: number; y: number }, to: { x: number; y: number }): Promise<void> {
  const steps = 8;
  if ((page.viewportSize()?.width ?? 0) >= 720) {
    await page.mouse.move(from.x, from.y);
    await page.mouse.down();
    await page.mouse.move(to.x, to.y, { steps });
    await page.mouse.up();
    return;
  }
  const cdp = await page.context().newCDPSession(page);
  await cdp.send("Input.dispatchTouchEvent", { type: "touchStart", touchPoints: [from] });
  for (let i = 1; i <= steps; i++) {
    const point = { x: from.x + ((to.x - from.x) * i) / steps, y: from.y + ((to.y - from.y) * i) / steps };
    await cdp.send("Input.dispatchTouchEvent", { type: "touchMove", touchPoints: [point] });
  }
  await cdp.send("Input.dispatchTouchEvent", { type: "touchEnd", touchPoints: [] });
  await cdp.detach();
}
