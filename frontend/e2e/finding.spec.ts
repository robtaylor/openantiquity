import type { Locator, Page } from "@playwright/test";
import type { FindingDetail } from "../src/features/finding/types.js";
import {
  commentFixture,
  EXPERT,
  evidenceFixture,
  FINDER,
  finderView,
  heldFixture,
  ladderStepFixture,
  pageFixture,
  seenFixture,
  squareFixture,
} from "../src/test/fixtures/findingPage.js";
import { metaFixture } from "../src/test/fixtures/meta.js";
import { fakeSession, meWith } from "./support/account.js";
import { openMap, tierBadge } from "./support/app.js";
import { fakeFindingPage } from "./support/findingPage.js";
import { expect, test } from "./support/fixtures.js";
import { apiRoute } from "./support/network.js";
import { solidPng } from "./support/png.js";

/**
 * A finding's page in fixture mode, at desktop and phone width: for each
 * tier and state, as a signed-out visitor, a member, the finder and someone
 * who may only see the square; the second look and its reveal; every
 * evidence form; and optimistic writes that fail and roll back.
 */

const MEMBER = meWith({ handle: "KeenLynchet7", display_name: "Mary Anning" });
const VIEW = "#m=12/51.40/-1.80/0/0&v=composite";

function panelOf(page: Page, finding: FindingDetail): Locator {
  return page.getByRole("complementary", { name: finding.title });
}

async function openFinding(page: Page, finding: FindingDetail): Promise<Locator> {
  await openMap(page, `/f/${finding.public_id}${VIEW}`);
  const panel = panelOf(page, finding);
  await expect(panel).toBeVisible();
  return panel;
}

/** The camera as the address bar records it: zoom, latitude, longitude. */
function camera(page: Page): { zoom: number; lat: number; lon: number } {
  const match = /#m=([\d.]+)\/(-?[\d.]+)\/(-?[\d.]+)/.exec(page.url());
  return { zoom: Number(match?.[1]), lat: Number(match?.[2]), lon: Number(match?.[3]) };
}

test("a member sees the step, what would move it up, and the map goes to the finding", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = seenFixture();
  await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  await expect(tierBadge(panel)).toHaveText("Seen by others");
  await expect(panel.getByRole("meter", { name: "Confidence" })).toHaveAttribute("aria-valuenow", "36");
  await expect(panel.getByText("Found by Ada Lovelace on 1 November 2026")).toBeVisible();
  await expect(
    panel.getByText("It needs two more kinds of evidence, such as an old map or an aerial photo."),
  ).toBeVisible();

  // The map came in close, to the finding.
  await expect.poll(() => camera(page).zoom).toBeGreaterThanOrEqual(16);
  await expect(page.locator(".fc-highlight-ring")).toBeVisible();

  // A step's button opens the form for that kind.
  await panel.getByRole("button", { name: "Add aerial photo" }).click();
  const form = panel.getByRole("form", { name: "Add aerial photo" });
  await expect(form).toBeVisible();
  await expect(form.getByLabel("Source")).toBeVisible();
});

// Each reloads the page once per tier or state, so the tiers and the states are separate tests, each with room
// for a loaded machine.
test("shows each tier with its label and meter", async ({ page }) => {
  test.slow();
  await fakeSession(page, MEMBER);
  const fake = await fakeFindingPage(page, pageFixture());
  await openFinding(page, pageFixture());
  for (const tier of metaFixture.vocab.tiers) {
    const finding = pageFixture({
      assessment: { ...pageFixture().assessment, tier: tier.id as "seen", score: tier.base_score + 2 },
    });
    fake.set(finding);
    await page.reload();
    const panel = panelOf(page, finding);
    await expect(tierBadge(panel)).toHaveText(tier.label);
    await expect(panel.getByRole("meter", { name: "Confidence" })).toHaveAttribute(
      "aria-valuetext",
      new RegExp(`^${tier.label}\\.`),
    );
  }
});

