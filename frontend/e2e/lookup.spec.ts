import type { Locator, Page } from "@playwright/test";
import {
  bannedPersonFixture,
  deletedPersonFixture,
  MEMBER_ACTIONS,
  modPersonFixture,
  OUT_OF_REACH_ACTIONS,
  reportFixture,
  targetFixture,
} from "../src/test/fixtures/people.js";
import { fakeSession, meWith } from "./support/account.js";
import { openMap } from "./support/app.js";
import { expect, test } from "./support/fixtures.js";
import { fakeModeration } from "./support/moderation.js";

/**
 * The members tab's lookup, in fixture mode at desktop and phone width. It
 * asks `GET /mod/users/{handle}` (answered by `support/moderation.ts` in the
 * backend's own shapes), finds banned and deleted accounts, offers exactly
 * what the server allows, says why not the rest, and has a state of its own
 * for each refusal.
 */

const MORAG = meWith({ handle: "ModMorag", display_name: "Morag Kerr", role: "moderator" });
const ADA = meWith({ handle: "AdminAda", display_name: "Ada Admin", role: "admin" });
const MAX = modPersonFixture({ handle: "ModMax", display_name: "Max Moss", role: "moderator" });
const MEMBER = modPersonFixture();
const BANNED = bannedPersonFixture();
const DELETED = deletedPersonFixture();

function lookUp(page: Page): Locator {
  return page.getByRole("complementary", { name: "Moderation" }).getByRole("region", { name: "Find a member" });
}

async function open(page: Page, handle: string): Promise<Locator> {
  await openMap(page, `/mod/members?handle=${encodeURIComponent(handle)}`);
  return lookUp(page);
}

test("a moderator looks up a member, is offered what the server allows, and bans them", async ({ page }) => {
  await fakeSession(page, MORAG);
  const fake = await fakeModeration(page, { persons: { [MEMBER.handle]: MEMBER } });
  await openMap(page, "/mod/members");
  const section = lookUp(page);
  await section.getByLabel("Handle").fill(MEMBER.handle);
  await section.getByRole("button", { name: "Look up" }).click();
  await expect(section.getByRole("link", { name: "Mary Anning" })).toBeVisible();
  await expect(section.getByText(/Member · 12 points · Joined September 2026/)).toBeVisible();
  const refusals = section.getByRole("list", { name: "What you can't do" });
  await expect(refusals).toContainText("Trusted member: A member needs 50 points to be made trusted");
  await expect(refusals).toContainText("Moderator: Only an admin makes or unmakes a moderator.");
  await expect(refusals).toContainText("Admin: Admins are made and unmade outside OpenAntiquity.");

  await section.getByRole("button", { name: "Change role" }).click();
  const roles = page.getByRole("dialog", { name: "Change KeenLynchet7's role" });
  await expect(roles.getByRole("radio")).toHaveText(["Archaeologist"]);
  await page.keyboard.press("Escape");

  await section.getByRole("button", { name: "Ban KeenLynchet7" }).click();
  const dialog = page.getByRole("dialog", { name: "Ban KeenLynchet7?" });
  await dialog.getByLabel("Why").fill("Spam.");
  await dialog.getByRole("button", { name: "Ban them" }).click();
  await expect(section.getByRole("button", { name: "Lift the ban on KeenLynchet7" })).toBeVisible();
  await expect(section.getByText(/Banned since/)).toBeVisible();
  await expect(section.getByRole("button", { name: "Change role" })).toHaveCount(0);
  await expect(section.getByText("This account is banned. Lift the ban first.", { exact: false })).toBeVisible();
  expect(fake.sent["POST /mod/users/KeenLynchet7/ban"]).toEqual([{ reason: "Spam." }]);
});

test("a moderator finds a banned person and lifts the ban, by keyboard", async ({ page }) => {
  await fakeSession(page, MORAG);
  const fake = await fakeModeration(page, { persons: { [BANNED.handle]: BANNED } });
  const section = await open(page, BANNED.handle);
  await expect(section.getByText(/Banned since 12 November 2026/)).toBeVisible();
  // A banned person's page can't be found, so the name isn't a link to it.
  await expect(section.getByRole("link", { name: "Bob Barrow" })).toHaveCount(0);
  const lift = section.getByRole("button", { name: "Lift the ban on BannedBob" });
  await lift.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Lift the ban on BannedBob?" });
  await dialog.getByLabel("Why").fill("Appealed.");
  await dialog.getByRole("button", { name: "Lift the ban" }).click();
  await expect(section.getByRole("button", { name: "Ban BannedBob" })).toBeVisible();
  await expect(section.getByRole("button", { name: "Change role" })).toBeVisible();
  await expect(page.getByText("The ban on BannedBob is lifted.")).toBeVisible();
  expect(fake.sent["POST /mod/users/BannedBob/unban"]).toEqual([{ reason: "Appealed." }]);
});

test("a deleted account is found, and says nothing can be changed", async ({ page }) => {
  await fakeSession(page, MORAG);
  await fakeModeration(page, { persons: { [DELETED.handle]: DELETED } });
  const section = await open(page, DELETED.handle);
  await expect(section.getByText("Former member")).toBeVisible();
  await expect(section.getByText(/Account deleted/)).toBeVisible();
  await expect(section.getByText("Their account is deleted, so nothing can be changed.")).toBeVisible();
  await expect(section.getByRole("button", { name: /Ban|Change role|Lift/ })).toHaveCount(0);
});

