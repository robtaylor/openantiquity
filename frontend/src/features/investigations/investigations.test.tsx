import { act, screen, waitFor, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { useLocation } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { useViewAreaStore } from "../../map/store.js";
import { type ApiRoutes, routeApi } from "../../test/apiRoutes.js";
import { FakeEventSource, useFakeEventSource } from "../../test/fakeEventSource.js";
import {
  ADA,
  AVEBURY_AREA,
  FakeInvestigations,
  GUS,
  itemFinding,
  itemRecord,
  MARY,
} from "../../test/fixtures/investigations.js";
import { meFixture } from "../../test/fixtures/me.js";
import { go, json, mapReady, Navigator, renderShell, setUpShellTests } from "../../test/shellHarness.js";
import { useInvestigationArea } from "./area.js";
import { AREA_SOURCE } from "./useAreaOnMap.js";

vi.mock("maplibre-gl", async () => {
  const fake = await import("../../test/fakeMapLibre.js");
  return { Map: fake.FakeMap };
});

const harness = setUpShellTests();
let api: ApiRoutes;
let fake: FakeInvestigations;
let signedIn: typeof ADA | null;
/** Requests whose path matches are left waiting for an answer that never comes. */
let held: RegExp | null;

const ADA_ME = meFixture();
const MARY_ME = meFixture({ id: 7, handle: MARY.handle, display_name: MARY.display_name });

function signIn(person: typeof ADA | null): void {
  signedIn = person;
  const me = person === ADA ? ADA_ME : person === MARY ? MARY_ME : null;
  api.on("GET /auth/me", () =>
    me ? json(me) : json({ error: { code: "unauthorised", message: "Sign in first." } }, 401),
  );
}

beforeEach(() => {
  useInvestigationArea.setState({ shape: null });
  signedIn = null;
  held = null;
  fake = new FakeInvestigations({ me: () => signedIn, people: [ADA, MARY, GUS] });
  api = routeApi(harness.fetchMock());
  const viaApi = harness.fetchMock().getMockImplementation();
  harness.fetchMock().mockImplementation(async (input: unknown, init?: RequestInit) => {
    const url = new URL(String(input), "http://localhost");
    const path = url.pathname.replace(/^\/api\/v1/, "");
    if (path.startsWith("/investigations")) {
      if (held?.test(path)) return new Promise<Response>(() => {});
      api.calls.push({
        method: init?.method ?? "GET",
        path,
        url,
        body: typeof init?.body === "string" ? JSON.parse(init.body) : undefined,
        headers: new Headers(init?.headers),
      });
      const body = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      const answer = fake.handle(init?.method ?? "GET", path, url.searchParams, body);
      if (answer) return answer.status === 204 ? new Response(null, { status: 204 }) : json(answer.body, answer.status);
    }
    return viaApi?.(input, init);
  });
  signIn(null);
});

function Address() {
  const { pathname, search } = useLocation();
  return <output data-testid="address">{`${pathname}${search}`}</output>;
}

async function panel(name: string | RegExp): Promise<HTMLElement> {
  return screen.findByRole("complementary", { name });
}

describe("the list", () => {
  it("shows the public ones signed out, and asks for sign-in for one's own", async () => {
    fake.seed({ title: "Barrows of Overton Down", owner: GUS, visibility: "public", summary: "Walking the down." });
    fake.seed({ title: "Secret notebook", owner: GUS });
    const user = userEvent.setup();
    renderShell("/investigations");
    const list = await panel("Investigations");
    expect(await within(list).findByRole("link", { name: /Barrows of Overton Down/ })).toBeInTheDocument();
    expect(within(list).getByText("Walking the down.")).toBeInTheDocument();
    expect(within(list).queryByText("Secret notebook")).toBeNull();
    expect(within(list).getByRole("tab", { name: "Public" })).toHaveAttribute("aria-selected", "true");

    await user.click(within(list).getByRole("tab", { name: "Yours" }));
    expect(within(list).getByText("Sign in to see your investigations")).toBeInTheDocument();
    // Nothing that needs an account is asked for.
    expect(api.calls.some((call) => call.url.searchParams.get("scope") === "mine")).toBe(false);
  });

  it("shows one as soon as a live event says it was published", async () => {
    useFakeEventSource();
    renderShell("/investigations");
    const list = await panel("Investigations");
    expect(await within(list).findByText(/No public investigations/)).toBeInTheDocument();
    act(() => FakeEventSource.current().open());
    const id = fake.seed({ title: "Just published", owner: GUS, visibility: "public" });
    act(() =>
      FakeEventSource.current().activity({
        id: 30,
        kind: "investigation_published",
        actor: GUS.handle,
        investigation: id,
      }),
    );
    expect(await within(list).findByRole("link", { name: /Just published/ })).toBeInTheDocument();
  });

  it("narrows the public list to those whose area is in view", async () => {
    fake.seed({ title: "Near", owner: GUS, visibility: "public", area: AVEBURY_AREA });
    fake.seed({ title: "Far away", owner: GUS, visibility: "public" });
    const user = userEvent.setup();
    renderShell("/investigations?list=public");
    await mapReady();
    act(() => useViewAreaStore.getState().setArea([-1.9, 51.4, -1.8, 51.45], 14));
    const list = await panel("Investigations");
    await within(list).findByRole("link", { name: /Far away/ });
    await user.click(within(list).getByRole("switch", { name: "Only those whose area is in view" }));
    await waitFor(() => expect(within(list).queryByRole("link", { name: /Far away/ })).toBeNull());
    expect(within(list).getByRole("link", { name: /Near/ })).toBeInTheDocument();
    const asked = api.calls.filter((call) => call.url.searchParams.has("bbox"));
    expect(asked.at(-1)?.url.searchParams.get("bbox")).toBe("-1.900,51.400,-1.800,51.450");
  });

  it("starts one with a title and nothing else, and opens it", async () => {
    signIn(ADA);
    const user = userEvent.setup();
    renderShell("/investigations", <Address />);
    const list = await panel("Investigations");
    await within(list).findByText("You haven't started one yet");
    await user.click(within(list).getByRole("button", { name: "Start an investigation" }));
    expect(within(list).getByLabelText("Start an investigation")).toHaveFocus();
    await user.click(within(list).getByRole("button", { name: "Start" }));
    expect(within(list).getByRole("alert")).toHaveTextContent("Give it a title");
    await user.type(within(list).getByLabelText("Start an investigation"), "Hollow ways");
    await user.click(within(list).getByRole("button", { name: "Start" }));
    await panel("Hollow ways");
    expect(screen.getByTestId("address")).toHaveTextContent("/i/inv1");
    expect(api.calls.find((call) => call.method === "POST")?.body).toEqual({ title: "Hollow ways" });
  });

  it("never shows one list's investigations under another's tab while that list loads", async () => {
    signIn(ADA);
    fake.seed({ title: "Barrows of Overton Down", owner: ADA });
    fake.seed({ title: "Hollow ways to the ford", owner: ADA });
    const user = userEvent.setup();
    renderShell("/investigations?list=mine");
    const list = await panel("Investigations");
    await within(list).findByRole("link", { name: /Hollow ways to the ford/ });
    // The invitations never come, so whatever shows under their tab is what was kept from before.
    held = /^\/investigations$/;
    await user.click(within(list).getByRole("tab", { name: "Invitations" }));
    expect(within(list).queryByRole("button", { name: "Accept" })).toBeNull();
    expect(within(list).queryByRole("link", { name: /Hollow ways to the ford/ })).toBeNull();
    expect(within(list).getByText("Loading the investigations")).toBeInTheDocument();
  });

  it("lets someone invited accept from the list", async () => {
    signIn(MARY);
    const id = fake.seed({ title: "Enclosures of the Kennet", owner: GUS, visibility: "unlisted" });
    fake.invite(id, MARY, "editor");
    const user = userEvent.setup();
    renderShell("/investigations?list=invited", <Address />);
    const list = await panel("Investigations");
    await within(list).findByRole("link", { name: /Enclosures of the Kennet/ });
    await user.click(within(list).getByRole("button", { name: "Accept" }));
    await panel("Enclosures of the Kennet");
    expect(screen.getByTestId("address")).toHaveTextContent(`/i/${id}`);
    expect(fake.store.get(id)?.members.find((member) => member.user.handle === MARY.handle)?.accepted).toBe(true);
  });
});

describe("a notebook", () => {
  it("renders its notes as Markdown and never as HTML, and draws its area on the map", async () => {
    const id = fake.seed({
      title: "Hollow ways",
      owner: GUS,
      visibility: "public",
      area: AVEBURY_AREA,
      notes:
        "# Plan\n\nWalk the **east** side. <img src=x onerror=alert(1)> [HER](https://example.org/her) [bad](javascript:alert(1))",
    });
    renderShell(`/i/${id}`);
    const map = await mapReady();
    const page = await panel("Hollow ways");
    expect(within(page).getByRole("heading", { name: "Plan" })).toBeInTheDocument();
    expect(within(page).getByText("east").tagName).toBe("STRONG");
    expect(page.querySelector("img")).toBeNull();
    expect(within(page).getByText(/<img src=x onerror=alert\(1\)>/)).toBeInTheDocument();
    expect(within(page).getByRole("link", { name: /HER/ })).toHaveAttribute("href", "https://example.org/her");
    expect(within(page).queryByRole("link", { name: /bad/ })).toBeNull();
    await waitFor(() => {
      const data = map.sourceData(AREA_SOURCE) as { features: unknown[] } | undefined;
      expect(data?.features).toHaveLength(1);
    });
    // A reader is offered nothing to change.
    expect(within(page).queryByRole("button", { name: /Edit the title/ })).toBeNull();
    expect(within(page).queryByRole("button", { name: "Add a note" })).toBeNull();
  });

  it("draws each kind of item for what it is, and one it may not show as a line saying why", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Everything", owner: ADA }, [
      { kind: "finding", finding: itemFinding().public_id, note: "Seen from the **ridge**." },
      { kind: "record", record_id: itemRecord().id },
      { kind: "view", view: { centre: [-1.85, 51.43], zoom: 16, layer: "composite" }, title: "From the south" },
      {
        kind: "reference",
        title: "Wiltshire barrows",
        reference: { url: "https://example.org/b", citation: "Grinsell 1957" },
      },
      { kind: "note", note: "Plain words" },
    ]);
    fake.store.get(id)?.items.push({
      id: 999,
      kind: "record",
      position: 5,
      title: null,
      note: null,
      unavailable: "gone",
      added_by: ADA,
      created_at: "2026-11-10T10:00:00Z",
    });
    renderShell(`/i/${id}`);
    const page = await panel("Everything");
    const items = await within(page).findAllByRole("listitem");
    const cards = items.filter((item) => item.classList.contains("fc-inv-item"));
    expect(cards).toHaveLength(6);
    expect(within(cards[0] as HTMLElement).getByRole("link", { name: /Round barrow on Overton Hill/ })).toHaveAttribute(
      "href",
      `/f/${itemFinding().public_id}`,
    );
    expect(within(cards[0] as HTMLElement).getByText("ridge").tagName).toBe("STRONG");
    expect(within(cards[1] as HTMLElement).getByRole("link", { name: /West Kennet Avenue/ })).toHaveAttribute(
      "href",
      "/r/101",
    );
    expect(within(cards[2] as HTMLElement).getByRole("button", { name: "Show this view" })).toBeInTheDocument();
    expect(within(cards[3] as HTMLElement).getByText("Grinsell 1957")).toBeInTheDocument();
    expect(within(cards[4] as HTMLElement).getByText("Plain words")).toBeInTheDocument();
    expect(
      within(cards[5] as HTMLElement).getByText("This record has left the index since it was added."),
    ).toBeInTheDocument();
  });

  it("moves an item at once, saves it, and puts it back with a toast when the server refuses", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Order", owner: ADA }, [
      { kind: "note", note: "Alpha" },
      { kind: "note", note: "Bravo" },
    ]);
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Order");
    await within(page).findByText("Alpha");
    await user.click(within(page).getByRole("button", { name: "Move “Bravo” up" }));
    const texts = () => [...page.querySelectorAll(".fc-inv-item .fc-inv-item__note")].map((note) => note.textContent);
    expect(texts()).toEqual(["Bravo", "Alpha"]);
    await waitFor(() => expect(fake.store.get(id)?.items.map((item) => item.note)).toEqual(["Bravo", "Alpha"]));
    const move = api.calls.find((call) => call.path.endsWith("/move"));
    expect(move?.body).toEqual({ after: null });

    // By the keyboard, on the handle, which keeps focus.
    const handle = within(page).getByRole("button", { name: /^Move “Bravo”, place 1 of 2/ });
    handle.focus();
    await user.keyboard("{ArrowDown}");
    expect(texts()).toEqual(["Alpha", "Bravo"]);
    await waitFor(() =>
      expect(within(page).getByRole("button", { name: /^Move “Bravo”, place 2 of 2/ })).toHaveFocus(),
    );

    fake.failNext("POST", /\/move$/);
    await user.click(within(page).getByRole("button", { name: "Move “Bravo” up" }));
    expect(await screen.findByText(/The new order couldn't be saved/)).toBeInTheDocument();
    await waitFor(() => expect(texts()).toEqual(["Alpha", "Bravo"]));
  });

  it("adds a note at once, and takes one out", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Notes", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Notes");
    await within(page).findAllByText("Nothing in it yet");
    await user.click(within(page).getByRole("button", { name: "Add a note" }));
    const dialog = screen.getByRole("dialog", { name: "Add a note" });
    await user.type(within(dialog).getByLabelText("Note"), "Look at the hedge line");
    await user.click(within(dialog).getByRole("button", { name: "Add the note" }));
    expect(await within(page).findByText("Look at the hedge line")).toBeInTheDocument();
    await waitFor(() => expect(fake.store.get(id)?.items).toHaveLength(1));
    // Taking it out shows at once, with "Undo", and sends nothing yet. Focus goes to the list's heading.
    await user.click(within(page).getByRole("button", { name: "Take “Look at the hedge line” out" }));
    await waitFor(() => expect(within(page).queryByText("Look at the hedge line")).toBeNull());
    expect(within(page).getByRole("heading", { name: "In this notebook" })).toHaveFocus();
    expect(await screen.findByText("Took “Look at the hedge line” out.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Undo" }));
    expect(await within(page).findByText("Look at the hedge line")).toBeInTheDocument();
    expect(fake.store.get(id)?.items).toHaveLength(1);
    expect(api.calls.some((call) => call.method === "DELETE")).toBe(false);

    // Leaving the page sends it.
    await user.click(within(page).getByRole("button", { name: "Take “Look at the hedge line” out" }));
    await waitFor(() => expect(within(page).queryByText("Look at the hedge line")).toBeNull());
    act(() => {
      window.dispatchEvent(new Event("pagehide"));
    });
    await waitFor(() => expect(fake.store.get(id)?.items).toHaveLength(0));
  });

  it("moves focus to the next item's handle after taking one out", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Two", owner: ADA }, [
      { kind: "note", note: "Alpha" },
      { kind: "note", note: "Bravo" },
    ]);
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Two");
    await user.click(await within(page).findByRole("button", { name: "Take “Alpha” out" }));
    await waitFor(() =>
      expect(within(page).getByRole("button", { name: /^Move “Bravo”, place 1 of 1/ })).toHaveFocus(),
    );
  });

  it("shows an item it may not show as its kind and the line saying why, and nothing the member wrote", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Withdrawn", owner: ADA });
    fake.store.get(id)?.items.push({
      id: 998,
      kind: "finding",
      position: 0,
      title: "The ring ditch by the barn",
      note: "Under **the plough** since 1950",
      unavailable: "withdrawn",
      added_by: MARY,
      created_at: "2026-11-10T10:00:00Z",
    });
    renderShell(`/i/${id}`);
    const page = await panel("Withdrawn");
    expect(await within(page).findByText("Its finder has withdrawn this finding.")).toBeInTheDocument();
    expect(within(page).queryByText(/ring ditch/)).toBeNull();
    expect(within(page).queryByText(/plough/)).toBeNull();
    expect(within(page).queryByText(/Added by/)).toBeNull();
    expect(within(page).queryByRole("button", { name: /^Edit “/ })).toBeNull();
    expect(within(page).getByRole("button", { name: "Take “Finding no longer shown” out" })).toBeInTheDocument();
  });

  it("names each reference's link by its title, so two on one site differ", async () => {
    const id = fake.seed({ title: "Reading", owner: GUS, visibility: "public" }, [
      { kind: "reference", title: "Barrows", reference: { url: "https://example.org/a", citation: null } },
      { kind: "reference", title: "Ditches", reference: { url: "https://example.org/b", citation: null } },
    ]);
    renderShell(`/i/${id}`);
    const page = await panel("Reading");
    expect(await within(page).findByRole("link", { name: /^Barrows, at example\.org/ })).toHaveAttribute(
      "href",
      "https://example.org/a",
    );
    expect(within(page).getByRole("link", { name: /^Ditches, at example\.org/ })).toBeInTheDocument();
  });

  it("never names an item still being added as the one a moved item follows", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Busy", owner: ADA }, [
      { kind: "note", note: "Alpha" },
      { kind: "note", note: "Bravo" },
    ]);
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Busy");
    await within(page).findByText("Alpha");
    held = /\/items$/;
    await user.click(within(page).getByRole("button", { name: "Add a note" }));
    const dialog = screen.getByRole("dialog", { name: "Add a note" });
    await user.type(within(dialog).getByLabelText("Note"), "Charlie");
    await user.click(within(dialog).getByRole("button", { name: "Add the note" }));
    // The dialog waits for the answer. Closing it leaves the note on its way.
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await within(page).findByText("Charlie");
    held = null;
    // Alpha to the end, after Charlie, which the server hasn't got yet: it follows Bravo.
    const handle = within(page).getByRole("button", { name: /^Move “Alpha”, place 1 of 3/ });
    handle.focus();
    await user.keyboard("{End}");
    const bravo = fake.store.get(id)?.items.find((item) => item.note === "Bravo")?.id;
    await waitFor(() => expect(api.calls.find((call) => call.path.endsWith("/move"))?.body).toEqual({ after: bravo }));
    expect(screen.queryByText(/The new order couldn't be saved/)).toBeNull();
  });

  it("explains that inviting needs it public or unlisted, and offers nothing the server would refuse", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Mine alone", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Mine alone");
    expect(await within(page).findByText(/A private investigation has one member, you/)).toBeInTheDocument();
    expect(within(page).queryByLabelText("Invite someone by their handle")).toBeNull();
    expect(within(page).queryByRole("button", { name: "Make it private" })).toBeNull();

    await user.click(within(page).getByRole("button", { name: "Publish it" }));
    const dialog = screen.getByRole("dialog", { name: "Publish this investigation?" });
    expect(dialog).toHaveTextContent("lists it for everyone");
    await user.click(within(dialog).getByRole("button", { name: "Publish it" }));
    await waitFor(() => expect(fake.store.get(id)?.visibility).toBe("public"));

    await user.type(await within(page).findByLabelText("Invite someone by their handle"), "@KeenLynchet7");
    await user.click(within(page).getByRole("button", { name: "Invite" }));
    expect(await within(page).findByText(/invited, hasn't accepted yet/)).toBeInTheDocument();
    // An invitation waiting means it can't go back to private.
    expect(within(page).queryByRole("button", { name: "Make it private" })).toBeNull();

    await user.type(within(page).getByLabelText("Invite someone by their handle"), "Nobody99");
    await user.click(within(page).getByRole("button", { name: "Invite" }));
    expect(await within(page).findByText("Nobody has that handle. Check it on their profile.")).toBeInTheDocument();
  });

  it("offers no way to make it private until the members are known", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Shared out", owner: ADA, visibility: "public" });
    fake.invite(id, MARY, "editor", true);
    held = /\/members$/;
    renderShell(`/i/${id}`);
    const page = await panel("Shared out");
    expect(await within(page).findByRole("button", { name: "Make it unlisted" })).toBeInTheDocument();
    expect(within(page).queryByRole("button", { name: "Make it private" })).toBeNull();
  });

  it("says, before publishing one with no area, that it won't be found by place, and offers the map's view", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Nowhere yet", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    await mapReady();
    act(() => useViewAreaStore.getState().setArea([-1.9, 51.4, -1.8, 51.45], 14));
    const page = await panel("Nowhere yet");
    await user.click(await within(page).findByRole("button", { name: "Publish it" }));
    const dialog = screen.getByRole("dialog", { name: "Publish this investigation?" });
    expect(dialog).toHaveTextContent("It has no area yet");
    await user.click(within(dialog).getByRole("button", { name: "Use the map's view as its area" }));
    await waitFor(() => expect(fake.store.get(id)?.area).not.toBeNull());
    expect(screen.getByRole("dialog", { name: "Publish this investigation?" })).not.toHaveTextContent(
      "It has no area yet",
    );
  });

  it("asks before deleting, and before a member leaves", async () => {
    signIn(MARY);
    const id = fake.seed({ title: "Shared", owner: GUS, visibility: "public" });
    fake.invite(id, MARY, "viewer", true);
    const user = userEvent.setup();
    renderShell(`/i/${id}`, <Address />);
    const page = await panel("Shared");
    expect(within(page).queryByRole("button", { name: "Delete this investigation" })).toBeNull();
    await user.click(await within(page).findByRole("button", { name: "Leave this investigation" }));
    const dialog = screen.getByRole("dialog", { name: "Leave this investigation?" });
    expect(fake.store.get(id)?.members).toHaveLength(2);
    await user.click(within(dialog).getByRole("button", { name: "Leave" }));
    await waitFor(() => expect(fake.store.get(id)?.members).toHaveLength(1));
    await waitFor(() => expect(screen.getByTestId("address")).toHaveTextContent("/investigations"));
  });

  it("offers Report to anyone but its owner, and names it by its public id", async () => {
    const reported = vi.fn();
    api.on("POST /reports", (call) => {
      reported(call.body);
      return json({ id: 1, created_at: "2026-11-11T10:00:00Z" }, 201);
    });
    signIn(MARY);
    const id = fake.seed({ title: "Someone else's", owner: GUS, visibility: "public" });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Someone else's");
    await user.click(await within(page).findByRole("button", { name: "Report this investigation" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Report this investigation" }));
    await user.click(dialog.getByRole("radio", { name: /Spam/ }));
    await user.click(dialog.getByRole("button", { name: "Send report" }));
    await waitFor(() =>
      expect(reported).toHaveBeenCalledWith({ target_kind: "investigation", target_id: id, reason: "spam" }),
    );
  });

  it("offers its owner no Report", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Mine", owner: ADA, visibility: "public" });
    renderShell(`/i/${id}`);
    const page = await panel("Mine");
    await within(page).findByText(/started/);
    expect(within(page).queryByRole("button", { name: "Report this investigation" })).toBeNull();
  });

  it("says when there's no such investigation", async () => {
    renderShell("/i/nothing-here");
    const page = await panel("Investigation");
    expect(await within(page).findByText("There's no investigation at this address")).toBeInTheDocument();
  });
});