test("shows each state with its label", async ({ page }) => {
  test.slow();
  await fakeSession(page, MEMBER);
  const fake = await fakeFindingPage(page, pageFixture());
  await openFinding(page, pageFixture());
  for (const state of metaFixture.vocab.states.filter((entry) => entry.id !== "open")) {
    const finding = pageFixture({
      assessment: {
        ...pageFixture().assessment,
        state: state.id as "known",
        state_reason: state.id === "ruled_out" ? "not_visible" : null,
      },
    });
    fake.set(finding);
    await page.reload();
    const block = panelOf(page, finding).locator(".fc-finding__state");
    await expect(block.getByText(state.label, { exact: true })).toBeVisible();
  }
});

test("a signed-out visitor sees a protected finding's square, why, and how to see more", async ({ page }) => {
  const finding = squareFixture();
  await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  await expect(panel.getByText("SU 10 69", { exact: true })).toBeVisible();
  await expect(panel.getByText(/not the place itself/)).toContainText("Sign in to see it.");
  await expect(panel.getByRole("group", { name: "Can you see it?" })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "See it as the finder did" })).toHaveCount(0);
  await expect(page.locator(".fc-highlight-square")).toBeVisible();
  await expect.poll(() => camera(page).zoom).toBeCloseTo(13.5, 1);
  await panel.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("dialog", { name: "Sign in" })).toBeVisible();
});

test("the finder gets their own controls and a link to ask others", async ({ page }) => {
  await fakeSession(page, meWith({ handle: FINDER.handle, display_name: FINDER.display_name }));
  const finding = finderView();
  await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  await expect(panel.getByRole("group", { name: "Can you see it?" })).toHaveCount(0);
  await expect(panel.getByRole("button", { name: "Copy a link to ask others" })).toBeVisible();
  await panel.getByRole("button", { name: "Withdraw" }).click();
  const dialog = page.getByRole("dialog", { name: "Withdraw this finding?" });
  await expect(dialog).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(dialog).toBeHidden();
  await panel.getByRole("button", { name: "Protect it" }).click();
  await expect(page.getByRole("dialog", { name: "Protect this finding" })).toContainText(
    "Only people who have signed in see its exact place, and everyone else its one-kilometre square.",
  );
});