test("a moderator is offered nothing on another moderator, and is told why", async ({ page }) => {
  await fakeSession(page, MORAG);
  await fakeModeration(page, { persons: { [MAX.handle]: { ...MAX, actions: OUT_OF_REACH_ACTIONS } } });
  const section = await open(page, MAX.handle);
  await expect(section.getByRole("list", { name: "What you can't do" })).toContainText(
    "Ban: Only an admin can ban or unban a moderator.",
  );
  await expect(section.getByRole("button", { name: /Ban|Change role/ })).toHaveCount(0);
});

test("an admin is offered the roles an admin may give a moderator, and gives one", async ({ page }) => {
  await fakeSession(page, ADA);
  const fake = await fakeModeration(page, {
    persons: {
      [MAX.handle]: {
        ...MAX,
        actions: {
          ...MEMBER_ACTIONS,
          roles: {
            member: { allowed: true, reason: null, message: null },
            trusted: { allowed: true, reason: null, message: null },
            expert: { allowed: true, reason: null, message: null },
            moderator: { allowed: false, reason: "current_role", message: "This is the role they have now." },
            admin: {
              allowed: false,
              reason: "role_change_forbidden",
              message: "Admins are made and unmade outside OpenAntiquity.",
            },
          },
        },
      },
    },
  });
  const section = await open(page, MAX.handle);
  await section.getByRole("button", { name: "Change role" }).click();
  const dialog = page.getByRole("dialog", { name: "Change ModMax's role" });
  await expect(dialog.getByRole("radio")).toHaveText(["Member", "Trusted member", "Archaeologist"]);
  await dialog.getByRole("radio", { name: "Trusted member" }).click();
  await dialog.getByLabel("Why").fill("Stepping back from moderating.");
  await dialog.getByRole("button", { name: "Make them trusted member" }).click();
  await expect(page.getByText("ModMax is now trusted member.")).toBeVisible();
  await expect(section.getByText(/^Trusted member ·/)).toBeVisible();
  expect(fake.sent["PUT /mod/users/ModMax/role"]).toEqual([
    { role: "trusted", reason: "Stepping back from moderating." },
  ]);
});

test.describe("refusals", () => {
  // These answer with errors on purpose, which the browser logs.
  test.use({ pageProblems: "page-errors" });

  const REFUSALS = [
    {
      status: 404,
      code: "user_not_found",
      message: "There's nobody with that handle.",
      says: "Nobody has that handle",
    },
    { status: 403, code: "moderators_only", message: "Only moderators can do that.", says: "This is for moderators" },
    { status: 403, code: "banned", message: "This account has been suspended.", says: "Your account is suspended" },
  ] as const;

  for (const refusal of REFUSALS) {
    test(`the lookup says plainly when it is refused with ${refusal.code}`, async ({ page }) => {
      await fakeSession(page, MORAG);
      await fakeModeration(page, {
        personRefusal: refusal.code === "user_not_found" ? undefined : refusal,
      });
      const section = await open(page, "Nobody");
      await expect(section.getByRole("heading", { name: refusal.says })).toBeVisible();
      await expect(section.getByRole("button", { name: /Ban|Change role/ })).toHaveCount(0);
    });
  }

  test("the lookup asks someone who hasn't finished joining to do that first", async ({ page }) => {
    const session = await fakeSession(page, MORAG);
    await fakeModeration(page, {
      personRefusal: {
        status: 403,
        code: "onboarding_required",
        message: "Choose your age band and accept the contributor terms before you contribute.",
      },
    });
    await page.route(/\/api\/v1\/mod\/users\/Nobody$/, (route) => {
      session.set({ ...MORAG, needs_welcome: true, age_band: null });
      return route.fallback();
    });
    await openMap(page, "/mod/members?handle=Nobody");
    await expect(page.getByRole("dialog", { name: /Welcome|Finish joining|Before you start/ })).toBeVisible();
    await expect(page.getByRole("complementary", { name: "Moderation" })).toContainText("Finish joining first");
  });

  test("the lookup sends someone whose session ended to sign in again", async ({ page }) => {
    const session = await fakeSession(page, MORAG);
    await fakeModeration(page, {
      personRefusal: { status: 401, code: "unauthorised", message: "You need to sign in to do that." },
    });
    await page.route(/\/api\/v1\/mod\/users\/Nobody$/, (route) => {
      session.set(null);
      return route.fallback();
    });
    await openMap(page, "/mod/members?handle=Nobody");
    await expect(page.getByRole("complementary", { name: "Moderation" })).toContainText("Sign in to moderate");
  });
});

test("a reported person is looked up from the report queue", async ({ page }) => {
  await fakeSession(page, MORAG);
  const person = reportFixture({
    id: 3,
    reason: "under_age",
    note: null,
    target: targetFixture({
      kind: "user",
      id: 77,
      ref: MEMBER.handle,
      finding: null,
      title: "Mary Anning",
      body: null,
    }),
  });
  await fakeModeration(page, { reports: [person], persons: { [MEMBER.handle]: MEMBER } });
  await openMap(page, "/mod");
  const panel = page.getByRole("complementary", { name: "Moderation" });
  await panel.getByRole("link", { name: "Look up KeenLynchet7" }).click();
  await expect(page).toHaveURL(/\/mod\/members\?handle=KeenLynchet7/);
  await expect(lookUp(page).getByRole("button", { name: "Ban KeenLynchet7" })).toBeVisible();
  await expect(panel.getByRole("heading", { name: "Find a member" })).toBeFocused();
});