describe("adding from elsewhere", () => {
  it("offers the investigations this person may add to, and a new one", async () => {
    signIn(ADA);
    const own = fake.seed({ title: "Mine", owner: ADA });
    const edited = fake.seed({ title: "Gus's, as an editor", owner: GUS, visibility: "public" });
    fake.invite(edited, ADA, "editor", true);
    const read = fake.seed({ title: "Gus's, as a reader", owner: GUS, visibility: "public" });
    fake.invite(read, ADA, "viewer", true);
    api.on("GET /records/101", () =>
      json({
        ...itemRecord(),
        external_id: "1",
        summary: null,
        monument_types: [],
        periods: [],
        geometry: null,
        source_updated_at: null,
        ingested_at: "2026-11-10T00:00:00Z",
      }),
    );
    api.on("GET /records/101/findings", () => json({ items: [], next_cursor: null }));
    const user = userEvent.setup();
    renderShell("/r/101");
    const page = await panel("West Kennet Avenue");
    await user.click(await within(page).findByRole("button", { name: "Add to an investigation" }));
    const dialog = await screen.findByRole("dialog", { name: "Add to an investigation" });
    expect(await within(dialog).findByRole("radio", { name: /Gus's, as an editor/ })).toBeInTheDocument();
    expect(within(dialog).getByRole("radio", { name: /^Mine/ })).toBeInTheDocument();
    expect(within(dialog).queryByRole("radio", { name: /as a reader/ })).toBeNull();

    await user.click(within(dialog).getByRole("radio", { name: "A new investigation" }));
    await user.type(within(dialog).getByLabelText("Its title"), "Avenues");
    await user.click(within(dialog).getByRole("button", { name: "Start it and add" }));
    expect(await screen.findByText("Added to “Avenues”.")).toBeInTheDocument();
    const created = [...fake.store.values()].find((stored) => stored.title === "Avenues");
    expect(created?.items.map((item) => item.kind)).toEqual(["record"]);
    expect(fake.store.get(own)?.items).toHaveLength(0);
  });

  it("adds to the one it started when only adding failed, rather than start a second", async () => {
    signIn(ADA);
    api.on("GET /records/101", () =>
      json({
        ...itemRecord(),
        external_id: "1",
        summary: null,
        monument_types: [],
        periods: [],
        geometry: null,
        source_updated_at: null,
        ingested_at: "2026-11-10T00:00:00Z",
      }),
    );
    api.on("GET /records/101/findings", () => json({ items: [], next_cursor: null }));
    const user = userEvent.setup();
    renderShell("/r/101");
    const page = await panel("West Kennet Avenue");
    await user.click(await within(page).findByRole("button", { name: "Add to an investigation" }));
    const dialog = await screen.findByRole("dialog", { name: "Add to an investigation" });
    await user.click(await within(dialog).findByRole("radio", { name: "A new investigation" }));
    await user.type(within(dialog).getByLabelText("Its title"), "Avenues");
    fake.failNext("POST", /\/items$/);
    await user.click(within(dialog).getByRole("button", { name: "Start it and add" }));
    expect(await within(dialog).findByRole("radio", { name: /^Avenues/ })).toBeChecked();
    await user.click(within(dialog).getByRole("button", { name: "Add it" }));
    expect(await screen.findByText("Added to “Avenues”.")).toBeInTheDocument();
    const started = [...fake.store.values()].filter((stored) => stored.title === "Avenues");
    expect(started).toHaveLength(1);
    expect(started[0]?.items).toHaveLength(1);
  });
});

describe("a save the server refuses", () => {
  const REFUSED = {
    status: 422,
    body: { error: { code: "validation_error", message: "The notes are too long to keep." } },
  };

  it("keeps the edit dialog open with what was typed and the server's reason", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA, notes: "Start at the bank." });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await user.click(await within(page).findByRole("button", { name: "Edit the title, summary and notes" }));
    const dialog = screen.getByRole("dialog", { name: "Edit the investigation" });
    const notes = within(dialog).getByLabelText(/^Notes/);
    await user.clear(notes);
    await user.type(notes, "Walk the whole of the east side.");
    fake.failNext("PATCH", /\/investigations\/[^/]+$/, REFUSED);
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("The notes are too long to keep.");
    expect(screen.getByRole("dialog", { name: "Edit the investigation" })).toBeInTheDocument();
    expect(within(dialog).getByLabelText(/^Notes/)).toHaveValue("Walk the whole of the east side.");
    // Asked again, it saves and closes.
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Edit the investigation" })).toBeNull());
    expect(fake.store.get(id)?.notes).toBe("Walk the whole of the east side.");
  });

  it("keeps the new note's dialog open with the note and the server's reason, and saves it once", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await within(page).findAllByText("Nothing in it yet");
    await user.click(within(page).getByRole("button", { name: "Add a note" }));
    const dialog = screen.getByRole("dialog", { name: "Add a note" });
    await user.type(within(dialog).getByLabelText("Note"), "Look at the hedge line");
    held = /\/items$/;
    await user.click(within(dialog).getByRole("button", { name: "Add the note" }));
    // While the save is out the button says so, and a second press sends nothing more.
    const busy = within(dialog).getByRole("button", { name: "Adding…" });
    await user.click(busy);
    const posts = harness
      .fetchMock()
      .mock.calls.filter(
        ([input, init]) => String(input).endsWith(`/investigations/${id}/items`) && init?.method === "POST",
      );
    expect(posts).toHaveLength(1);
    held = null;
    fake.failNext("POST", /\/items$/, REFUSED);
    await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
    await user.click(within(page).getByRole("button", { name: "Add a note" }));
    const again = screen.getByRole("dialog", { name: "Add a note" });
    await user.type(within(again).getByLabelText("Note"), "Look at the hedge line");
    await user.click(within(again).getByRole("button", { name: "Add the note" }));
    expect(await within(again).findByRole("alert")).toHaveTextContent("The notes are too long to keep.");
    expect(within(again).getByLabelText("Note")).toHaveValue("Look at the hedge line");
    // The refusal isn't about what the note says, so the note isn't marked as wrong.
    expect(within(again).getByLabelText("Note")).not.toHaveAttribute("aria-invalid");
  });

  it("keeps a reference's dialog open with what was typed and the server's reason", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await within(page).findAllByText("Nothing in it yet");
    await user.click(within(page).getByRole("button", { name: "Add a reference" }));
    const dialog = screen.getByRole("dialog", { name: "Add a reference" });
    await user.type(within(dialog).getByLabelText("Title"), "Wiltshire barrows");
    fake.failNext("POST", /\/items$/, REFUSED);
    await user.click(within(dialog).getByRole("button", { name: "Add the reference" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("The notes are too long to keep.");
    expect(within(dialog).getByLabelText("Title")).toHaveValue("Wiltshire barrows");
  });

  it("keeps an item's edit dialog open with what was typed and the server's reason", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA }, [{ kind: "note", note: "Alpha" }]);
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await user.click(await within(page).findByRole("button", { name: "Edit “Alpha”" }));
    const dialog = screen.getByRole("dialog", { name: "Edit this note" });
    const note = within(dialog).getByLabelText("Note");
    await user.clear(note);
    await user.type(note, "Alpha, and the ditch beyond");
    fake.failNext("PATCH", /\/items\/\d+$/, REFUSED);
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    expect(await within(dialog).findByRole("alert")).toHaveTextContent("The notes are too long to keep.");
    expect(within(dialog).getByLabelText("Note")).toHaveValue("Alpha, and the ditch beyond");
    // The page shows what the server holds, not the refused change.
    expect(within(page).getByText("Alpha")).toBeInTheDocument();
  });
});

