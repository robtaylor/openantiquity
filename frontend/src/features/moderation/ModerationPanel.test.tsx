import { act, screen, waitFor, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { type ApiRoutes, apiError, routeApi } from "../../test/apiRoutes.js";
import { useFakeEventSource } from "../../test/fakeEventSource.js";
import { meFixture } from "../../test/fixtures/me.js";
import { metaFixture } from "../../test/fixtures/meta.js";
import {
  actionFixture,
  BANNED_ACTIONS,
  bannedPersonFixture,
  deletedPersonFixture,
  eligibleFixture,
  MEMBER_ACTIONS,
  modPersonFixture,
  OUT_OF_REACH_ACTIONS,
  queuedPhotoFixture,
  reportFixture,
  targetFixture,
} from "../../test/fixtures/people.js";
import { json, mapReady, renderShell, setUpShellTests } from "../../test/shellHarness.js";
import { useToastStore } from "../../ui/toastStore.js";
import type { Me } from "../account/api.js";
import { useAccountUi } from "../account/requireAccount.js";
import type { Report } from "./api.js";

vi.mock("maplibre-gl", async () => {
  const fake = await import("../../test/fakeMapLibre.js");
  return { Map: fake.FakeMap };
});

const harness = setUpShellTests();

beforeEach(() => {
  useFakeEventSource();
  useAccountUi.setState({ sheet: null, waiting: [] });
});

const MODERATOR = meFixture({ handle: "ModMorag", display_name: "Morag Kerr", role: "moderator" });
const TRUSTED = meFixture({ handle: "TrustyTess", display_name: "Tess Ford", role: "trusted" });

const PRIVACY = reportFixture();
const URGENT = reportFixture({
  id: 2,
  reason: "defamation",
  created_at: "2026-11-11T08:00:00Z",
  due_at: "2026-11-13T08:00:00Z",
  note: null,
  target: targetFixture({ id: 502, ref: "502", body: "He made that barrow up to sell books." }),
});
const PERSON = reportFixture({
  id: 3,
  reason: "under_age",
  note: null,
  target: targetFixture({
    kind: "user",
    id: 77,
    ref: "KeenLynchet7",
    finding: null,
    title: "Mary Anning",
    body: null,
  }),
});

function serve(me: Me | null, reports: Report[] = [PRIVACY, URGENT, PERSON]): ApiRoutes {
  return routeApi(harness.fetchMock(), {
    "GET /auth/me": () => (me ? json(me) : apiError(401, "unauthorised")),
    "GET /mod/reports": (call) => {
      const reason = call.url.searchParams.get("reason");
      return json({
        items: reports.filter((report) => reason === null || report.reason === reason),
        next_cursor: null,
      });
    },
    "GET /mod/media": () => json({ items: [queuedPhotoFixture()], next_cursor: null }),
    "GET /mod/users/eligible": () => json({ items: [eligibleFixture()], next_cursor: null }),
    "GET /mod/actions": () => json({ items: [actionFixture()], next_cursor: null }),
  });
}

async function openMod(path = "/mod", title = "Moderation") {
  renderShell(path);
  await mapReady();
  return within(await screen.findByRole("complementary", { name: title }));
}

/** The "Find a member" section of the members tab. */
function lookupSection(panel: ReturnType<typeof within>): HTMLElement {
  return panel.getByRole("region", { name: "Find a member" });
}

/** The cards of a list, not the lists inside them. */
const cardsOf = (list: HTMLElement) => [...list.querySelectorAll<HTMLElement>(":scope > li")];

const messages = () => useToastStore.getState().toasts.map((toast) => toast.message);

describe("who sees moderation", () => {
  it("asks a signed-out person to sign in, and tells a member it isn't for them", async () => {
    serve(null);
    const panel = await openMod();
    expect(await panel.findByText("Sign in to moderate")).toBeInTheDocument();
  });

  it("tells a member it is for moderators, and asks for nothing", async () => {
    const routes = serve(meFixture());
    const panel = await openMod();
    expect(await panel.findByText("This part is for moderators")).toBeInTheDocument();
    expect(routes.callsTo("GET /mod/reports")).toHaveLength(0);
  });

  it("gives a trusted member the photo queue alone", async () => {
    const routes = serve(TRUSTED);
    const panel = await openMod("/mod", "Photos to approve");
    expect(await panel.findByRole("list", { name: "Photos waiting for approval" })).toBeInTheDocument();
    expect(panel.queryByRole("tab")).toBeNull();
    expect(routes.callsTo("GET /mod/reports")).toHaveLength(0);
  });

  it("asks a moderator who hasn't finished joining to do that first", async () => {
    const routes = serve(meFixture({ role: "moderator", needs_welcome: true, age_band: null }));
    const panel = await openMod();
    expect(await panel.findByText("Finish joining first")).toBeInTheDocument();
    expect(routes.callsTo("GET /mod/reports")).toHaveLength(0);
  });
});

describe("the report queue", () => {
  it("puts reports with a legal deadline first and marks them, with enough of each target to decide", async () => {
    serve(MODERATOR);
    const panel = await openMod();
    const list = await panel.findByRole("list", { name: "Open reports" });
    const cards = within(list).getAllByRole("listitem");
    expect(cards.map((card) => card.querySelector(".fc-mod-card__reason")?.textContent)).toEqual([
      "Untrue about a person",
      "Reveals personal details",
      "Under 16",
    ]);
    expect(cards[0]).toHaveTextContent(/Legal deadline · (Due by|Overdue since) Fri 13 Nov/);
    expect(cards[1]).not.toHaveTextContent("Legal deadline");
    const privacy = within(cards[1] as HTMLElement);
    expect(privacy.getByLabelText("The reporter's note")).toHaveTextContent("It names the farm and the farmer.");
    expect(privacy.getByText("The farmer at Lower Barn says you can park in his yard.")).toBeInTheDocument();
    expect(privacy.getByText(/Posted by/)).toHaveTextContent("Posted by Mary Anning @KeenLynchet7 · Member");
    expect(privacy.getByRole("link", { name: "See it in place" })).toHaveAttribute("href", "/f/f-ring");
    // A person is banned, never hidden, and that is done from the lookup, which asks what may be done to them.
    const person = within(cards[2] as HTMLElement);
    expect(person.queryByRole("button", { name: /^Hide/ })).toBeNull();
    expect(person.queryByRole("button", { name: /^Ban/ })).toBeNull();
    expect(person.getByRole("link", { name: "Look up KeenLynchet7" })).toHaveAttribute(
      "href",
      "/mod/members?handle=KeenLynchet7",
    );
  });

  it("takes a reported person to the lookup, which says what may be done to them", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/KeenLynchet7", () => json(modPersonFixture()));
    const panel = await openMod();
    const list = await panel.findByRole("list", { name: "Open reports" });
    await user.click(within(list).getByRole("link", { name: "Look up KeenLynchet7" }));
    const lookup = within(lookupSection(panel));
    expect(await lookup.findByRole("button", { name: "Ban KeenLynchet7" })).toBeInTheDocument();
    expect(lookup.getByLabelText("Handle")).toHaveValue("KeenLynchet7");
    expect(panel.getByRole("heading", { name: "Find a member" })).toHaveFocus();
  });

  it("upholds a report and hides its target in one go, with a note for the log", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("POST /mod/comments/501/hide", () =>
      json({ target_kind: "comment", target_id: "501", hidden: true, hidden_at: "2026-11-11T10:00:00Z" }),
    );
    routes.on("POST /mod/reports/1/resolve", () => json({ report: { ...PRIVACY, status: "upheld" }, resolved: 1 }));
    const panel = await openMod();
    const list = await panel.findByRole("list", { name: "Open reports" });
    const card = within(within(list).getAllByRole("listitem")[1] as HTMLElement);
    await user.click(card.getByRole("button", { name: "Uphold" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Uphold this report?" }));
    expect(dialog.getByRole("checkbox", { name: /Hide it as well/ })).toBeChecked();
    await user.type(dialog.getByLabelText("Note for the log"), "Names a private landowner.");
    await user.click(dialog.getByRole("button", { name: "Uphold and hide" }));
    // Gone from the queue at once.
    await waitFor(() => expect(within(list).getAllByRole("listitem")).toHaveLength(2));
    await waitFor(() => expect(routes.callsTo("POST /mod/reports/1/resolve")).toHaveLength(1));
    expect(routes.callsTo("POST /mod/comments/501/hide")[0]?.body).toEqual({ reason: "Names a private landowner." });
    expect(routes.callsTo("POST /mod/reports/1/resolve")[0]?.body).toEqual({
      outcome: "upheld",
      note: "Names a private landowner.",
    });
    expect(messages()).toContain("Upheld and hidden.");
  });

  it("puts a dismissed report back, with a toast, when the server refuses", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("POST /mod/reports/1/resolve", () => apiError(409, "report_already_resolved", "Already resolved."));
    const panel = await openMod();
    const list = await panel.findByRole("list", { name: "Open reports" });
    await user.click(
      within(within(list).getAllByRole("listitem")[1] as HTMLElement).getByRole("button", { name: "Dismiss" }),
    );
    const dialog = within(await screen.findByRole("dialog", { name: "Dismiss this report?" }));
    expect(dialog.queryByRole("checkbox")).toBeNull();
    await user.type(dialog.getByLabelText("Note for the log"), "Public footpath.");
    await user.click(dialog.getByRole("button", { name: "Dismiss" }));
    await waitFor(() => expect(messages()).toContain("The report couldn't be resolved. Already resolved."));
    expect(within(list).getAllByRole("listitem")).toHaveLength(3);
  });

  it("says when there's nothing to do", async () => {
    serve(MODERATOR, []);
    const panel = await openMod();
    expect(await panel.findByText("No reports are waiting")).toBeInTheDocument();
  });

  it("says when the queue can't be loaded, and tries again", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/reports", () => apiError(400, "bad_request", "The queue is stuck."));
    const panel = await openMod();
    expect(await panel.findByText("The reports couldn't be loaded")).toBeInTheDocument();
    routes.on("GET /mod/reports", () => json({ items: [PRIVACY], next_cursor: null }));
    await user.click(panel.getByRole("button", { name: "Try again" }));
    expect(await panel.findByRole("list", { name: "Open reports" })).toBeInTheDocument();
  });
});

