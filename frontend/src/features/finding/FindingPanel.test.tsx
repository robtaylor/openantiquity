import { act, render, screen, waitFor, within } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { useLocation } from "react-router";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../../api/client.js";
import { useMapStore } from "../../map/store.js";
import { type ApiRoutes, apiError, routeApi } from "../../test/apiRoutes.js";
import { openEvidenceForm } from "../../test/evidenceForm.js";
import { FakeMap } from "../../test/fakeMapLibre.js";
import { fakeUploads } from "../../test/fakeUpload.js";
import {
  commentFixture,
  EXPERT,
  evidenceFixture,
  FINDER,
  FINDER_ACTIONS,
  finderView,
  heldFixture,
  MODERATOR_ACTIONS,
  OTHER,
  observationFixture,
  pageFixture,
  revealFixture,
  seenFixture,
  squareFixture,
  suggestionFixture,
  suggestionsFixture,
} from "../../test/fixtures/findingPage.js";
import { meFixture } from "../../test/fixtures/me.js";
import { metaFixture } from "../../test/fixtures/meta.js";
import { AVENUE_RECORD } from "../../test/fixtures/records.js";
import {
  go,
  json,
  mapReady,
  metaResponse,
  Navigator,
  renderShell,
  setUpShellTests,
  signedOutResponse,
} from "../../test/shellHarness.js";
import { FeatureIcon } from "../../ui/featureIcons.js";
import type { Me } from "../account/api.js";
import { useAccountUi } from "../account/requireAccount.js";
import { DRAFTS_STORAGE_KEY, resetDraftsForTests } from "../drafts/store.js";
import { useSelectedFinding } from "../findings/selection.js";
import { useSavedDrafts } from "../mark/findingDrafts.js";
import { recordPath } from "../records/paths.js";
import { stepRule } from "./describe.js";
import { useSavedAnswers } from "./secondLook/answerDrafts.js";
import { findingStepPath } from "./stepLink.js";
import type { FindingDetail, Observation } from "./types.js";

vi.mock("maplibre-gl", async () => {
  const fake = await import("../../test/fakeMapLibre.js");
  return { Map: fake.FakeMap };
});

const harness = setUpShellTests();

const MEMBER = meFixture({ handle: "KeenLynchet7", display_name: "Mary Anning" });
const THE_FINDER = meFixture({ handle: FINDER.handle, display_name: FINDER.display_name });

beforeEach(() => {
  useSelectedFinding.getState().clear();
  useSavedAnswers.getState().clear();
  useAccountUi.setState({ sheet: null, waiting: [] });
  localStorage.clear();
  resetDraftsForTests();
});

/** The finding's page served for `finding`, with an empty discussion and no suggestions, as `me`. */
function serve(finding: FindingDetail, me: Me | null = MEMBER): ApiRoutes {
  const path = `/findings/${finding.public_id}`;
  return routeApi(harness.fetchMock(), {
    "GET /auth/me": () => (me ? json(me) : signedOutResponse()),
    [`GET ${path}`]: () => json(finding),
    [`GET ${path}/comments`]: () => json({ items: [], next_cursor: null }),
    [`GET ${path}/suggested-records`]: () => json(suggestionsFixture([])),
    [`GET ${path}/observations`]: () => json({ items: [observationFixture()], next_cursor: null }),
  });
}

/** Shows the address with its query, where a link to a step names the step. Pass it to `renderShell`. */
function Address() {
  const location = useLocation();
  return <output data-testid="address">{`${location.pathname}${location.search}`}</output>;
}

const address = () => screen.getByTestId("address").textContent;

async function open(finding: FindingDetail, me: Me | null = MEMBER, routes = serve(finding, me)) {
  renderShell(`/f/${finding.public_id}`);
  await mapReady();
  const panel = await screen.findByRole("complementary", { name: finding.title });
  return { panel: within(panel), routes };
}

describe("a finding's head", () => {
  it("shows the step, the meter, who found it and when, what it is and where, and marks it on the map", async () => {
    const { panel } = await open(seenFixture());
    const badges = document.querySelector(".fc-finding__badges") as HTMLElement;
    expect(within(badges).getByText("Seen by others")).toBeInTheDocument();
    expect(panel.getByRole("meter", { name: "Confidence" })).toHaveAttribute("aria-valuenow", "36");
    // Each step of the ladder is named, not numbered, with this one's marked.
    const ladder = panel.getByRole("list", { name: "The ladder" });
    expect(
      within(ladder)
        .getAllByRole("listitem")
        .map((step) => step.textContent),
    ).toEqual(["Spotted", "Seen by others", "Corroborated", "Probable", "Checked on the ground", "On record"]);
    expect(within(ladder).getByText("Seen by others")).toHaveAttribute("aria-current", "step");
    expect(panel.queryByText("30")).toBeNull();
    expect(panel.getByText(/Found by/)).toHaveTextContent("Found by Ada Lovelace on 1 November 2026");
    expect(panel.getByText("Round barrow or mound")).toBeInTheDocument();
    expect(panel.getByText("SU 1025 6996")).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "See it as the finder did" })).toBeInTheDocument();
    expect(useSelectedFinding.getState().selected).toMatchObject({ publicId: "f-ring", square: null });
  });

  it("names the nearest place, from the position this viewer is shown", async () => {
    const finding = seenFixture();
    const routes = serve(finding);
    routes.on("GET /geo/point", () =>
      json({
        grid_ref: "SU 1025 6996",
        nation: "england",
        elevation: 160,
        elevation_status: "ready",
        place: { name: "Avebury", kind: "village", distance_m: 640, source: null },
      }),
    );
    const { panel } = await open(finding, MEMBER, routes);
    expect(await panel.findByText("Avebury, 640 m away")).toBeInTheDocument();
    const [call] = routes.callsTo("GET /geo/point");
    expect(call?.url.searchParams.get("lon")).toBe(String(finding.location.lon));
  });

  it("names the place near a square without a distance, which would look more exact than the square", async () => {
    const finding = squareFixture();
    const routes = serve(finding, null);
    routes.on("GET /geo/point", () =>
      json({
        grid_ref: "SU 10 69",
        nation: "england",
        elevation: 160,
        elevation_status: "ready",
        place: { name: "Avebury", kind: "village", distance_m: 640, source: null },
      }),
    );
    const { panel } = await open(finding, null, routes);
    expect(await panel.findByText("Avebury")).toBeInTheDocument();
    expect(panel.queryByText(/m away/)).toBeNull();
  });

  it("restores the finder's view: layer, light and zoom", async () => {
    const user = userEvent.setup();
    const { panel } = await open(
      pageFixture({ view_state: { layer: "slope", zoom: 17.5, sun_azimuth: 90, sun_altitude: 30 } }),
    );
    await user.click(panel.getByRole("button", { name: "See it as the finder did" }));
    const state = useMapStore.getState();
    expect(state.mainView).toBe("slope");
    expect(state.sun).toEqual({ azimuth: 90, altitude: 30 });
    expect(state.camera.zoom).toBe(17.5);
  });

  it("shows a signed-out visitor a protected finding's square, says why, and offers sign-in", async () => {
    const { panel } = await open(squareFixture(), null);
    expect(panel.getByText("SU 10 69")).toBeInTheDocument();
    expect(panel.getByText(/not the place itself/)).toHaveTextContent(/Sign in to see it\./);
    expect(panel.queryByRole("button", { name: "See it as the finder did" })).toBeNull();
    expect(panel.queryByRole("group", { name: "Can you see it?" })).toBeNull();
    expect(useSelectedFinding.getState().selected?.square).not.toBeNull();
    await userEvent.setup().click(panel.getByRole("button", { name: "Sign in" }));
    expect(useAccountUi.getState().sheet).toBe("signin");
  });

  it("tells a signed-out visitor shown a protected finding's square that only those who see the place can help", async () => {
    const { panel } = await open(squareFixture(), null);
    expect(panel.getByText("Only people who can see the exact place can help with these.")).toBeInTheDocument();
  });

  it.each([
    ["known", null, /Matches a known record/, /existing heritage record/],
    ["disputed", null, /Disputed/, /disagree/],
    ["ruled_out", "natural", /Explained/, /most likely a natural feature/],
    ["withdrawn", null, /Withdrawn/, /took it back/],
  ])("says why a %s finding isn't open", async (state, reason, label, why) => {
    const base = pageFixture();
    const finding = pageFixture({ assessment: { ...base.assessment, state: state as "open", state_reason: reason } });
    const { panel } = await open(finding);
    const block = panel.getByText(why).closest(".fc-finding__state") as HTMLElement;
    expect(within(block).getByText(label)).toBeInTheDocument();
  });
});