test("a second look sends the answer with one press, offers detail after it, and then reveals", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = pageFixture();
  const fake = await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  const look = panel.getByRole("region", { name: "Your second look" });

  // Before answering: no answers, no counts, and none asked for.
  await expect(look.getByText(/counts as soon as you give it/)).toBeVisible();
  await expect(look.getByText("What do you think it is?")).toHaveCount(0);
  await expect(panel.getByRole("heading", { name: "Second looks" })).toHaveCount(0);
  expect(fake.asked).not.toContain("observations");
  const text = await panel.textContent();
  expect(text).not.toMatch(/other people can see it|can't see it\b.*\d/);

  await look.getByRole("button", { name: "I can see it" }).click();
  await expect(look.getByText(/Your answer is in, and it counts\./)).toBeVisible();
  expect(fake.sent["PUT observation"]).toEqual([{ visible: "yes", detail_follows: true }]);
  await expect(look.getByText("What do you think it is?")).toBeVisible();
  await expect(look.getByText(/other people can see it/)).toHaveCount(0);
  // The button that shows the comparison is in sight, however long the detail.
  await expect(look.getByRole("button", { name: "See how it compares" })).toBeInViewport();
  await look.getByRole("radio", { name: "Round barrow or mound" }).click();
  await look.getByRole("button", { name: "Add this and see how it compares" }).click();

  await expect(look.getByText(/2 other people can see it and 1 isn't sure\./)).toBeVisible();
  await expect(look.getByText(/The finder marked it as: Round barrow or mound\. So did you\./)).toBeVisible();
  expect(fake.sent["POST reveal"]).toEqual([{ feature_class: "round_barrow" }]);
  await expect(panel.getByRole("heading", { name: "Second looks" })).toBeVisible();
  await expect(look.getByRole("group", { name: "Can you see it?" })).toHaveCount(0);
  await expect(look.getByLabel("Your note")).toBeVisible();
});

test("an answer left between the steps offers its detail again when the page opens", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = heldFixture("unsure", { answers_visible: false });
  const fake = await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  const look = panel.getByRole("region", { name: "Your second look" });
  await expect(look.getByText(/Your answer is in/)).toContainText("You weren't sure.");
  await expect(look.getByRole("group", { name: "Can you see it?" })).toHaveCount(0);
  await look.getByRole("button", { name: "See how it compares" }).click();
  await expect(look.getByText(/2 other people can see it/)).toBeVisible();
  expect(fake.sent["POST reveal"]).toEqual([{}]);
  expect(fake.sent["PUT observation"]).toBeUndefined();
});

test("giving a second look from what would move it up keeps the finding in sight above the panel", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = pageFixture();
  await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  await panel.getByRole("button", { name: "Give a second look" }).first().click();
  const look = panel.getByRole("region", { name: "Your second look" });
  await expect(look.getByRole("button", { name: "I can see it" })).toBeInViewport();
  await expect(look).toBeFocused();
  const isPhone = (page.viewportSize()?.width ?? 0) < 720;
  if (isPhone) await expect(page.locator(".fc-shell")).toHaveAttribute("data-sheet", "half");
  // The person is asked to look at the map, so the finding stays uncovered, while they answer and after.
  const uncovered = async () => {
    const ring = await page.locator(".fc-highlight-ring").boundingBox();
    const sheet = await panel.boundingBox();
    expect(ring).not.toBeNull();
    expect(sheet).not.toBeNull();
    if (ring && sheet) {
      if (isPhone) expect(ring.y + ring.height).toBeLessThanOrEqual(sheet.y);
      else expect(ring.x + ring.width).toBeLessThanOrEqual(sheet.x);
    }
  };
  await expect(uncovered).toPass();
  await look.getByRole("button", { name: "Not sure" }).click();
  await expect(look.getByText(/Your answer is in/)).toBeVisible();
  await expect(uncovered).toPass();
});

test("on a phone, a sheet pulled up fully comes down to half-way to give a second look", async ({ page }) => {
  test.skip((page.viewportSize()?.width ?? 0) >= 720, "a phone's sheet");
  await fakeSession(page, MEMBER);
  const finding = pageFixture();
  await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  const handle = panel.getByRole("button", { name: /Press to resize/ });
  for (let i = 0; i < 3 && (await page.locator(".fc-shell").getAttribute("data-sheet")) !== "full"; i++) {
    await handle.click();
  }
  await expect(page.locator(".fc-shell")).toHaveAttribute("data-sheet", "full");
  await panel.getByRole("button", { name: "Give a second look" }).first().click();
  await expect(page.locator(".fc-shell")).toHaveAttribute("data-sheet", "half");
  await expect(async () => {
    const ring = await page.locator(".fc-highlight-ring").boundingBox();
    const sheet = await panel.boundingBox();
    expect(ring && sheet && ring.y + ring.height <= sheet.y).toBe(true);
  }).toPass();
});

test("every evidence form fits the screen and asks only for what its kind needs", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = seenFixture();
  await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  const width = page.viewportSize()?.width ?? 0;
  for (const kind of metaFixture.vocab.evidence_kinds) {
    await panel.getByRole("button", { name: "Add evidence" }).click();
    await panel.locator(".fc-kind-list").getByRole("button", { name: kind.label, exact: true }).click();
    const add = panel.locator(".fc-evidence-add");
    await expect(add).toBeVisible();
    const fieldVisit = kind.id === "field_visit" || kind.id === "geophysics" || kind.id === "excavation";
    await expect(add.getByRole("note")).toHaveCount(fieldVisit ? 1 : 0);
    if (fieldVisit) await expect(add.getByLabel("When")).toBeVisible();
    // Nothing in the form runs off the side of the screen.
    const overflow = await add.evaluate((element) =>
      Array.from(element.querySelectorAll<HTMLElement>("*")).some(
        (child) => child.getBoundingClientRect().right > window.innerWidth + 0.5,
      ),
    );
    expect(overflow, `${kind.id} at ${width}px`).toBe(false);
    await add.getByRole("button", { name: "Cancel" }).click();
    await expect(add).toHaveCount(0);
  }
});