describe("photos, members and the log", () => {
  it("approves a photo and refuses another with a reason", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/media", () =>
      json({
        items: [queuedPhotoFixture(), queuedPhotoFixture({ id: 78, url: "/api/v1/media/78" })],
        next_cursor: null,
      }),
    );
    routes.on("POST /mod/media/77/approve", () => json(queuedPhotoFixture({ approved: true })));
    routes.on("POST /mod/media/78/reject", () => json(queuedPhotoFixture({ id: 78, rejected: true })));
    const panel = await openMod("/mod/photos");
    const list = await panel.findByRole("list", { name: "Photos waiting for approval" });
    const [first, second] = cardsOf(list);
    expect(within(first as HTMLElement).getByRole("img", { name: "Photo uploaded by Mary Anning" })).toHaveAttribute(
      "src",
      "/api/v1/media/77",
    );
    expect(within(first as HTMLElement).getByText(/200 KB/)).toBeInTheDocument();
    await user.click(within(first as HTMLElement).getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(cardsOf(list)).toHaveLength(1));
    await user.click(within(second as HTMLElement).getByRole("button", { name: "Refuse" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Refuse this photo?" }));
    await user.type(dialog.getByLabelText("Why"), "Shows a house.");
    await user.click(dialog.getByRole("button", { name: "Refuse it" }));
    expect(await panel.findByText("No photos are waiting")).toBeInTheDocument();
    expect(routes.callsTo("POST /mod/media/78/reject")[0]?.body).toEqual({ reason: "Shows a house." });
  });

  it("says the points that make a member eligible as /meta gives them", async () => {
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/eligible", () => json({ items: [], next_cursor: null }));
    const panel = await openMod("/mod/members");
    expect(await panel.findByText(/Members who reach 50 points show here/)).toBeInTheDocument();
    expect(panel.getByText(/Members with 50 points or more\./)).toBeInTheDocument();
  });

  it("says whatever points the server gives", async () => {
    const routes = serve(MODERATOR);
    routes.on("GET /meta", () =>
      json({ ...metaFixture, limits: { ...metaFixture.limits, moderation: { trusted_at_points: 75 } } }),
    );
    routes.on("GET /mod/users/eligible", () => json({ items: [], next_cursor: null }));
    const panel = await openMod("/mod/members");
    expect(await panel.findByText(/Members who reach 75 points show here/)).toBeInTheDocument();
    expect(panel.getByText(/Members with 75 points or more\./)).toBeInTheDocument();
  });

  it("says it without a number when an older server gives none", async () => {
    const { limits: _limits, ...older } = metaFixture;
    const routes = serve(MODERATOR);
    routes.on("GET /meta", () => json(older));
    routes.on("GET /mod/users/eligible", () => json({ items: [], next_cursor: null }));
    const panel = await openMod("/mod/members");
    expect(await panel.findByText(/Members who reach enough points show here/)).toBeInTheDocument();
    expect(panel.getByText(/Members with enough points\./)).toBeInTheDocument();
  });

  it("lists who could be trusted with where their points came from, and makes one trusted", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("PUT /mod/users/KeenLynchet7/role", () => json({ ...eligibleFixture().user, role: "trusted" }));
    const panel = await openMod("/mod/members");
    const list = await panel.findByRole("list", { name: "Members who could be trusted" });
    const card = within(cardsOf(list)[0] as HTMLElement);
    expect(card.getByText("54 points · Joined September 2026")).toBeInTheDocument();
    expect(
      card.getByText("Their finding reached Seen by others, Corroborated and Checked on the ground."),
    ).toBeInTheDocument();
    expect(card.getByText("Second looks, counted together")).toBeInTheDocument();
    expect(card.getByText("Also on it: Sam Hill")).toBeInTheDocument();
    expect(card.getByText(/on 1 of 1/)).toBeInTheDocument();
    await user.click(card.getByRole("button", { name: "Make trusted" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Change KeenLynchet7's role" }));
    await user.type(dialog.getByLabelText("Why"), "Careful, independent work.");
    await user.click(dialog.getByRole("button", { name: "Make them trusted member" }));
    expect(await panel.findByText("Nobody is waiting")).toBeInTheDocument();
    expect(routes.callsTo("PUT /mod/users/KeenLynchet7/role")[0]?.body).toEqual({
      role: "trusted",
      reason: "Careful, independent work.",
    });
  });

  it("looks someone up through the moderators' view and offers exactly what the server allows", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/KeenLynchet7", () => json(modPersonFixture()));
    const panel = within(lookupSection(await openMod("/mod/members?handle=KeenLynchet7")));
    expect(await panel.findByRole("link", { name: "Mary Anning" })).toHaveAttribute("href", "/u/KeenLynchet7");
    expect(panel.getByText(/Member · 12 points · Joined September 2026/)).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Ban KeenLynchet7" })).toBeInTheDocument();
    const refusals = within(panel.getByRole("list", { name: "What you can't do" }));
    expect(
      refusals.getByText(/A member needs 50 points to be made trusted, and they have 12 points\./),
    ).toHaveTextContent("Trusted member");
    // In the server's words, one line for each reason.
    expect(refusals.getByText(/Only an admin makes or unmakes a moderator\./)).toHaveTextContent(/^Moderator:/);
    expect(refusals.getByText(/Admins are made and unmade outside OpenAntiquity\./)).toHaveTextContent(/^Admin:/);
    await user.click(panel.getByRole("button", { name: "Change role" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Change KeenLynchet7's role" }));
    expect(dialog.getAllByRole("radio").map((radio) => radio.textContent)).toEqual(["Archaeologist"]);
    await user.click(dialog.getByRole("button", { name: "Cancel" }));
    // The public profile, which can't find a banned or deleted person, is never asked.
    expect(routes.callsTo("GET /users/KeenLynchet7")).toHaveLength(0);
  });

  it("gives an admin the roles an admin may give a moderator", async () => {
    const user = userEvent.setup();
    const routes = serve(meFixture({ handle: "AdminAda", display_name: "Ada Admin", role: "admin" }));
    routes.on("GET /mod/users/ModMax", () =>
      json(
        modPersonFixture({
          handle: "ModMax",
          display_name: "Max Moss",
          role: "moderator",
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
        }),
      ),
    );
    const panel = within(lookupSection(await openMod("/mod/members?handle=ModMax")));
    expect(await panel.findByRole("button", { name: "Ban ModMax" })).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Change role" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Change ModMax's role" }));
    expect(dialog.getAllByRole("radio").map((radio) => radio.textContent)).toEqual([
      "Member",
      "Trusted member",
      "Archaeologist",
    ]);
  });

  it("offers nothing on a moderator to another moderator, and says why", async () => {
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/ModMax", () =>
      json(
        modPersonFixture({
          handle: "ModMax",
          display_name: "Max Moss",
          role: "moderator",
          actions: OUT_OF_REACH_ACTIONS,
        }),
      ),
    );
    const panel = within(lookupSection(await openMod("/mod/members?handle=ModMax")));
    const refusals = within(await panel.findByRole("list", { name: "What you can't do" }));
    expect(refusals.getByText(/Only an admin can ban or unban a moderator\./)).toHaveTextContent(/^Ban/);
    expect(panel.queryByRole("button", { name: "Change role" })).toBeNull();
    expect(panel.queryByRole("button", { name: /^Ban/ })).toBeNull();
  });

  it("finds a banned person, says since when, and lifts the ban with what the server then allows", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    let person = bannedPersonFixture();
    routes.on("GET /mod/users/BannedBob", () => json(person));
    routes.on("POST /mod/users/BannedBob/unban", () => {
      person = bannedPersonFixture({ banned: false, banned_at: null, actions: MEMBER_ACTIONS });
      return json({ user: { ...person, actions: undefined }, sessions_ended: 0 });
    });
    const panel = within(lookupSection(await openMod("/mod/members?handle=BannedBob")));
    expect(await panel.findByText(/Banned since 12 November 2026/)).toBeInTheDocument();
    // A banned person's page can't be found, so the name isn't a link.
    expect(panel.queryByRole("link", { name: "Bob Barrow" })).toBeNull();
    expect(panel.queryByRole("button", { name: "Change role" })).toBeNull();
    expect(panel.getByText(/This account is banned\. Lift the ban first\./)).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Lift the ban on BannedBob" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Lift the ban on BannedBob?" }));
    await user.type(dialog.getByLabelText("Why"), "Appealed.");
    await user.click(dialog.getByRole("button", { name: "Lift the ban" }));
    expect(await panel.findByRole("button", { name: "Ban BannedBob" })).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Change role" })).toBeInTheDocument();
    expect(panel.queryByText(/Banned since/)).toBeNull();
    expect(routes.callsTo("POST /mod/users/BannedBob/unban")[0]?.body).toEqual({ reason: "Appealed." });
    expect(messages()).toContain("The ban on BannedBob is lifted.");
  });

  it("says it is saving and offers nothing while a ban is sent, then shows the person as the server gives them", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    let person = modPersonFixture();
    routes.on("GET /mod/users/KeenLynchet7", () => json(person));
    let answer = () => {};
    routes.on(
      "POST /mod/users/KeenLynchet7/ban",
      () =>
        new Promise<Response>((resolve) => {
          answer = () => {
            person = modPersonFixture({ banned: true, banned_at: "2026-11-12T09:30:00Z", actions: BANNED_ACTIONS });
            resolve(json({ user: { ...person, actions: undefined }, sessions_ended: 1 }));
          };
        }),
    );
    const panel = within(lookupSection(await openMod("/mod/members?handle=KeenLynchet7")));
    await user.click(await panel.findByRole("button", { name: "Ban KeenLynchet7" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Ban KeenLynchet7?" }));
    // Decision 0019: a ban stops their evidence and verifications, not their answers and votes.
    expect(dialog.getByText(/evidence and verifications stop counting/)).toBeInTheDocument();
    expect(dialog.getByText(/second looks and votes keep counting as they were given/)).toBeInTheDocument();
    await user.type(dialog.getByLabelText("Why"), "Spam.");
    await user.click(dialog.getByRole("button", { name: "Ban them" }));
    // Until the server has answered, the card says nothing of the ban and offers nothing.
    expect(await panel.findByText("Saving…")).toBeInTheDocument();
    expect(panel.queryByText(/Banned/)).toBeNull();
    expect(panel.queryByRole("button", { name: /ban|role/i })).toBeNull();
    expect(panel.queryByRole("list", { name: "What you can't do" })).toBeNull();
    act(() => answer());
    expect(await panel.findByText(/Banned since 12 November 2026/)).toBeInTheDocument();
    expect(panel.queryByText("Saving…")).toBeNull();
    expect(panel.getByRole("button", { name: "Lift the ban on KeenLynchet7" })).toBeInTheDocument();
    expect(messages()).toContain("KeenLynchet7 is banned.");
  });

  it("says why a ban was refused, and asks for the person again", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/KeenLynchet7", () => json(modPersonFixture()));
    routes.on("POST /mod/users/KeenLynchet7/ban", () => apiError(409, "already_banned", "They're banned already."));
    const panel = within(lookupSection(await openMod("/mod/members?handle=KeenLynchet7")));
    await user.click(await panel.findByRole("button", { name: "Ban KeenLynchet7" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Ban KeenLynchet7?" }));
    await user.type(dialog.getByLabelText("Why"), "Spam.");
    await user.click(dialog.getByRole("button", { name: "Ban them" }));
    await waitFor(() => expect(messages()).toContain("They couldn't be banned. They're banned already."));
    await waitFor(() => expect(routes.callsTo("GET /mod/users/KeenLynchet7")).toHaveLength(2));
    expect(await panel.findByRole("button", { name: "Ban KeenLynchet7" })).toBeInTheDocument();
    expect(panel.queryByText(/Banned since/)).toBeNull();
  });

  it("shows a deleted account, and says once that nothing can be done to it", async () => {
    serve(MODERATOR).on("GET /mod/users/Former-4DG6HQ3X", () => json(deletedPersonFixture()));
    const panel = within(lookupSection(await openMod("/mod/members?handle=Former-4DG6HQ3X")));
    expect(await panel.findByText("Former member")).toBeInTheDocument();
    expect(panel.getByText(/Account deleted/)).toBeInTheDocument();
    expect(panel.queryByRole("link", { name: "Former member" })).toBeNull();
    expect(panel.getByText("Their account is deleted, so nothing can be changed.")).toBeInTheDocument();
    expect(panel.queryByRole("button", { name: /ban|role/i })).toBeNull();
  });

  it("shows a role and a refusal this build has no words for by what the server sends", async () => {
    const user = userEvent.setup();
    const person = modPersonFixture();
    serve(MODERATOR).on("GET /mod/users/KeenLynchet7", () =>
      json({
        ...person,
        actions: {
          ...person.actions,
          ban: { allowed: false, reason: "cooling_off" },
          roles: { ...person.actions.roles, field_officer: { allowed: true, reason: null } },
        },
      }),
    );
    const panel = within(lookupSection(await openMod("/mod/members?handle=KeenLynchet7")));
    expect(await panel.findByText(/OpenAntiquity doesn't allow this just now\./)).toHaveTextContent(/^Ban/);
    await user.click(panel.getByRole("button", { name: "Change role" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Change KeenLynchet7's role" }));
    expect(dialog.getAllByRole("radio").map((radio) => radio.textContent)).toEqual(["Archaeologist", "field officer"]);
  });

  it("says plainly why not when a server older than the messages sends none, during a rolling deploy", async () => {
    const person = modPersonFixture();
    const bare = ({ message: _gone, ...action }: { allowed: boolean; reason: string | null; message: string | null }) =>
      action;
    const older = {
      ban: bare(person.actions.ban),
      unban: bare(person.actions.unban),
      roles: Object.fromEntries(Object.entries(person.actions.roles).map(([role, action]) => [role, bare(action)])),
    };
    serve(MODERATOR).on("GET /mod/users/KeenLynchet7", () => json({ ...person, actions: older }));
    const panel = within(lookupSection(await openMod("/mod/members?handle=KeenLynchet7")));
    const refusals = within(await panel.findByRole("list", { name: "What you can't do" }));
    // Every refusal that isn't left unsaid, in one line, since none says more.
    expect(refusals.getAllByRole("listitem")).toHaveLength(1);
    expect(refusals.getByText(/OpenAntiquity doesn't allow this just now\./)).toHaveTextContent(
      /^Trusted member, moderator or admin:/,
    );
    expect(panel.getByRole("button", { name: "Ban KeenLynchet7" })).toBeInTheDocument();
  });

  it.each([
    [404, "user_not_found", "Nobody has that handle", /Check it and try again\./],
    [403, "moderators_only", "This is for moderators", /Your role may have changed since this page opened\./],
    [403, "banned", "Your account is suspended", /While it is, you can't moderate\./],
  ])("says plainly when the lookup is refused with %s %s", async (status, code, title, words) => {
    serve(MODERATOR).on("GET /mod/users/Gone", () => apiError(status, code, "Refused."));
    const panel = within(lookupSection(await openMod("/mod/members?handle=Gone")));
    expect(await panel.findByRole("heading", { name: title })).toBeInTheDocument();
    expect(panel.getByText(words)).toBeInTheDocument();
    if (code === "user_not_found") expect(panel.getByText(words)).toHaveTextContent("Nobody has the handle Gone.");
    expect(panel.queryByRole("button", { name: /ban|role/i })).toBeNull();
  });

  it("asks someone who hasn't finished joining to do that before looking anyone up", async () => {
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/Gone", () => {
      // The server checks the welcome step before the role, and the session then learns it is owed.
      routes.on("GET /auth/me", () => json({ ...MODERATOR, needs_welcome: true, age_band: null }));
      return apiError(403, "onboarding_required", "Choose your age band and accept the contributor terms.");
    });
    const panel = await openMod("/mod/members?handle=Gone");
    // The welcome sheet opens over the page, which says the same beneath it.
    await waitFor(() => expect(useAccountUi.getState().sheet).toBe("welcome"));
    await waitFor(() => expect(panel.getByText("Finish joining first")).toBeInTheDocument());
    expect(panel.queryByRole("button", { name: /ban|role/i, hidden: true })).toBeNull();
  });

  it("asks someone whose session ended to sign in again", async () => {
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/Gone", () => {
      routes.on("GET /auth/me", () => apiError(401, "unauthorised"));
      return apiError(401, "unauthorised", "You need to sign in to do that.");
    });
    const panel = await openMod("/mod/members?handle=Gone");
    expect(await panel.findByText("Sign in to moderate")).toBeInTheDocument();
    expect(panel.queryByRole("region", { name: "Find a member" })).toBeNull();
  });

  it("offers to try again when the lookup fails for another reason", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/KeenLynchet7", () => apiError(400, "bad_request", "Something went wrong."));
    const panel = within(lookupSection(await openMod("/mod/members?handle=KeenLynchet7")));
    expect(await panel.findByRole("heading", { name: "They couldn't be looked up" })).toBeInTheDocument();
    routes.on("GET /mod/users/KeenLynchet7", () => json(modPersonFixture()));
    await user.click(panel.getByRole("button", { name: "Try again" }));
    expect(await panel.findByRole("button", { name: "Ban KeenLynchet7" })).toBeInTheDocument();
  });

  it("looks up a member from the list of who could be trusted", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("GET /mod/users/KeenLynchet7", () => json(modPersonFixture({ reputation: 54 })));
    const panel = await openMod("/mod/members");
    const list = await panel.findByRole("list", { name: "Members who could be trusted" });
    // The list offers no ban of its own, so it asks nothing more of the server.
    expect(within(list).queryByRole("button", { name: /^Ban/ })).toBeNull();
    expect(routes.callsTo("GET /mod/users/KeenLynchet7")).toHaveLength(0);
    await user.click(within(list).getByRole("link", { name: "Look up KeenLynchet7" }));
    const lookup = within(lookupSection(panel));
    expect(await lookup.findByRole("button", { name: "Ban KeenLynchet7" })).toBeInTheDocument();
    expect(panel.getByRole("heading", { name: "Find a member" })).toHaveFocus();
  });

  it("writes the log in the server's words for what was done and to what", async () => {
    const routes = serve(MODERATOR);
    const { vocab } = metaFixture;
    routes.on("GET /meta", () =>
      json({
        ...metaFixture,
        vocab: {
          ...vocab,
          moderation_actions: [{ id: "hide", label: "zzz-hid" }],
          moderation_targets: [
            { id: "comment", label: "Zzz comment", phrase: "a zzz comment", this_phrase: "this zzz comment" },
          ],
        },
      }),
    );
    const panel = await openMod("/mod/log");
    const list = await panel.findByRole("list", { name: "Moderation log" });
    const entry = within(cardsOf(list)[0] as HTMLElement);
    expect(entry.getByText("Morag Kerr zzz-hid a zzz comment on “Ring ditch by the long barrow”.")).toBeInTheDocument();
    expect(entry.getByText("Zzz comment")).toBeInTheDocument();
  });

  it("writes the log as sentences, and shows something hidden again from it", async () => {
    const user = userEvent.setup();
    const routes = serve(MODERATOR);
    routes.on("POST /mod/comments/501/unhide", () =>
      json({ target_kind: "comment", target_id: "501", hidden: false, hidden_at: null }),
    );
    const panel = await openMod("/mod/log");
    const list = await panel.findByRole("list", { name: "Moderation log" });
    const entry = within(cardsOf(list)[0] as HTMLElement);
    expect(entry.getByText("Morag Kerr hid a comment on “Ring ditch by the long barrow”.")).toBeInTheDocument();
    expect(entry.getByLabelText("Their reason")).toHaveTextContent("Names a private landowner.");
    await user.click(entry.getByRole("button", { name: "Show this comment again" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Show this comment again?" }));
    await user.type(dialog.getByLabelText("Why"), "The landowner agreed.");
    await user.click(dialog.getByRole("button", { name: "Show it again" }));
    expect(await entry.findByRole("button", { name: "Hide this comment" })).toBeInTheDocument();
    expect(routes.callsTo("POST /mod/comments/501/unhide")).toHaveLength(1);
  });
});