describe("what would move it up", () => {
  it("renders the server's steps with a button that opens the right form", async () => {
    const user = userEvent.setup();
    const { panel } = await open(seenFixture());
    expect(panel.getByText("To reach Corroborated:")).toBeInTheDocument();
    expect(panel.getByText(/It needs two more kinds of evidence/)).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Add old map" }));
    expect(await panel.findByRole("form", { name: "Add old map" })).toBeInTheDocument();
    expect(panel.getByLabelText("Which map")).toBeInTheDocument();
  });

  it("offers the finder a link to share where others' eyes are needed", async () => {
    const { panel } = await open(finderView(), THE_FINDER);
    expect(panel.getByText("Two more people need to say they can see it.")).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Copy a link to ask others" })).toBeInTheDocument();
    expect(panel.queryByRole("group", { name: "Can you see it?" })).toBeNull();
    expect(panel.getByRole("heading", { name: "Your finding" })).toBeInTheDocument();
  });

  it("says when a finding is on record and nothing more is needed", async () => {
    const base = pageFixture();
    const { panel } = await open(
      pageFixture({
        assessment: { ...base.assessment, tier: "confirmed", next_tier: null, next_steps: [], score: 100 },
      }),
    );
    expect(panel.getByText("It's on record. Nothing more is needed.")).toBeInTheDocument();
  });
});