test("adds an old map at once and keeps it once the server has it", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = seenFixture();
  const fake = await fakeFindingPage(page, finding);
  const panel = await openFinding(page, finding);
  const release = fake.hold("POST evidence");
  await panel.getByRole("button", { name: "Add old map" }).click();
  await panel.getByLabel("Which map").fill("OS 6-inch, 1888");
  await panel.getByRole("button", { name: "Add it" }).click();
  const item = panel.locator(".fc-evidence").filter({ hasText: "OS 6-inch, 1888" });
  await expect(item).toContainText("Saving…");
  release();
  await expect(item).not.toContainText("Saving…");
  expect(fake.sent["POST evidence"]).toEqual([{ kind: "historic_map", stance: "supports", title: "OS 6-inch, 1888" }]);
});

test("uploads a ground photo, adds it, and shows it", async ({ page }) => {
  await fakeSession(page, MEMBER);
  const finding = seenFixture();
  const fake = await fakeFindingPage(page, finding);
  const uploads: string[] = [];
  await page.route(apiRoute("/media"), (route) => {
    uploads.push(route.request().headers()["content-type"] ?? "");
    return route.fulfill({
      status: 201,
      contentType: "application/json",
      body: JSON.stringify({ id: 77, url: "/api/v1/media/77", approved: false }),
    });
  });
  await page.route(apiRoute("/media/77"), (route) =>
    route.fulfill({ status: 200, contentType: "image/png", body: solidPng(64, 48, [96, 112, 72]) }),
  );
  const panel = await openFinding(page, finding);
  await panel.getByRole("button", { name: "Add evidence" }).click();
  await panel.locator(".fc-kind-list").getByRole("button", { name: "Ground photo", exact: true }).click();
  const form = panel.getByRole("form", { name: "Add ground photo" });
  await form.getByLabel("The photo").setInputFiles({
    name: "barrow.png",
    mimeType: "image/png",
    buffer: solidPng(64, 48, [96, 112, 72]),
  });
  await expect(form.getByText(/barrow\.png is uploaded/)).toBeVisible();
  await expect(form.getByText(/It's waiting for approval/)).toBeVisible();
  await form.getByRole("button", { name: "Add it" }).click();
  const photo = panel.getByRole("img", { name: "Ground photo added by Mary Anning" });
  await expect(photo).toBeVisible();
  // The photo loads lazily, so it is fetched once it is in sight. On a phone the sheet at its half
  // stop can leave the new item below the fold.
  await photo.scrollIntoViewIfNeeded();
  await expect.poll(() => photo.evaluate((image: HTMLImageElement) => image.naturalWidth)).toBe(64);
  expect(uploads).toEqual(["image/png"]);
  expect(fake.sent["POST evidence"]).toEqual([{ kind: "photo", stance: "supports", media_id: 77 }]);
});

// Each of these makes a request fail on purpose, which the browser logs as an error.
test.describe("failures", () => {
  test.use({ pageProblems: "page-errors" });

  test("a comment, a vote and a follow that fail are taken back with a toast", async ({ page }) => {
    await fakeSession(page, MEMBER);
    const finding = seenFixture({ following: false, evidence: [evidenceFixture({ id: 1, contributor: EXPERT })] });
    const fake = await fakeFindingPage(page, finding, { comments: [commentFixture()] });
    const panel = await openFinding(page, finding);
    const toasts = page.locator(".fc-toast");

    // A comment shows at once, then goes, and the text comes back to the box.
    const releaseComment = fake.hold("POST comments");
    fake.failNext("POST comments", 500, "The database isn't answering.");
    await panel.getByLabel("Add a comment").fill("Clear in slope too.");
    await panel.getByRole("button", { name: "Post" }).click();
    await expect(panel.locator(".fc-comment").filter({ hasText: "Clear in slope too." })).toBeVisible();
    releaseComment();
    await expect(toasts.filter({ hasText: "Your comment couldn't be posted." })).toBeVisible();
    await expect(panel.locator(".fc-comment").filter({ hasText: "Clear in slope too." })).toHaveCount(0);
    await expect(panel.getByLabel("Add a comment")).toHaveValue("Clear in slope too.");

    // A vote.
    const releaseVote = fake.hold("PUT vote");
    fake.failNext("PUT vote", 409, "This finding was withdrawn.");
    const endorse = panel.getByRole("button", { name: "Endorse" });
    await endorse.click();
    await expect(endorse).toHaveAttribute("aria-pressed", "true");
    releaseVote();
    await expect(toasts.filter({ hasText: "Your vote couldn't be saved." })).toBeVisible();
    await expect(endorse).toHaveAttribute("aria-pressed", "false");

    // A follow.
    const releaseFollow = fake.hold("PUT follow");
    fake.failNext("PUT follow", 500, "Try later.");
    await panel.getByRole("button", { name: "Follow" }).click();
    await expect(panel.getByRole("button", { name: "Unfollow" })).toBeVisible();
    releaseFollow();
    await expect(toasts.filter({ hasText: "That didn't work." })).toBeVisible();
    await expect(panel.getByRole("button", { name: "Follow" })).toHaveAttribute("aria-pressed", "false");
  });

  test("a finding that isn't there says so and offers Explore", async ({ page }) => {
    await page.route(/\/api\/v1\/findings\/gone(\?|$)/, (route) =>
      route.fulfill({
        status: 404,
        contentType: "application/json",
        body: JSON.stringify({ error: { code: "finding_not_found", message: "No such finding." } }),
      }),
    );
    await openMap(page, `/f/gone${VIEW}`);
    const panel = page.getByRole("complementary", { name: "Finding not found" });
    await expect(panel.getByRole("heading", { name: "There's no finding at this address" })).toBeVisible();
    await panel.getByRole("link", { name: "Back to Explore" }).click();
    await expect(page.getByRole("complementary", { name: "Explore" })).toBeVisible();
  });

  test("a load that fails says so and tries again", async ({ page }) => {
    let fail = true;
    const finding = pageFixture();
    await fakeFindingPage(page, finding);
    await page.route(/\/api\/v1\/findings\/f-ring(\?|$)/, (route) =>
      fail
        ? route.fulfill({
            status: 400,
            contentType: "application/json",
            body: JSON.stringify({ error: { code: "x", message: "Something broke." } }),
          })
        : route.fallback(),
    );
    await openMap(page, `/f/f-ring${VIEW}`);
    const panel = page.getByRole("complementary", { name: "Finding" });
    await expect(panel.getByRole("heading", { name: "This finding couldn't be loaded" })).toBeVisible();
    fail = false;
    await panel.getByRole("button", { name: "Try again" }).click();
    await expect(panelOf(page, finding)).toBeVisible();
  });
});

test.describe("the level, in the server's words", () => {
  const [open, kept] = metaFixture.vocab.sensitivity_levels;
  if (!open || !kept?.square_sentence) throw new Error("the meta fixture has both levels' words");

  test("the finder of an open finding is told who sees it, and the chooser explains protecting it", async ({
    page,
  }) => {
    await fakeSession(page, meWith({ handle: FINDER.handle, display_name: FINDER.display_name }));
    const finding = finderView();
    await fakeFindingPage(page, finding);
    const panel = await openFinding(page, finding);
    await expect(panel.getByRole("region", { name: "Your finding" })).toContainText(`It's open now. ${open.who_sees}`);
    await panel.getByRole("button", { name: "Protect it" }).click();
    const dialog = page.getByRole("dialog", { name: "Protect this finding" });
    await expect(dialog.getByRole("radio", { name: kept.label })).toHaveAttribute("aria-checked", "true");
    await expect(dialog.getByText(kept.who_sees, { exact: true })).toBeVisible();
    await expect(dialog.getByText(kept.downloads ?? "", { exact: true })).toBeVisible();
  });

  test("the finder of a protected finding is told who sees it, and a signed-out visitor why it's a square", async ({
    page,
  }) => {
    const session = await fakeSession(page, meWith({ handle: FINDER.handle, display_name: FINDER.display_name }));
    const finding = finderView({
      sensitivity: "protected",
      actions: { ...finderView().actions, raise_level: { allowed: false, reason: "highest_level" } },
    });
    const fake = await fakeFindingPage(page, finding);
    const panel = await openFinding(page, finding);
    await expect(panel.getByRole("region", { name: "Your finding" })).toContainText(
      `It's protected now. ${kept.who_sees} ${kept.downloads}`,
    );

    session.set(null);
    fake.set(squareFixture());
    await page.reload();
    const square = panelOf(page, squareFixture());
    await expect(square.getByText(/not the place itself/)).toHaveText(
      `You're seeing the one-kilometre square it is in, not the place itself. ${kept.square_sentence}`,
    );
    await expect(square.getByRole("button", { name: "Sign in" })).toBeVisible();
  });
});

test.describe("the timeline's steps", () => {
  test("puts a step on the visit that made it, and lists one with no item and one whose item is gone", async ({
    page,
  }) => {
    await fakeSession(page, MEMBER);
    const finding = seenFixture({
      evidence: [
        evidenceFixture({
          id: 31,
          kind: "field_visit",
          title: "Walked the bank with the farmer",
          occurred_on: "2026-10-02",
          outcome: "supports",
          created_at: "2026-10-03T09:00:00Z",
        }),
      ],
      steps: [
        ladderStepFixture(71, "spotted", "seen", { at: "2026-09-01T10:00:00Z", cause: "second_look" }),
        ladderStepFixture(72, "corroborated", "probable", { at: "2026-09-20T10:00:00Z", evidenceId: 404 }),
        ladderStepFixture(73, "probable", "ground_checked", { at: "2026-10-03T09:00:01Z", evidenceId: 31 }),
      ],
    });
    await fakeFindingPage(page, finding);
    let asked = 0;
    await page.route(apiRoute("/activity"), (route) => {
      asked += 1;
      return route.fulfill({ contentType: "application/json", body: JSON.stringify({ items: [], next_cursor: null }) });
    });
    const panel = await openFinding(page, finding);
    const timeline = panel.getByRole("list", { name: "What happened, oldest first" });
    const entries = timeline.getByRole("listitem");
    await expect(entries).toHaveCount(3);
    await expect(entries.nth(0)).toContainText("1 September 2026");
    await expect(entries.nth(0)).toContainText("It moved up to");
    await expect(entries.nth(0)).toContainText("Seen by others");
    await expect(entries.nth(0)).toContainText("Someone took a second look.");
    // The item that took it up is gone: the step stands alone, and says evidence moved it.
    await expect(entries.nth(1)).toContainText("20 September 2026");
    await expect(entries.nth(1)).toContainText("Probable");
    await expect(entries.nth(1)).toContainText("Evidence was added, removed or verified.");
    await expect(entries.nth(2)).toContainText("Walked the bank with the farmer");
    await expect(entries.nth(2)).toContainText("It moved the finding up to");
    await expect(entries.nth(2)).toContainText("Checked on the ground");
    // The steps come with the finding: the feed isn't asked for them.
    expect(asked).toBe(0);
  });
});