describe("a save answered after its dialog was closed", () => {
  /** Holds requests matching `method` and `pattern` until the returned function lets them through. */
  function hold(method: string, pattern: RegExp): () => void {
    let release: () => void = () => {};
    const gate = new Promise<void>((resolve) => {
      release = resolve;
    });
    const inner = harness.fetchMock().getMockImplementation();
    harness.fetchMock().mockImplementation(async (input: unknown, init?: RequestInit) => {
      const path = new URL(String(input), "http://localhost").pathname;
      if ((init?.method ?? "GET") === method && pattern.test(path)) await gate;
      return inner?.(input, init);
    });
    return release;
  }

  /** Lets the late answer arrive and anything it set off run. */
  async function settle(): Promise<void> {
    await act(() => new Promise((resolve) => setTimeout(resolve, 50)));
  }

  it("leaves a reference dialog opened since alone when a cancelled note is saved", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await within(page).findAllByText("Nothing in it yet");
    const release = hold("POST", /\/items$/);
    await user.click(within(page).getByRole("button", { name: "Add a note" }));
    const note = screen.getByRole("dialog", { name: "Add a note" });
    await user.type(within(note).getByLabelText("Note"), "First");
    await user.click(within(note).getByRole("button", { name: "Add the note" }));
    await user.click(within(note).getByRole("button", { name: "Cancel" }));
    await user.click(within(page).getByRole("button", { name: "Add a reference" }));
    const reference = screen.getByRole("dialog", { name: "Add a reference" });
    await user.type(within(reference).getByLabelText("Title"), "Half typed");
    release();
    await waitFor(() => expect(fake.store.get(id)?.items).toHaveLength(1));
    await settle();
    expect(within(screen.getByRole("dialog", { name: "Add a reference" })).getByLabelText("Title")).toHaveValue(
      "Half typed",
    );
  });

  it("leaves another item's edit dialog alone when a cancelled item edit is saved", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA }, [
      { kind: "note", note: "Alpha" },
      { kind: "note", note: "Bravo" },
    ]);
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    const release = hold("PATCH", /\/items\/\d+$/);
    await user.click(await within(page).findByRole("button", { name: "Edit “Alpha”" }));
    const alpha = screen.getByRole("dialog", { name: "Edit this note" });
    await user.type(within(alpha).getByLabelText("Note"), " more");
    await user.click(within(alpha).getByRole("button", { name: "Save changes" }));
    await user.click(within(alpha).getByRole("button", { name: "Cancel" }));
    await user.click(await within(page).findByRole("button", { name: "Edit “Bravo”" }));
    const bravo = screen.getByRole("dialog", { name: "Edit this note" });
    await user.type(within(bravo).getByLabelText("Note"), " typed");
    release();
    await waitFor(() => expect(fake.store.get(id)?.items.map((item) => item.note)).toContain("Alpha more"));
    await settle();
    expect(within(screen.getByRole("dialog", { name: "Edit this note" })).getByLabelText("Note")).toHaveValue(
      "Bravo typed",
    );
  });

  it("leaves the edit dialog opened again alone when one closed by Escape is saved", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA, notes: "Start" });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    const release = hold("PATCH", /\/investigations\/[^/]+$/);
    const edit = async () =>
      user.click(await within(page).findByRole("button", { name: "Edit the title, summary and notes" }));
    await edit();
    const first = screen.getByRole("dialog", { name: "Edit the investigation" });
    await user.type(within(first).getByLabelText(/^Notes/), " more");
    await user.click(within(first).getByRole("button", { name: "Save changes" }));
    await user.keyboard("{Escape}");
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Edit the investigation" })).toBeNull());
    await edit();
    const again = screen.getByRole("dialog", { name: "Edit the investigation" });
    await user.type(within(again).getByLabelText(/^Summary/), "typed");
    release();
    await waitFor(() => expect(fake.store.get(id)?.notes).toBe("Start more"));
    await settle();
    expect(
      within(screen.getByRole("dialog", { name: "Edit the investigation" })).getByLabelText(/^Summary/),
    ).toHaveValue("typed");
  });
});

