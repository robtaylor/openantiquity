import { ISSUES_URL } from "../src/features/problem/repository.js";
import { metaFixture } from "../src/test/fixtures/meta.js";
import { AVEBURY, openMap, panelTitled } from "./support/app.js";
import { expect, test } from "./support/fixtures.js";
import { withMetaApp } from "./support/meta.js";
import { drawCompositeHere } from "./support/terrain.js";

/**
 * The about page, the notices and the guide's ladder, in fixture mode at
 * desktop and phone width: how to reach the project with a contact address
 * in `/meta` and without one, the contribution licence linked through
 * `/meta`'s address, and the ladder's weights and thresholds from `/meta`.
 */

test("with no contact address, the about page says how to reach the project today", async ({ page }) => {
  await openMap(page, "/about");
  const who = panelTitled(page, "About OpenAntiquity").getByRole("region", { name: "Who runs it" });
  await expect(who).toContainText("To get in touch, use “Report a problem” below, or open an issue on GitHub.");
  await expect(who).toContainText("An issue on GitHub is public, so put nothing private in one.");
  await expect(who.getByRole("link", { name: "open an issue on GitHub" })).toHaveAttribute("href", ISSUES_URL);
  await expect(who).not.toContainText("will be given");
  // The report form it points to is on the same page.
  await expect(
    panelTitled(page, "About OpenAntiquity").getByRole("button", { name: "Report a problem" }),
  ).toBeVisible();
});

test("with a contact address, the about page and the notices give it", async ({ page }) => {
  await withMetaApp(page, { contact: "hello@openantiquity.example" });
  await openMap(page, "/about");
  const about = panelTitled(page, "About OpenAntiquity");
  await expect(about.getByRole("link", { name: "hello@openantiquity.example" })).toHaveAttribute(
    "href",
    "mailto:hello@openantiquity.example",
  );
  await expect(about.getByText("open an issue on GitHub")).toHaveCount(0);
  await about.getByRole("link", { name: /Taking something down/ }).click();
  const notice = panelTitled(page, "Taking something down");
  await expect(notice).toContainText("shouldn't be public, write to hello@openantiquity.example, whether or not");
  await expect(notice.getByText("An issue on GitHub is public")).toHaveCount(0);
});

test("keeps every change a test makes to /meta, whichever helper made it", async ({ page }) => {
  await drawCompositeHere(page);
  await withMetaApp(page, { contact: "hello@openantiquity.example" });
  const asked = page.waitForRequest((request) => new URL(request.url()).pathname.startsWith("/tiles/lidar/composite/"));
  await openMap(page, `/about${AVEBURY}`);
  const about = panelTitled(page, "About OpenAntiquity");
  await expect(about.getByRole("link", { name: "hello@openantiquity.example" })).toBeVisible();
  await asked;
});

test("with no contact address, a notice points to the report form and GitHub, and promises nothing", async ({
  page,
}) => {
  await openMap(page, "/about/takedown");
  const notice = panelTitled(page, "Taking something down");
  await expect(notice).toContainText("shouldn't be public, use “Report a problem” on the about page, or open an issue");
  await expect(notice.getByRole("link", { name: "about page" }).first()).toHaveAttribute("href", "/about");
  await expect(notice.getByRole("link", { name: "open an issue on GitHub" }).first()).toHaveAttribute(
    "href",
    ISSUES_URL,
  );
  await expect(notice).not.toContainText("will be given");
  await notice.getByRole("link", { name: "about page" }).first().click();
  await expect(panelTitled(page, "About OpenAntiquity")).toBeVisible();
});

test("the contribution licence is linked through the address /meta gives", async ({ page }) => {
  await withMetaApp(page, {
    contribution_licence: "CC BY-SA 4.0",
    contribution_licence_url: "https://creativecommons.org/licenses/by-sa/4.0/",
  });
  await openMap(page, "/about/terms");
  const link = panelTitled(page, "Contributor terms").getByRole("link", { name: "CC BY-SA 4.0 licence" });
  await expect(link).toHaveAttribute("href", "https://creativecommons.org/licenses/by-sa/4.0/");
  await expect(link).toHaveAttribute("target", "_blank");
  await openMap(page, "/about");
  await expect(panelTitled(page, "About OpenAntiquity").getByRole("link", { name: "CC BY-SA 4.0" })).toHaveAttribute(
    "href",
    "https://creativecommons.org/licenses/by-sa/4.0/",
  );
});

test("the guide states the ladder's weights and thresholds from /meta", async ({ page }) => {
  await openMap(page, "/guide");
  const guide = panelTitled(page, "Guide");
  await guide.getByRole("button", { name: "How a finding climbs" }).click();
  const ladder = guide.getByRole("region", { name: "How a finding climbs" });
  await expect(ladder.getByRole("heading", { name: "How a finding climbs" })).toBeFocused();
  await expect(ladder).toContainText(
    "A member's answer counts for 1, a trusted member's, a moderator's or an admin's for 1.5 and an archaeologist's for 3.",
  );
  const steps = ladder.getByRole("list", { name: "The steps" }).getByRole("listitem");
  await expect(steps).toHaveCount(metaFixture.vocab.tiers.length);
  await expect(steps.nth(1)).toContainText("add up to 2 or more, from at least two people, and are at least 2 in 3");
  await expect(ladder.getByRole("list", { name: "Off the ladder" })).toContainText(
    "No answers add up to 3 or more and yes is at most 33% of the weight",
  );
});