describe("a second look on the page", () => {
  /** The server holds an answer given alone for its detail, and reveals with the detail, as it does. */
  function twoSteps(routes: ApiRoutes, finding: FindingDetail, after: FindingDetail = finding) {
    routes.on("PUT /findings/f-ring/observation", (call) => {
      const body = call.body as { visible: Observation["visible"] };
      return json({
        revealed: false,
        observation: observationFixture({ user: OTHER, visible: body.visible, feature_class: null, revealed: false }),
      });
    });
    routes.on("POST /findings/f-ring/observation/reveal", (call) => {
      const detail = call.body as Partial<Observation>;
      const answered = observationFixture({ user: OTHER, feature_class: null, ...detail });
      return json(
        revealFixture(answered, finding, {
          finding: { ...after, answers_visible: true, my_observation: answered },
          tier_after: after.tier,
          moved_up: after.tier !== finding.tier,
        }),
      );
    });
  }

  it("shows nothing of other people's answers before this person answers, and asks for none", async () => {
    const { panel, routes } = await open(pageFixture({ answers_visible: false }));
    expect(panel.getByRole("group", { name: "Can you see it?" })).toBeInTheDocument();
    expect(panel.queryByRole("heading", { name: "Second looks" })).toBeNull();
    expect(panel.queryByText(/other people can see it/)).toBeNull();
    expect(routes.callsTo("GET /findings/f-ring/observations")).toHaveLength(0);
    // Detail is offered after the answer, never before.
    expect(panel.queryByText("What do you think it is?")).toBeNull();
    expect(panel.getByText(/counts as soon as you give it/)).toBeInTheDocument();
  });

  it("sends the answer alone with one press, then offers the detail, which goes with the reveal", async () => {
    const user = userEvent.setup();
    const finding = pageFixture();
    const { panel, routes } = await open(finding);
    twoSteps(routes, finding, seenFixture());

    await user.click(panel.getByRole("button", { name: "I can see it" }));
    await waitFor(() => expect(routes.callsTo("PUT /findings/f-ring/observation")).toHaveLength(1));
    expect(routes.callsTo("PUT /findings/f-ring/observation")[0]?.body).toEqual({
      visible: "yes",
      detail_follows: true,
    });
    // The answer is in. Nothing is revealed, and the detail is offered now, not before.
    expect(await panel.findByText(/Your answer is in, and it counts\./)).toHaveTextContent("You can see it.");
    expect(panel.queryByRole("group", { name: "Can you see it?" })).toBeNull();
    expect(panel.queryByText(/other people can see it/)).toBeNull();
    expect(panel.queryByText(/The finder marked it as/)).toBeNull();
    expect(routes.callsTo("GET /findings/f-ring/observations")).toHaveLength(0);
    expect(document.activeElement).toHaveTextContent(/Your answer is in/);

    // The class question starts with nothing chosen, so nothing in it reads like the answer "Not sure".
    const kind = panel.getByRole("radiogroup", { name: "What do you think it is?" });
    expect(within(kind).queryByRole("radio", { checked: true })).toBeNull();
    expect(within(kind).getByRole("radio", { name: "Don't know" })).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "See how it compares" })).toBeEnabled();
    await user.click(panel.getByRole("radio", { name: "Round barrow or mound" }));
    const modern = panel.getByRole("radiogroup", { name: "Could it be modern?" });
    await user.click(within(modern).getByRole("radio", { name: "No" }));
    await user.click(panel.getByRole("button", { name: "Add this and see how it compares" }));

    await waitFor(() => expect(routes.callsTo("POST /findings/f-ring/observation/reveal")).toHaveLength(1));
    expect(routes.callsTo("POST /findings/f-ring/observation/reveal")[0]?.body).toEqual({
      feature_class: "round_barrow",
      not_modern: true,
    });
    expect(routes.callsTo("PUT /findings/f-ring/observation")).toHaveLength(1);
    expect(await panel.findByText(/2 other people can see it and 1 isn't sure\./)).toBeInTheDocument();
    expect(panel.getByText(/The finder marked it as: Round barrow or mound\. So did you\./)).toBeInTheDocument();
    expect(panel.getByText(/Your answer helped\. It has moved up to Seen by others\./)).toBeInTheDocument();
    // The answer is final: only its note can change now.
    expect(panel.queryByRole("group", { name: "Can you see it?" })).toBeNull();
    expect(panel.getByLabelText("Your note")).toBeInTheDocument();
    expect(await panel.findByRole("heading", { name: "Second looks" })).toBeInTheDocument();
  });

  it("reveals with no detail when none is given", async () => {
    const user = userEvent.setup();
    const finding = pageFixture();
    const { panel, routes } = await open(finding);
    twoSteps(routes, finding);
    await user.click(panel.getByRole("button", { name: "I can't see it" }));
    await user.click(await panel.findByRole("button", { name: "See how it compares" }));
    await waitFor(() => expect(routes.callsTo("POST /findings/f-ring/observation/reveal")).toHaveLength(1));
    expect(routes.callsTo("POST /findings/f-ring/observation/reveal")[0]?.body).toEqual({});
    expect(await panel.findByText(/2 other people can see it/)).toBeInTheDocument();
  });

  it("puts focus on the section's heading once the reveal replaces the button pressed for it", async () => {
    const user = userEvent.setup();
    const finding = pageFixture();
    const { panel, routes } = await open(finding);
    twoSteps(routes, finding);
    await user.click(panel.getByRole("button", { name: "I can't see it" }));
    await user.click(await panel.findByRole("button", { name: "See how it compares" }));
    expect(await panel.findByText(/2 other people can see it/)).toBeInTheDocument();
    expect(panel.getByRole("heading", { name: "Your second look" })).toHaveFocus();
  });

  it("shows the reveal when another tab finished the answer first, and says the detail here wasn't kept", async () => {
    const user = userEvent.setup();
    const finding = pageFixture();
    const { panel, routes } = await open(finding);
    twoSteps(routes, finding);
    const finished = observationFixture({ user: OTHER, feature_class: "enclosure" });
    routes.on("POST /findings/f-ring/observation/reveal", (call) =>
      Object.keys(call.body as object).length > 0
        ? apiError(409, "answer_final", "You've already answered.")
        : json(
            revealFixture(finished, finding, {
              finding: { ...finding, answers_visible: true, my_observation: finished },
            }),
          ),
    );
    await user.click(panel.getByRole("button", { name: "I can see it" }));
    await user.click(await panel.findByRole("radio", { name: "Round barrow or mound" }));
    await user.click(panel.getByRole("button", { name: "Add this and see how it compares" }));

    expect(await panel.findByText(/2 other people can see it/)).toBeInTheDocument();
    expect(routes.callsTo("POST /findings/f-ring/observation/reveal").map((call) => call.body)).toEqual([
      { feature_class: "round_barrow" },
      {},
    ]);
    expect(screen.getByText(/already finished in another tab/)).toBeInTheDocument();
    expect(panel.queryByRole("button", { name: /see how it compares/i })).toBeNull();
  });

  it("offers the detail again to someone who left between the steps, and nothing revealed meanwhile", async () => {
    const user = userEvent.setup();
    const finding = heldFixture("unsure", { answers_visible: false });
    const { panel, routes } = await open(finding);
    twoSteps(routes, finding);
    expect(panel.getByText(/Your answer is in/)).toHaveTextContent("You weren't sure.");
    expect(panel.queryByRole("group", { name: "Can you see it?" })).toBeNull();
    expect(panel.getByRole("radiogroup", { name: "What do you think it is?" })).toBeInTheDocument();
    expect(routes.callsTo("GET /findings/f-ring/observations")).toHaveLength(0);
    await user.click(panel.getByRole("button", { name: "See how it compares" }));
    expect(await panel.findByText(/2 other people can see it/)).toBeInTheDocument();
    expect(routes.callsTo("PUT /findings/f-ring/observation")).toHaveLength(0);
  });

  it("takes the answer back, with a toast, when it can't be sent", async () => {
    const user = userEvent.setup();
    const { panel, routes } = await open(pageFixture());
    routes.on("PUT /findings/f-ring/observation", () => apiError(503, "busy", "The server is busy."));
    await user.click(panel.getByRole("button", { name: "Not sure" }));
    expect(await screen.findByText(/Your answer couldn't be sent\. The server is busy\./)).toBeInTheDocument();
    expect(await panel.findByRole("group", { name: "Can you see it?" })).toBeInTheDocument();
    expect(panel.queryByText(/Your answer is in/)).toBeNull();
  });

  it("keeps a signed-out person's answer, and then its detail, as a draft, and asks them to sign in", async () => {
    const user = userEvent.setup();
    const { panel, routes } = await open(pageFixture(), null);
    await user.click(panel.getByRole("button", { name: "Not sure" }));
    const draftOf = () => JSON.parse(localStorage.getItem(DRAFTS_STORAGE_KEY) ?? "{}").drafts?.[0];
    expect(draftOf()).toMatchObject({
      kind: "observation",
      data: { public_id: "f-ring", answer: { visible: "unsure" }, reveal: false },
    });
    // The detail is offered at once, signed out too, and nothing asks for sign-in until they want the comparison.
    expect(useAccountUi.getState().sheet).toBeNull();
    expect(await panel.findByText("Not saved yet")).toBeInTheDocument();
    const natural = panel.getByRole("radiogroup", { name: "Could it be natural?" });
    await user.click(within(natural).getByRole("radio", { name: "No" }));
    await user.click(panel.getByRole("button", { name: "Sign in to see how it compares" }));
    await waitFor(() => expect(useAccountUi.getState().sheet).toBe("signin"));
    expect(routes.callsTo("PUT /findings/f-ring/observation")).toHaveLength(0);
    expect(draftOf()).toMatchObject({
      data: { public_id: "f-ring", answer: { visible: "unsure", not_natural: true }, reveal: true },
    });
    act(() => useAccountUi.getState().close());
    expect(await panel.findByText("Not saved yet")).toBeInTheDocument();
  });

  it("never shows an answer saved before the page opened, which may be someone else's, over what the server sends", async () => {
    const theirs = observationFixture({ user: { ...MEMBER } });
    act(() => useSavedAnswers.getState().record("f-ring", { kind: "revealed", reveal: revealFixture(theirs) }));
    const { panel, routes } = await open(squareFixture(), null);
    expect(panel.queryByRole("region", { name: "Your second look" })).toBeNull();
    expect(panel.getByText("SU 10 69")).toBeInTheDocument();
    expect(panel.queryByText("SU 1025 6996")).toBeNull();
    expect(useSavedAnswers.getState().saved).toEqual({});
    expect(routes.callsTo("GET /findings/f-ring").length).toBeGreaterThan(0);
  });

  it("forgets the exact place and anything saved for the person when they are signed out", async () => {
    const { routes } = await open(pageFixture());
    // The page as the next viewer sees it hasn't arrived: nothing of the last one's may stay meanwhile.
    routes.on("GET /findings/f-ring", () => new Promise<Response>(() => undefined));
    expect(useSelectedFinding.getState().selected).toMatchObject({ publicId: "f-ring", square: null });
    act(() => {
      useSavedAnswers.getState().record("f-ring", { kind: "revealed", reveal: revealFixture(observationFixture()) });
      useSavedDrafts.getState().record("draft-1", pageFixture());
    });
    harness.fetchMock().mockImplementationOnce(async () => signedOutResponse());
    await act(async () => {
      await apiFetch("/findings", { method: "POST", body: {} }).catch(() => undefined);
    });
    expect(useSelectedFinding.getState().selected).toBeNull();
    expect(useSavedAnswers.getState().saved).toEqual({});
    expect(useSavedDrafts.getState().saved).toEqual({});
    expect(await screen.findByText("Loading the finding")).toBeInTheDocument();
  });

  it("reveals an answer saved from a draft while the page is open, and asks for the finding again", async () => {
    const finding = pageFixture();
    const { panel, routes } = await open(finding);
    const answered = observationFixture({ user: { ...MEMBER } });
    const before = routes.callsTo("GET /findings/f-ring").length;
    routes.on("GET /findings/f-ring", () => json(pageFixture({ answers_visible: true, my_observation: answered })));
    act(() =>
      useSavedAnswers.getState().record("f-ring", { kind: "revealed", reveal: revealFixture(answered, finding) }),
    );
    expect(await panel.findByText(/2 other people can see it and 1 isn't sure\./)).toBeInTheDocument();
    await waitFor(() => expect(routes.callsTo("GET /findings/f-ring").length).toBeGreaterThan(before));
    expect(await panel.findByLabelText("Your note")).toBeInTheDocument();
    expect(useSavedAnswers.getState().saved).toEqual({});
  });

  it("offers the detail for an answer saved from a draft before its reveal was asked for", async () => {
    const finding = pageFixture();
    const { panel, routes } = await open(finding);
    routes.on("GET /findings/f-ring", () => json(heldFixture("no")));
    const held = observationFixture({ user: OTHER, visible: "no", revealed: false });
    act(() => useSavedAnswers.getState().record("f-ring", { kind: "held", observation: held }));
    expect(await panel.findByText(/Your answer is in/)).toHaveTextContent("You can't see it.");
    expect(panel.queryByText(/other people/)).toBeNull();
  });

  it("lets an answer's note change, and offers taking it back", async () => {
    const user = userEvent.setup();
    const given = observationFixture({ user: { ...MEMBER }, note: "faint" });
    const finding = pageFixture({ answers_visible: true, my_observation: given });
    const { panel, routes } = await open(finding);
    routes.on("PUT /findings/f-ring/observation", () =>
      json(revealFixture({ ...given, note: "clearer in slope" }, finding, {})),
    );
    const note = panel.getByLabelText("Your note");
    await user.clear(note);
    await user.type(note, "clearer in slope");
    await user.click(panel.getByRole("button", { name: "Save note" }));
    await waitFor(() => expect(routes.callsTo("PUT /findings/f-ring/observation")).toHaveLength(1));
    expect(routes.callsTo("PUT /findings/f-ring/observation")[0]?.body).toEqual({
      visible: "yes",
      feature_class: "round_barrow",
      note: "clearer in slope",
    });
    await user.click(panel.getByRole("button", { name: "Take my answer back" }));
    expect(screen.getByRole("dialog", { name: "Take your answer back?" })).toBeInTheDocument();
  });
});

describe("evidence", () => {
  it("groups evidence by kind with its stance, who added it, its votes and verification", async () => {
    const finding = seenFixture({
      evidence: [
        evidenceFixture({ id: 1 }),
        evidenceFixture({
          id: 2,
          kind: "designation",
          title: "Bowl barrow",
          reference: "1008391",
          url: null,
          contributor: EXPERT,
        }),
      ],
    });
    const { panel } = await open(finding);
    const map = panel.getByRole("heading", { name: /Old map/ }).parentElement as HTMLElement;
    expect(within(map).getByText("OS 6-inch, Wiltshire sheet XXVIII, 1888")).toBeInTheDocument();
    expect(within(map).getByText("Supports it")).toBeInTheDocument();
    expect(within(map).getByText(/Added by Mary Anning/)).toBeInTheDocument();
    expect(within(map).getByText("Endorsed by 1 person.")).toBeInTheDocument();
    expect(panel.getByText(/A piece stops counting while more people dispute it than endorse it/)).toBeInTheDocument();
    const official = panel.getByRole("heading", { name: /Designation/ }).parentElement as HTMLElement;
    expect(within(official).getByText(/Not verified yet/)).toBeInTheDocument();
  });

  it("says why there are no votes on your own evidence, and on evidence about your own finding", async () => {
    // Mary Anning added this one.
    const own = evidenceFixture({
      id: 1,
      contributor: OTHER,
      endorsements: 2,
      disputes: 1,
      actions: {
        vote: { allowed: false, reason: "vote_not_allowed" },
        verify: { allowed: false, reason: "verify_not_allowed" },
      },
    });
    const { panel } = await open(seenFixture({ evidence: [own] }));
    expect(panel.queryByRole("button", { name: "Endorse" })).toBeNull();
    expect(panel.getByText("Others endorse or dispute what you add.")).toBeInTheDocument();
    expect(panel.getByText("Endorsed by 2 people and disputed by 1.")).toBeInTheDocument();
  });

  it("puts an endorsement back, with a toast, when the server refuses it", async () => {
    const user = userEvent.setup();
    const { panel, routes } = await open(seenFixture({ evidence: [evidenceFixture({ id: 1, contributor: EXPERT })] }));
    let answer: (response: Response) => void = () => {};
    routes.on(
      "PUT /evidence/1/vote",
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );
    const endorse = panel.getByRole("button", { name: "Endorse" });
    await user.click(endorse);
    // The vote shows at once. The total is weighted by who voted, so it stays as the server said until it says again.
    await waitFor(() => expect(panel.getByRole("button", { name: "Endorse" })).toHaveAttribute("aria-pressed", "true"));
    expect(panel.getByText("Endorsed by 1 person.")).toBeInTheDocument();
    act(() => answer(apiError(409, "finding_withdrawn", "This finding was withdrawn.")));
    await waitFor(() =>
      expect(panel.getByRole("button", { name: "Endorse" })).toHaveAttribute("aria-pressed", "false"),
    );
    expect(panel.getByText("Endorsed by 1 person.")).toBeInTheDocument();
    expect(await screen.findByText(/Your vote couldn't be saved\. This finding was withdrawn\./)).toBeInTheDocument();
  });

  it("says a stance, an outcome and a credit in the server's words, and by the code when an older server gives none", async () => {
    const user = userEvent.setup();
    const { vocab } = metaFixture;
    const zzz = {
      ...metaFixture,
      vocab: {
        ...vocab,
        stances: [{ id: "supports", label: "Zzz stance" }],
        outcomes: [{ id: "supports", label: "Zzz outcome" }],
        credit_kinds: [{ id: "spotted", label: "zzz credit" }],
      },
    };
    const finding = seenFixture({ evidence: [evidenceFixture({ id: 1 })] });
    const routes = serve(finding);
    routes.on("GET /meta", () => json(zzz));
    const { panel } = await open(finding, MEMBER, routes);
    expect(panel.getByText("Zzz stance")).toBeInTheDocument();
    expect(panel.getByText("zzz credit")).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Add evidence" }));
    await user.click(panel.getByRole("button", { name: "Site visit" }));
    const form = within(await panel.findByRole("form", { name: "Add site visit" }));
    expect(form.getByRole("radio", { name: "Zzz outcome" })).toBeInTheDocument();
  });

  it("says a stance and a credit by the code when an older server gives no words for them", async () => {
    const { stances: _s, outcomes: _o, credit_kinds: _c, ...vocab } = metaFixture.vocab;
    const finding = seenFixture({ evidence: [evidenceFixture({ id: 1 })] });
    const routes = serve(finding);
    routes.on("GET /meta", () => json({ ...metaFixture, vocab }));
    const { panel } = await open(finding, MEMBER, routes);
    expect(panel.queryByText("Supports it")).toBeNull();
    expect(panel.getByText("supports")).toBeInTheDocument();
    expect(panel.getByText("spotted")).toBeInTheDocument();
  });

  it("names an evidence form as its heading does, capitals kept", async () => {
    const user = userEvent.setup();
    const { panel } = await open(seenFixture());
    await user.click(panel.getByRole("button", { name: "Add evidence" }));
    // "LIDAR view" keeps its capitals in both, so a screen reader hears one name and not "lidar".
    const form = await openEvidenceForm(user, panel.getByRole("button", { name: "LIDAR view" }), "Add LIDAR view");
    expect(form.getByRole("button", { name: "Add it" })).toBeInTheDocument();
  });

  it("reminds people of the rules before a site visit is logged, and sends only what that kind needs", async () => {
    const user = userEvent.setup();
    const finding = seenFixture();
    const { panel, routes } = await open(finding);
    routes.on("POST /findings/f-ring/evidence", () =>
      json(
        seenFixture({
          evidence: [evidenceFixture({ id: 9, kind: "field_visit", occurred_on: "2026-11-08", outcome: "supports" })],
        }),
        201,
      ),
    );
    await user.click(panel.getByRole("button", { name: "Add evidence" }));
    // Each kind is explained in words on the page, not in a tooltip that touch and keyboards never see.
    const visit = panel.getByRole("button", { name: "Site visit" });
    expect(visit).toHaveAccessibleDescription(/Notes from someone who has been to look/);
    expect(panel.getByText(/Notes from someone who has been to look/)).toBeVisible();
    // The form's heading takes focus as it opens, so the form is read from its top.
    const form = await openEvidenceForm(user, visit, "Add site visit");
    expect(form.getByRole("note")).toHaveTextContent(/landowner's permission/);
    await user.type(form.getByLabelText("When"), "2026-11-08");
    await user.click(form.getByRole("radio", { name: "Found it" }));
    await user.type(form.getByLabelText("Who did it (optional)"), "Avebury Field Club");
    await user.click(form.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(routes.callsTo("POST /findings/f-ring/evidence")).toHaveLength(1));
    expect(routes.callsTo("POST /findings/f-ring/evidence")[0]?.body).toEqual({
      kind: "field_visit",
      stance: "supports",
      occurred_on: "2026-11-08",
      outcome: "supports",
      organisation: "Avebury Field Club",
    });
    expect(await panel.findByRole("heading", { name: /Site visit/ })).toBeInTheDocument();
  });

  it("uploads a ground photo as soon as it is chosen, adds it as evidence, and says it waits for approval", async () => {
    const user = userEvent.setup();
    const uploads = fakeUploads();
    uploads.respond(() => ({
      status: 201,
      body: {
        id: 77,
        url: "/api/v1/media/77",
        content_type: "image/jpeg",
        bytes: 2048,
        width: 800,
        height: 600,
        approved: false,
        rejected: false,
        hidden: false,
        created_at: "2026-11-11T10:00:00Z",
      },
    }));
    const finding = seenFixture();
    const { panel, routes } = await open(finding);
    routes.on("POST /findings/f-ring/evidence", () =>
      json(
        seenFixture({ evidence: [evidenceFixture({ id: 9, kind: "photo", title: null, url: null, media_id: 77 })] }),
        201,
      ),
    );
    await user.click(panel.getByRole("button", { name: "Add evidence" }));
    const form = await openEvidenceForm(user, panel.getByRole("button", { name: "Ground photo" }), "Add ground photo");
    await user.click(form.getByRole("button", { name: "Add it" }));
    expect(form.getByText("Choose the photo first.")).toBeInTheDocument();
    expect(uploads.calls).toHaveLength(0);

    const tooBig = new File([new Uint8Array(16 * 1024 * 1024)], "huge.jpg", { type: "image/jpeg" });
    await user.upload(form.getByLabelText("The photo"), tooBig);
    expect(form.getByText(/over 15 MB/)).toBeInTheDocument();
    expect(uploads.calls).toHaveLength(0);

    const photo = new File([new Uint8Array(2048)], "barrow.jpg", { type: "image/jpeg" });
    await user.upload(form.getByLabelText("The photo"), photo);
    expect(
      await form.findByText(
        (_text, element) => element?.tagName === "P" && element.textContent?.trim() === "barrow.jpg is uploaded.",
      ),
    ).toBeInTheDocument();
    expect(
      form.getByText(/It's waiting for approval\. Until a moderator, trusted member or archaeologist approves it/),
    ).toBeInTheDocument();
    const [upload] = uploads.calls;
    expect(upload).toMatchObject({ method: "POST", url: "/api/v1/media", body: photo });
    expect(upload?.headers["Content-Type"]).toBe("image/jpeg");
    expect(upload?.headers["X-OpenAntiquity-Client"]).toBe("web");

    await user.type(form.getByLabelText("Note (optional)"), "From the east bank.");
    await user.click(form.getByRole("button", { name: "Add it" }));
    await waitFor(() => expect(routes.callsTo("POST /findings/f-ring/evidence")).toHaveLength(1));
    expect(routes.callsTo("POST /findings/f-ring/evidence")[0]?.body).toEqual({
      kind: "photo",
      stance: "supports",
      note: "From the east bank.",
      media_id: 77,
    });
    const item = await panel.findByRole("img", { name: /Ground photo added by/ });
    expect(item).toHaveAttribute("src", "/api/v1/media/77");
    // Its uploader is told it still waits, and who sees it meanwhile.
    expect(item.closest("figure")).toHaveTextContent(
      /Waiting for approval\. Until a moderator, trusted member or archaeologist/,
    );
  });

  it("opens the form again as it was, with the server's reason, when evidence is refused", async () => {
    const user = userEvent.setup();
    const { panel, routes } = await open(seenFixture());
    routes.on("POST /findings/f-ring/evidence", () =>
      apiError(422, "invalid_evidence", "Say which map, book or paper it is."),
    );
    const form = await openEvidenceForm(user, panel.getByRole("button", { name: "Add old map" }), "Add old map");
    await user.type(form.getByLabelText("Which map"), "OS 1888");
    await user.click(panel.getByRole("button", { name: "Add it" }));
    expect(await screen.findByText(/Your evidence couldn't be added\./)).toBeInTheDocument();
    expect(await panel.findByLabelText("Which map")).toHaveValue("OS 1888");
    expect(panel.getByRole("alert")).toHaveTextContent("Say which map, book or paper it is.");
  });

  it("says what a linked record is, and opens its page here or the source's own in another tab", async () => {
    // The server keeps the record's address on the link when it is made, as here.
    const linked = evidenceFixture({
      id: 9,
      kind: "record_link",
      record_id: AVENUE_RECORD.id,
      title: null,
      url: AVENUE_RECORD.url,
    });
    const finding = seenFixture({ evidence: [linked] });
    const routes = serve(finding);
    routes.on(`GET /records/${AVENUE_RECORD.id}`, () => json(AVENUE_RECORD));
    const { panel } = await open(finding, MEMBER, routes);
    const here = await panel.findByRole("link", { name: "West Kennet Avenue" });
    expect(here).toHaveAttribute("href", recordPath(AVENUE_RECORD.id));
    expect(here).not.toHaveAttribute("target");
    const card = within(here.closest("li") as HTMLElement);
    // What kind of record it is, and what the source says of it, without leaving the finding.
    expect(card.getByText("Designations")).toBeInTheDocument();
    expect(card.getByText("Scheduled monument")).toBeInTheDocument();
    expect(card.getByText(/A double line of standing stones/)).toBeInTheDocument();
    const original = card.getByRole("link", { name: "See the original record (opens in a new tab)" });
    expect(original).toHaveAttribute("href", AVENUE_RECORD.url);
    expect(original).toHaveAttribute("target", "_blank");
    expect(original.getAttribute("rel")).toContain("noopener");
    // The record's own link stands for the address kept on the evidence: one way out, not two.
    expect(card.queryByRole("link", { name: "Open it" })).not.toBeInTheDocument();
    // Its source and licence, as every list of records gives them.
    expect(card.getByText(AVENUE_RECORD.source.name, { exact: false })).toBeInTheDocument();
    expect(card.getByRole("link", { name: AVENUE_RECORD.source.licence_label })).toHaveAttribute(
      "href",
      AVENUE_RECORD.source.licence_url,
    );
  });

  it("asks for a linked record once more after a passing failure, and then names it by its number", async () => {
    const linked = evidenceFixture({ id: 9, kind: "record_link", record_id: AVENUE_RECORD.id, title: null, url: null });
    const finding = seenFixture({ evidence: [linked] });
    const routes = serve(finding);
    routes.on(`GET /records/${AVENUE_RECORD.id}`, () => apiError(503, "unavailable", "The server is busy."));
    const { panel } = await open(finding, MEMBER, routes);
    await waitFor(() => expect(routes.callsTo(`GET /records/${AVENUE_RECORD.id}`)).toHaveLength(2), {
      timeout: 3000,
    });
    await new Promise((resolve) => setTimeout(resolve, 1500));
    expect(routes.callsTo(`GET /records/${AVENUE_RECORD.id}`)).toHaveLength(2);
    expect(panel.getByText(`Record ${AVENUE_RECORD.id}`)).toBeInTheDocument();
  });

  it("offers no original for a linked record whose source gives no page, or an address that isn't a web page", async () => {
    const records = [
      { ...AVENUE_RECORD, id: 201, name: "Tumulus", url: null },
      { ...AVENUE_RECORD, id: 202, name: "Camp", url: "javascript:alert(1)" },
    ];
    const finding = seenFixture({
      evidence: records.map((record, index) =>
        evidenceFixture({ id: 20 + index, kind: "record_link", record_id: record.id, title: null, url: null }),
      ),
    });
    const routes = serve(finding);
    for (const record of records) routes.on(`GET /records/${record.id}`, () => json(record));
    const { panel } = await open(finding, MEMBER, routes);
    expect(await panel.findByRole("link", { name: "Tumulus" })).toHaveAttribute("href", recordPath(201));
    expect(await panel.findByRole("link", { name: "Camp" })).toHaveAttribute("href", recordPath(202));
    expect(panel.queryByRole("link", { name: /See the original record/ })).not.toBeInTheDocument();
  });

  it("links a suggested heritage record, with how it relates", async () => {
    const user = userEvent.setup();
    const finding = seenFixture();
    const routes = serve(finding);
    routes.on("GET /findings/f-ring/suggested-records", () => json(suggestionsFixture([suggestionFixture()])));
    routes.on("POST /findings/f-ring/evidence", () => json(finding, 201));
    const { panel } = await open(finding, MEMBER, routes);
    const card = within(await panel.findByRole("region", { name: "Is it one of these?" }));
    expect(card.getByText(/Scheduled monuments · .* · 48 m away/)).toBeInTheDocument();
    await user.click(card.getByRole("button", { name: /Link Bowl barrow/ }));
    const form = within(await panel.findByRole("form", { name: "Link a heritage record" }));
    expect(form.getByRole("button", { name: /Bowl barrow 600m north/ })).toHaveAttribute("aria-pressed", "true");
    await user.click(form.getByRole("radio", { name: "The same thing" }));
    await user.click(form.getByRole("button", { name: "Link it" }));
    await waitFor(() => expect(routes.callsTo("POST /findings/f-ring/evidence")).toHaveLength(1));
    expect(routes.callsTo("POST /findings/f-ring/evidence")[0]?.body).toEqual({
      kind: "record_link",
      stance: "supports",
      relation: "same_as",
      record_id: 501,
    });
  });

  it("links a record from a source that is only linked by its identifier and address alone", async () => {
    const user = userEvent.setup();
    const finding = seenFixture();
    const routes = serve(finding);
    const linkOnly = { ...metaFixture.sources[0], key: "her-wilts", name: "Wiltshire HER", access: "link" };
    routes.on("GET /meta", () => metaResponse({ ...metaFixture, sources: [...metaFixture.sources, linkOnly] }));
    routes.on("POST /findings/f-ring/evidence", () => json(finding, 201));
    const { panel } = await open(finding, MEMBER, routes);
    const form = await openEvidenceForm(
      user,
      panel.getByRole("button", { name: "Add heritage record" }),
      "Link a heritage record",
    );
    await user.click(form.getByRole("button", { name: "It's a record from somewhere else" }));
    // Only the sources whose records may only be linked are offered, from /meta.
    const where = form.getByLabelText("Where it's from (optional)");
    expect(
      within(where)
        .getAllByRole("option")
        .map((option) => option.textContent),
    ).toEqual(["Not listed", "Wiltshire HER"]);
    await user.selectOptions(where, "her-wilts");
    await user.type(form.getByLabelText("Record identifier"), "MWI4567");
    await user.type(form.getByLabelText("Link to the record"), "https://her.example.org/MWI4567");
    await user.click(form.getByRole("radio", { name: "Related" }));
    await user.click(form.getByRole("button", { name: "Link it" }));
    await waitFor(() => expect(routes.callsTo("POST /findings/f-ring/evidence")).toHaveLength(1));
    expect(routes.callsTo("POST /findings/f-ring/evidence")[0]?.body).toEqual({
      kind: "record_link",
      stance: "supports",
      relation: "related",
      reference: "MWI4567",
      url: "https://her.example.org/MWI4567",
      source_key: "her-wilts",
    });
  });
});

describe("discussion", () => {
  it("shows a comment at once and takes it back, with a toast, when posting fails", async () => {
    const user = userEvent.setup();
    const finding = pageFixture();
    const routes = serve(finding);
    routes.on("GET /findings/f-ring/comments", () => json({ items: [commentFixture()], next_cursor: null }));
    let answer: (response: Response) => void = () => {};
    routes.on(
      "POST /findings/f-ring/comments",
      () =>
        new Promise<Response>((resolve) => {
          answer = resolve;
        }),
    );
    const { panel } = await open(finding, MEMBER, routes);
    expect(await panel.findByText(/parch mark/)).toBeInTheDocument();
    await user.type(panel.getByLabelText("Add a comment"), "I can see it in slope too.");
    await user.click(panel.getByRole("button", { name: "Post" }));
    expect(panel.getByText("I can see it in slope too.")).toBeInTheDocument();
    expect(panel.getByText("Posting…")).toBeInTheDocument();
    act(() => answer(apiError(429, "rate_limited", "Slow down a little.")));
    await waitFor(() => expect(panel.queryByText("I can see it in slope too.", { selector: "p" })).toBeNull());
    expect(await screen.findByText(/Your comment couldn't be posted\. Slow down a little\./)).toBeInTheDocument();
    expect(panel.getByLabelText("Add a comment")).toHaveValue("I can see it in slope too.");
  });

  it("tells the author of a comment a moderator hid that only they and moderators still see it", async () => {
    const finding = pageFixture();
    const routes = serve(finding);
    const mine = { handle: MEMBER.handle, display_name: MEMBER.display_name, role: "member" };
    routes.on("GET /findings/f-ring/comments", () =>
      json({
        items: [
          commentFixture({ id: 1, author: mine, body: "Mine, hidden.", hidden: true }),
          commentFixture({ id: 2, author: null, body: null, deleted: true }),
        ],
        next_cursor: null,
      }),
    );
    const { panel } = await open(finding, MEMBER, routes);
    expect(await panel.findByText("Mine, hidden.")).toBeInTheDocument();
    expect(panel.getByText(/A moderator hid this comment/)).toBeInTheDocument();
    expect(panel.getByText("This comment was removed.")).toBeInTheDocument();
  });

  it("follows at once and puts it back, with a toast, when the server refuses", async () => {
    const user = userEvent.setup();
    const { panel, routes } = await open(pageFixture({ following: false }));
    routes.on("PUT /findings/f-ring/follow", () => apiError(500, "x", "The database isn't answering."));
    await user.click(panel.getByRole("button", { name: "Follow" }));
    expect(await screen.findByText(/That didn't work\. The database isn't answering\./)).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Follow" })).toHaveAttribute("aria-pressed", "false");
  });

  it("asks a signed-out reader to sign in when they act", async () => {
    const user = userEvent.setup();
    const { panel, routes } = await open(pageFixture(), null);
    await user.click(panel.getByRole("button", { name: "Follow" }));
    expect(useAccountUi.getState().sheet).toBe("signin");
    expect(routes.callsTo("PUT /findings/f-ring/follow")).toHaveLength(0);
  });
});

describe("states of the page", () => {
  it("says a missing finding isn't there, and offers Explore", async () => {
    routeApi(harness.fetchMock(), {
      "GET /findings/gone": () => apiError(404, "finding_not_found", "No such finding."),
    });
    renderShell("/f/gone");
    await mapReady();
    const panel = within(await screen.findByRole("complementary", { name: "Finding not found" }));
    expect(panel.getByRole("link", { name: "Back to Explore" })).toBeInTheDocument();
  });

  it("says a failed load failed, and tries again", async () => {
    const user = userEvent.setup();
    let fail = true;
    const finding = pageFixture();
    const routes = serve(finding);
    routes.on("GET /findings/f-ring", () => (fail ? apiError(400, "x", "Something broke.") : json(finding)));
    renderShell("/f/f-ring");
    await mapReady();
    const panel = within(await screen.findByRole("complementary", { name: "Finding" }));
    expect(await panel.findByText("This finding couldn't be loaded")).toBeInTheDocument();
    fail = false;
    await user.click(panel.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("complementary", { name: finding.title })).toBeInTheDocument();
  });

  it("gives the finder their own controls", async () => {
    const user = userEvent.setup();
    const { panel } = await open(finderView(), THE_FINDER);
    expect(panel.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(panel.getByRole("button", { name: "Withdraw" })).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Protect it" }));
    const dialog = within(screen.getByRole("dialog", { name: "Protect this finding" }));
    expect(dialog.getByText(/Only people who have signed in see its exact place/)).toBeInTheDocument();
    expect(dialog.getByText("Only a moderator can lower it again.")).toBeInTheDocument();
  });

  it("offers each control the server allows, and none it doesn't, whoever is looking", async () => {
    // A finder of a withdrawn finding may still edit it, and nothing else: the server says so, not their role.
    const withdrawnActions = {
      ...FINDER_ACTIONS,
      withdraw: { allowed: false, reason: "finding_withdrawn" },
      raise_level: { allowed: false, reason: "finding_withdrawn" },
    };
    const { panel } = await open(finderView({ actions: withdrawnActions }), THE_FINDER);
    expect(panel.getByRole("button", { name: "Edit" })).toBeInTheDocument();
    expect(panel.queryByRole("button", { name: "Withdraw" })).toBeNull();
    expect(panel.queryByRole("button", { name: "Protect it" })).toBeNull();
  });

  it("offers the finder protected, and nothing higher", async () => {
    const user = userEvent.setup();
    const { panel } = await open(finderView({ sensitivity: "open" }), THE_FINDER);
    await user.click(panel.getByRole("button", { name: "Protect it" }));
    const dialog = within(screen.getByRole("dialog", { name: "Protect this finding" }));
    const levels = within(dialog.getByRole("radiogroup", { name: "New level" }));
    expect(levels.getAllByRole("radio").map((chip) => chip.textContent)).toEqual(["Protected"]);
  });

  it("offers a moderator open and protected only when they change a level", async () => {
    const user = userEvent.setup();
    const finding = pageFixture({ sensitivity: "open", actions: MODERATOR_ACTIONS });
    const moderator = meFixture({ handle: "Keeper", role: "moderator" });
    const { panel } = await open(finding, moderator, serve(finding, moderator));
    await user.click(panel.getByRole("button", { name: "Change its level" }));
    const dialog = within(screen.getByRole("dialog", { name: "Change its level" }));
    const levels = within(dialog.getByRole("radiogroup", { name: "New level" }));
    expect(levels.getAllByRole("radio").map((chip) => chip.textContent)).toEqual(["Protected"]);
  });

  it("names a moderator's levels as /meta does, and passes over one this build can't send", async () => {
    const user = userEvent.setup();
    const finding = pageFixture({ sensitivity: "open", actions: MODERATOR_ACTIONS });
    const moderator = meFixture({ handle: "Keeper", role: "moderator" });
    const routes = serve(finding, moderator);
    const meta = structuredClone(metaFixture);
    meta.vocab.sensitivity_levels = [
      ...meta.vocab.sensitivity_levels.map((level) =>
        level.id === "protected" ? { ...level, label: "Guarded" } : level,
      ),
      { id: "sealed", label: "Sealed", who_sees: "Nobody.", square_sentence: null, exact_for: [] },
    ];
    routes.on("GET /meta", () => json(meta));
    const { panel } = await open(finding, moderator, routes);
    await user.click(panel.getByRole("button", { name: "Change its level" }));
    const dialog = within(screen.getByRole("dialog", { name: "Change its level" }));
    const levels = within(dialog.getByRole("radiogroup", { name: "New level" }));
    expect(levels.getAllByRole("radio").map((chip) => chip.textContent)).toEqual(["Guarded"]);
  });

  it("lets a moderator lower the level through the moderation route, with a reason for the log", async () => {
    const user = userEvent.setup();
    const finding = pageFixture({ sensitivity: "protected", actions: MODERATOR_ACTIONS });
    const moderator = meFixture({ handle: "Keeper", role: "moderator" });
    const routes = serve(finding, moderator);
    routes.on("PUT /mod/findings/f-ring/sensitivity", () => json({ ...finding, sensitivity: "open" }));
    const { panel } = await open(finding, moderator, routes);
    expect(panel.getByRole("heading", { name: "Protecting it" })).toBeInTheDocument();
    await user.click(panel.getByRole("button", { name: "Lower its protection" }));
    const dialog = within(screen.getByRole("dialog", { name: "Lower its protection" }));
    await user.click(dialog.getByRole("button", { name: "Lower it" }));
    expect(dialog.getByText("Say why, for the moderation log.")).toBeInTheDocument();
    await user.type(dialog.getByLabelText("Why"), "Ordinary field bank, no risk");
    await user.click(dialog.getByRole("button", { name: "Lower it" }));
    await waitFor(() => expect(routes.callsTo("PUT /mod/findings/f-ring/sensitivity")).toHaveLength(1));
    expect(routes.callsTo("PUT /mod/findings/f-ring/sensitivity")[0]?.body).toEqual({
      level: "open",
      reason: "Ordinary field bank, no risk",
    });
  });

  it("says beside the field when the server refuses a title or note that says where the finding is", async () => {
    const user = userEvent.setup();
    const finding = finderView({ sensitivity: "protected" });
    const routes = serve(finding, THE_FINDER);
    routes.on("PATCH /findings/f-ring", () =>
      json(
        {
          error: {
            code: "position_in_text",
            message: "A protected finding's title and description can't say where it is.",
            details: [
              { field: "body.description", message: "The description gives a position finer than the 1 km square." },
            ],
          },
        },
        422,
      ),
    );
    const { panel } = await open(finding, THE_FINDER, routes);
    await user.click(panel.getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog", { name: "Edit your finding" }));
    const note = dialog.getByLabelText("Note (optional)");
    await user.clear(note);
    await user.type(note, "Clearest at SU 1025 6996");
    await user.click(dialog.getByRole("button", { name: "Save changes" }));
    expect(
      await dialog.findByText(/Take the grid reference, coordinates or three-word address out of the note\./),
    ).toBeInTheDocument();
    expect(note).toHaveAttribute("aria-invalid", "true");
    // Focus goes to the field refused, inside the dialog, so the reason beside it is read next.
    await waitFor(() => expect(note).toHaveFocus());
    expect(dialog.getByLabelText("Title")).not.toHaveAttribute("aria-invalid");
    await user.type(note, "!");
    expect(note).not.toHaveAttribute("aria-invalid");
  });

  it("shows a position the server hid in free text just as it sends it", async () => {
    const hidden = "[position hidden]";
    const finding = squareFixture({ description: `Bank and ditch at ${hidden}, clearest in slope.` });
    const { panel } = await open(finding, null);
    expect(panel.getByText(`Bank and ditch at ${hidden}, clearest in slope.`)).toBeInTheDocument();
  });

  it("offers everyone a link and the downloads", async () => {
    const { panel } = await open(pageFixture(), null);
    expect(panel.getByRole("link", { name: "GeoJSON" })).toHaveAttribute(
      "href",
      "/api/v1/findings/f-ring/export?format=geojson",
    );
    expect(panel.getByRole("link", { name: "Spreadsheet (CSV)" })).toHaveAttribute(
      "href",
      "/api/v1/findings/f-ring/export?format=csv",
    );
    expect(panel.getByRole("button", { name: "Copy link" })).toBeInTheDocument();
  });
});

describe("a next step a later version of the server added", () => {
  // This page's `/meta` was loaded before the deploy, so it has no rule for the step.
  const LATER = "need_survey" as FindingDetail["assessment"]["next_steps"][number]["code"];
  const strandRule = stepRule(metaFixture, "need_strand");
  if (!strandRule) throw new Error("fixture rule missing");
  const newer = {
    ...metaFixture,
    vocab: {
      ...metaFixture.vocab,
      next_steps: [...metaFixture.vocab.next_steps, { ...strandRule, id: LATER, evidence_kinds: ["historic_map"] }],
    },
  };
  const finding = () =>
    seenFixture({
      assessment: {
        ...seenFixture().assessment,
        next_steps: [{ code: LATER, prompt: "It needs a survey of the ground around it." }],
      },
    });
  /** Answer the page's first request for `/meta` with the copy from before the deploy, and any after it with `later`. */
  const serveMetaThen = (later: () => Response | Promise<Response>) => {
    const routes = serve(finding());
    routes.on("GET /meta", () => (routes.callsTo("GET /meta").length === 1 ? metaResponse() : later()));
    return routes;
  };
  /** Let whatever a landed answer sets off run, so a second ask that shouldn't be made would show. */
  const settle = () => act(async () => await new Promise((resolve) => setTimeout(resolve, 0)));

  it("asks for /meta again past the browser's cache, and offers the step's button from the fresh copy", async () => {
    const user = userEvent.setup();
    const routes = serveMetaThen(() => metaResponse(newer));
    const { panel } = await open(finding(), MEMBER, routes);
    expect(panel.getByText("It needs a survey of the ground around it.")).toBeInTheDocument();
    await user.click(await panel.findByRole("button", { name: "Add old map" }));
    expect(await panel.findByRole("form", { name: "Add old map" })).toBeInTheDocument();
    expect(routes.callsTo("GET /meta").map((call) => call.cache)).toEqual([undefined, "reload"]);
  });

  it("asks for /meta once only on a page whose steps it can all name", async () => {
    const { routes } = await open(seenFixture());
    await settle();
    expect(routes.callsTo("GET /meta")).toHaveLength(1);
  });

  it("opens the step's form from a link to it, once the fresh copy names the step", async () => {
    // The fresh copy is held back until the page is up and the session known, when a link that didn't wait would have gone.
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => {
      release = resolve;
    });
    serveMetaThen(() => held.then(() => metaResponse(newer)));
    renderShell(findingStepPath(finding().public_id, LATER), <Address />);
    await mapReady();
    await screen.findByText("It needs a survey of the ground around it.");
    await settle();
    expect(screen.queryByRole("form", { name: "Add old map" })).toBeNull();
    expect(address()).toBe(findingStepPath(finding().public_id, LATER));

    release();
    expect(await screen.findByRole("form", { name: "Add old map" })).toBeInTheDocument();
    // The form and the address change in renders of their own, in either order.
    await waitFor(() => expect(address()).toBe(`/f/${finding().public_id}`));
  });

  it("takes a link to the step out of the address, with no form, when asking again fails", async () => {
    serveMetaThen(() => apiError(503, "unavailable", "Not now."));
    renderShell(findingStepPath(finding().public_id, LATER), <Address />);
    await mapReady();
    await screen.findByText("It needs a survey of the ground around it.");
    await waitFor(() => expect(address()).toBe(`/f/${finding().public_id}`));
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("keeps the map it has while the fresh copy comes in", async () => {
    serveMetaThen(() => metaResponse(newer));
    renderShell(`/f/${finding().public_id}`);
    const map = await mapReady();
    await screen.findByRole("button", { name: "Add old map" });
    await settle();
    expect(FakeMap.instances).toEqual([map]);
    expect(map.removed).toBe(false);
  });

  it("asks once, and shows the step by its sentence alone, when the fresh copy doesn't name it either", async () => {
    const { panel, routes } = await open(finding());
    await waitFor(() => expect(routes.callsTo("GET /meta")).toHaveLength(2));
    await settle();
    expect(routes.callsTo("GET /meta")).toHaveLength(2);
    const step = panel.getByText("It needs a survey of the ground around it.").closest("li") as HTMLElement;
    expect(within(step).queryByRole("button")).toBeNull();
  });

  it.each([
    ["fails", () => apiError(503, "unavailable", "Not now.")],
    ["brings a copy that can't be read", () => json({})],
  ])("leaves the page as it was when asking again %s", async (_how, answer) => {
    const routes = serveMetaThen(answer);
    const { panel } = await open(finding(), MEMBER, routes);
    await waitFor(() => expect(routes.callsTo("GET /meta")).toHaveLength(2));
    await settle();
    expect(routes.callsTo("GET /meta")).toHaveLength(2);
    expect(panel.getByText("It needs a survey of the ground around it.")).toBeInTheDocument();
    expect(panel.getByRole("heading", { name: finding().title })).toBeInTheDocument();
  });
});

describe("a class a later version of the server added", () => {
  // This page's `/meta` was loaded before the deploy, so it has no name for the class.
  const LATER = "added_by_a_later_version" as FindingDetail["feature_class"];

  it("is shown as Not sure, with its icon, in the head and in the answers", async () => {
    const finding = finderView({
      feature_class: LATER,
      assessment: {
        ...finderView().assessment,
        tallies: {
          ...(finderView().assessment.tallies as NonNullable<FindingDetail["assessment"]["tallies"]>),
          community_class: LATER,
        },
      },
    });
    const routes = serve(finding, THE_FINDER);
    routes.on(`GET /findings/${finding.public_id}/observations`, () =>
      json({
        items: [observationFixture({ feature_class: LATER as Observation["feature_class"] })],
        next_cursor: null,
      }),
    );
    const { panel } = await open(finding, THE_FINDER, routes);
    const facts = document.querySelector(".fc-finding__facts") as HTMLElement;
    expect(within(facts).getByText("Not sure")).toBeInTheDocument();
    expect(within(facts).queryByText(/later version/)).toBeNull();
    // The same class twice is not a disagreement to point out.
    expect(within(facts).queryByText("Others think it's")).toBeNull();
    const icon = facts.querySelector(".fc-feature-icon") as SVGElement;
    const notSure = render(<FeatureIcon classId="unknown" />).container.querySelector("svg");
    expect(icon.innerHTML).toBe(notSure?.innerHTML);
    expect(await panel.findByText(/: not sure/)).toBeInTheDocument();
  });

  it("keeps the class when the finder saves other changes, and sends one they choose", async () => {
    const user = userEvent.setup();
    const finding = finderView({ feature_class: LATER });
    const routes = serve(finding, THE_FINDER);
    routes.on("PATCH /findings/f-ring", (call) => json({ ...finding, ...(call.body as object) }));
    const { panel } = await open(finding, THE_FINDER, routes);

    await user.click(panel.getByRole("button", { name: "Edit" }));
    let dialog = within(screen.getByRole("dialog", { name: "Edit your finding" }));
    expect(dialog.getByLabelText("What it looks like")).toHaveValue("unknown");
    await user.type(dialog.getByLabelText("Title"), " again");
    await user.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(routes.callsTo("PATCH /findings/f-ring")).toHaveLength(1));
    expect(routes.callsTo("PATCH /findings/f-ring")[0]?.body).toEqual({ title: `${finding.title} again` });

    await user.click(panel.getByRole("button", { name: "Edit" }));
    dialog = within(screen.getByRole("dialog", { name: "Edit your finding" }));
    await user.selectOptions(dialog.getByLabelText("What it looks like"), "moat");
    await user.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(routes.callsTo("PATCH /findings/f-ring")).toHaveLength(2));
    expect(routes.callsTo("PATCH /findings/f-ring")[1]?.body).toEqual({ feature_class: "moat" });
  });

  it("sends no title with a change of class, and shows the title the server renamed it to", async () => {
    const user = userEvent.setup();
    const finding = finderView({ feature_class: "enclosure", title: "Enclosure in SU 10 69" });
    const routes = serve(finding, THE_FINDER);
    // The title was the server's default, so it follows the class.
    routes.on("PATCH /findings/f-ring", () => json({ ...finding, feature_class: "moat", title: "Moat in SU 10 69" }));
    const { panel } = await open(finding, THE_FINDER, routes);

    await user.click(panel.getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog", { name: "Edit your finding" }));
    await user.selectOptions(dialog.getByLabelText("What it looks like"), "moat");
    await user.click(dialog.getByRole("button", { name: "Save changes" }));
    await waitFor(() => expect(routes.callsTo("PATCH /findings/f-ring")).toHaveLength(1));
    expect(routes.callsTo("PATCH /findings/f-ring")[0]?.body).toEqual({ feature_class: "moat" });
    expect(await screen.findByRole("complementary", { name: "Moat in SU 10 69" })).toBeInTheDocument();
  });
});

describe("a move to another finding already loaded", () => {
  it("closes the edit dialog, so nothing typed for one finding is saved to the other", async () => {
    const user = userEvent.setup();
    const ring = finderView({ title: "Ring ditch" });
    const bank = finderView({ public_id: "f-bank", title: "Long bank" });
    const routes = serve(ring, THE_FINDER);
    routes.on("GET /findings/f-bank", () => json(bank));
    routes.on("GET /findings/f-bank/comments", () => json({ items: [], next_cursor: null }));
    routes.on("GET /findings/f-bank/suggested-records", () => json(suggestionsFixture([])));
    routes.on("GET /findings/f-bank/observations", () => json({ items: [], next_cursor: null }));
    renderShell("/f/f-bank", <Navigator />);
    await mapReady();
    await screen.findByRole("complementary", { name: "Long bank" });
    await go("/f/f-ring");
    const panel = within(await screen.findByRole("complementary", { name: "Ring ditch" }));
    await user.click(panel.getByRole("button", { name: "Edit" }));
    const dialog = within(screen.getByRole("dialog", { name: "Edit your finding" }));
    await user.clear(dialog.getByLabelText("Title"));
    await user.type(dialog.getByLabelText("Title"), "Typed for the ring");
    // Back to the bank, which the cache still holds, so its page is drawn at once.
    await go(-1);
    await screen.findByRole("complementary", { name: "Long bank" });
    expect(screen.queryByRole("dialog", { name: "Edit your finding" })).toBeNull();
  });
});