describe("a refusal followed by a problem of the dialog's own", () => {
  const REFUSED = {
    status: 422,
    body: { error: { code: "validation_error", message: "The notes are too long to keep." } },
  };

  it("says only that the note is empty, once the refused note is emptied", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await within(page).findAllByText("Nothing in it yet");
    await user.click(within(page).getByRole("button", { name: "Add a note" }));
    const dialog = screen.getByRole("dialog", { name: "Add a note" });
    await user.type(within(dialog).getByLabelText("Note"), "Look at the hedge line");
    fake.failNext("POST", /\/items$/, REFUSED);
    await user.click(within(dialog).getByRole("button", { name: "Add the note" }));
    await within(dialog).findByText("The notes are too long to keep.");
    await user.clear(within(dialog).getByLabelText("Note"));
    await user.click(within(dialog).getByRole("button", { name: "Add the note" }));
    expect(
      within(dialog)
        .getAllByRole("alert")
        .map((alert) => alert.textContent),
    ).toEqual(["Write the note first."]);
  });

  it("says only that it needs a title, once the refused edit's title is emptied", async () => {
    signIn(ADA);
    const id = fake.seed({ title: "Kept", owner: ADA, notes: "Start at the bank." });
    const user = userEvent.setup();
    renderShell(`/i/${id}`);
    const page = await panel("Kept");
    await user.click(await within(page).findByRole("button", { name: "Edit the title, summary and notes" }));
    const dialog = screen.getByRole("dialog", { name: "Edit the investigation" });
    await user.type(within(dialog).getByLabelText(/^Notes/), " More.");
    fake.failNext("PATCH", /\/investigations\/[^/]+$/, REFUSED);
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    await within(dialog).findByText("The notes are too long to keep.");
    await user.clear(within(dialog).getByLabelText("Title"));
    await user.click(within(dialog).getByRole("button", { name: "Save changes" }));
    expect(
      within(dialog)
        .getAllByRole("alert")
        .map((alert) => alert.textContent),
    ).toEqual(["It needs a title."]);
  });
});

