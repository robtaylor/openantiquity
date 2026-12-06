import { act, screen, waitFor } from "@testing-library/react";
import { userEvent } from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { json, mapReady, renderShell, setUpShellTests, usePhoneLayout } from "../test/shellHarness.js";
import { heightText } from "./StatusBar.js";
import { POINT_REST_MS } from "./usePointDetail.js";

vi.mock("maplibre-gl", async () => {
  const fake = await import("../test/fakeMapLibre.js");
  return { Map: fake.FakeMap };
});

const harness = setUpShellTests();

/** Answer `/geo/point` with a height that tells the spots apart: a metre per hundred-thousandth of a degree east. */
function answerPoints(): URL[] {
  const asked: URL[] = [];
  harness.answer("/geo/point", (url) => {
    asked.push(url);
    const lon = Number(url.searchParams.get("lon"));
    return json({
      grid_ref: "SU 12275 42213",
      nation: "england",
      elevation: 100 + Math.round((lon + 1.83) * 1e5),
      elevation_status: "ready",
    });
  });
  return asked;
}

function rest(): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, POINT_REST_MS + 50));
}

describe("the height in the status bar", () => {
  it("asks for the spot under a resting pointer and shows its height, with the exact reference in the title", async () => {
    const asked = answerPoints();
    renderShell();
    const map = await mapReady();
    act(() => map.fire("mousemove", { lngLat: { lng: -1.8262771, lat: 51.1788152 } }));
    await waitFor(() => expect(screen.getByTestId("status-height")).toHaveTextContent("472.0 m"));
    const last = asked.at(-1);
    expect(last?.searchParams.get("lon")).toBe("-1.82628");
    expect(last?.searchParams.get("lat")).toBe("51.17882");
    expect(screen.getByTestId("status-height")).toHaveAttribute(
      "title",
      "Ground height under the pointer, in metres above sea level, from the one-metre LIDAR",
    );
    expect(screen.getByTestId("status-gridref")).toHaveAttribute(
      "title",
      "Grid reference under the pointer: SU 12275 42213",
    );
    // The readout itself keeps its six figures.
    expect(screen.getByTestId("status-gridref")).toHaveTextContent(/^SU 122 42\d$/);
  });

  it("asks nothing while the pointer sweeps across, and never shows one spot's height for another", async () => {
    const asked = answerPoints();
    renderShell();
    const map = await mapReady();
    await rest();
    const before = asked.length;
    for (let i = 0; i < 8; i++) {
      act(() => map.fire("mousemove", { lngLat: { lng: -1.83 + i * 0.001, lat: 51.18 } }));
      await new Promise((resolve) => setTimeout(resolve, POINT_REST_MS / 4));
    }
    expect(asked.length).toBe(before);
    expect(screen.getByTestId("status-height")).toHaveTextContent(heightText(null));
    await waitFor(() => expect(asked.length).toBe(before + 1));
    await waitFor(() => expect(screen.getByTestId("status-height")).toHaveTextContent("800.0 m"));
  });

  it("leaves the height out, quietly, when the server has no /geo/point yet", async () => {
    renderShell();
    const map = await mapReady();
    act(() => map.fire("mousemove", { lngLat: { lng: -1.8262771, lat: 51.1788152 } }));
    await rest();
    await waitFor(() => expect(screen.queryByTestId("status-height")).toBeNull());
    expect(screen.queryByRole("alert")).toBeNull();
    const asked = harness.requestsTo("/geo/point");
    act(() => map.fire("mousemove", { lngLat: { lng: -1.81, lat: 51.17 } }));
    await rest();
    expect(harness.requestsTo("/geo/point")).toBe(asked);
    expect(screen.getByTestId("status-gridref")).toHaveTextContent(/^SU \d{3} \d{3}$/);
  });

  it("shows a dash where nothing has a height, and says why", async () => {
    harness.answer("/geo/point", () =>
      json({
        grid_ref: "SU 1 2",
        nation: "england",
        elevation: null,
        elevation_status: "none",
        elevation_note: "There is no one-metre LIDAR here at all.",
      }),
    );
    renderShell();
    const map = await mapReady();
    act(() => map.fire("mousemove", { lngLat: { lng: -1.8262771, lat: 51.1788152 } }));
    await rest();
    await waitFor(() =>
      expect(screen.getByTestId("status-height")).toHaveAttribute(
        "title",
        "No height under the pointer. There is no one-metre LIDAR here at all.",
      ),
    );
    expect(screen.getByTestId("status-height")).toHaveTextContent(heightText(null));
    expect(screen.getByText("No height under the pointer. There is no one-metre LIDAR here at all.")).toHaveClass(
      "fc-visually-hidden",
    );
  });

  it.each([
    ["not_mirrored", "The one-metre LIDAR here exists, but this site hasn't fetched it yet."],
    ["preparing", "The one-metre LIDAR here is being fetched now."],
    ["failed", "The one-metre LIDAR here couldn't be read the last time it was tried."],
    ["not_fetched", "The one-metre LIDAR here exists, but this copy of the site doesn't fetch it."],
    ["none", "There is no one-metre LIDAR here at all."],
    // The words are the server's, whatever the status.
    ["from_a_later_server", "Words a later server chose."],
  ])("shows a height that isn't from the one-metre LIDAR as approximate, when it is %s", async (status, why) => {
    harness.answer("/geo/point", () =>
      json({ grid_ref: "SU 1 2", nation: "england", elevation: 160.6, elevation_status: status, elevation_note: why }),
    );
    renderShell();
    const map = await mapReady();
    act(() => map.fire("mousemove", { lngLat: { lng: -1.8262771, lat: 51.1788152 } }));
    await rest();
    await waitFor(() => expect(screen.getByTestId("status-height")).toHaveTextContent("≈161 m"));
    const reason = `Approximate ground height under the pointer, from the coarser national overview. ${why}`;
    expect(screen.getByTestId("status-height")).toHaveAttribute("title", reason);
    // The reason is in the page too, for those who never see a title: a screen reader reads it in line, after the
    // height. It isn't also given as a description, which would say it twice.
    expect(screen.getByTestId("status-height")).not.toHaveAttribute("aria-describedby");
    expect(screen.getByText(reason)).toHaveClass("fc-visually-hidden");
    expect(screen.getByTestId("status-height").nextElementSibling).toBe(screen.getByText(reason));
  });

  it("shows why a height is approximate to whoever presses it, by keyboard or by touch, and hides it again", async () => {
    harness.answer("/geo/point", () =>
      json({
        grid_ref: "SU 1 2",
        nation: "england",
        elevation: 160.6,
        elevation_status: "not_mirrored",
        elevation_note: "The one-metre LIDAR here exists, but this site hasn't fetched it yet.",
      }),
    );
    renderShell();
    await mapReady();
    await rest();
    const reason =
      "Approximate ground height at the centre of the map, from the coarser national overview. The one-metre LIDAR here exists, but this site hasn't fetched it yet.";
    const height = await screen.findByRole("button", { name: /≈161 m/ });
    expect(height).toHaveAttribute("aria-expanded", "false");
    const user = userEvent.setup();
    height.focus();
    await user.keyboard("{Enter}");
    expect(height).toHaveAttribute("aria-expanded", "true");
    const shown = screen.getByText(reason);
    expect(shown).not.toHaveClass("fc-visually-hidden");
    expect(height.getAttribute("aria-controls")).toBe(shown.id);
    // Said once, not again in hidden text.
    expect(screen.getAllByText(reason)).toHaveLength(1);
    await user.keyboard("{Escape}");
    expect(height).toHaveAttribute("aria-expanded", "false");
    expect(screen.getByText(reason)).toHaveClass("fc-visually-hidden");
    // Escape with the box already shut leaves it shut, and the height still has focus.
    await user.keyboard("{Escape}");
    expect(height).toHaveAttribute("aria-expanded", "false");
    expect(height).toHaveFocus();
    // Space opens it as Enter does, and closes it again.
    await user.keyboard(" ");
    expect(height).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByText(reason)).not.toHaveClass("fc-visually-hidden");
    await user.keyboard(" ");
    expect(height).toHaveAttribute("aria-expanded", "false");
    // A tap opens it as well, and a tap elsewhere closes it.
    await user.click(height);
    expect(screen.getByText(reason)).not.toHaveClass("fc-visually-hidden");
    await user.click(document.body);
    expect(screen.getByText(reason)).toHaveClass("fc-visually-hidden");
  });

  it("offers nothing to press for a height from the one-metre LIDAR", async () => {
    answerPoints();
    renderShell();
    await mapReady();
    await rest();
    await waitFor(() => expect(screen.getByTestId("status-height")).toHaveTextContent(/\d m$/));
    expect(screen.getByTestId("status-height").tagName).toBe("SPAN");
  });

  it("shows a height as approximate, with no reason, from a server older than the note", async () => {
    harness.answer("/geo/point", () =>
      json({ grid_ref: "SU 1 2", nation: "england", elevation: 160.6, elevation_status: "not_mirrored" }),
    );
    renderShell();
    const map = await mapReady();
    act(() => map.fire("mousemove", { lngLat: { lng: -1.8262771, lat: 51.1788152 } }));
    await rest();
    await waitFor(() => expect(screen.getByTestId("status-height")).toHaveTextContent("≈161 m"));
    expect(screen.getByTestId("status-height")).toHaveAttribute(
      "title",
      "Approximate ground height under the pointer, from the coarser national overview.",
    );
  });

  it("asks nothing on a phone, where the bar has no room for a height", async () => {
    usePhoneLayout();
    answerPoints();
    renderShell();
    await mapReady();
    await rest();
    expect(harness.requestsTo("/geo/point")).toBe(0);
    expect(screen.queryByTestId("status-height")).toBeNull();
  });
});