describe("a move to another record already loaded", () => {
  function serveRecord(id: number, name: string): void {
    const record = {
      ...itemRecord(),
      id,
      name,
      external_id: String(id),
      summary: null,
      monument_types: [],
      periods: [],
      geometry: null,
      source_updated_at: null,
      ingested_at: "2026-11-10T00:00:00Z",
    };
    api.on(`GET /records/${id}`, () => json(record));
    api.on(`GET /records/${id}/findings`, () => json({ items: [], next_cursor: null }));
  }

  it("closes the chooser begun on one record, which would have stayed open over the other's page", async () => {
    signIn(ADA);
    const mine = fake.seed({ title: "Mine", owner: ADA });
    serveRecord(101, "West Kennet Avenue");
    serveRecord(102, "Beckhampton Avenue");
    const user = userEvent.setup();
    renderShell("/r/102", <Navigator />);
    await panel("Beckhampton Avenue");
    await go("/r/101");
    const page = await panel("West Kennet Avenue");
    await user.click(await within(page).findByRole("button", { name: "Add to an investigation" }));
    const dialog = await screen.findByRole("dialog", { name: "Add to an investigation" });
    await within(dialog).findByRole("radio", { name: /^Mine/ });
    // Back to the other record, which the cache still holds, so its page is drawn at once.
    await go(-1);
    await panel("Beckhampton Avenue");
    expect(screen.queryByRole("dialog", { name: "Add to an investigation" })).toBeNull();
    expect(fake.store.get(mine)?.items).toEqual([]);
  });
});

describe("a move to another notebook already loaded", () => {
  it("closes the edit dialog, so nothing typed for one notebook is saved to the other", async () => {
    signIn(ADA);
    const alpha = fake.seed({ title: "Alpha book", owner: ADA, notes: "A notes" });
    const bravo = fake.seed({ title: "Bravo book", owner: ADA, notes: "B notes" });
    const user = userEvent.setup();
    renderShell(`/i/${bravo}`, <Navigator />);
    await panel("Bravo book");
    await go(`/i/${alpha}`);
    const page = await panel("Alpha book");
    await user.click(await within(page).findByRole("button", { name: "Edit the title, summary and notes" }));
    const dialog = screen.getByRole("dialog", { name: "Edit the investigation" });
    await user.clear(within(dialog).getByLabelText("Title"));
    await user.type(within(dialog).getByLabelText("Title"), "Typed for Alpha");
    // Back to Bravo, which the cache still holds, so its page is drawn at once.
    await go(-1);
    await panel("Bravo book");
    // With the dialog gone there is no Save to press, so nothing typed for Alpha can reach Bravo.
    expect(screen.queryByRole("dialog", { name: "Edit the investigation" })).toBeNull();
  });
});
