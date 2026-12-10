import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { metaFixture } from "../test/fixtures/meta.js";
import { useToastStore } from "../ui/toastStore.js";
import { CameraControls } from "./CameraControls.js";
import { useMapStore } from "./store.js";

type Success = (position: { coords: { latitude: number; longitude: number } }) => void;
type Failure = (error: { code: number }) => void;

let succeed: Success;
let fail: Failure;
const getCurrentPosition = vi.fn((ok: Success, no: Failure) => {
  succeed = ok;
  fail = no;
});

beforeEach(() => {
  useMapStore.setState(useMapStore.getInitialState(), true);
  useMapStore.getState().initialise(metaFixture);
  useToastStore.getState().clear();
  getCurrentPosition.mockClear();
  Object.defineProperty(navigator, "geolocation", { value: { getCurrentPosition }, configurable: true });
});

afterEach(() => {
  Reflect.deleteProperty(navigator, "geolocation");
});

describe("the current location button", () => {
  it("moves the map to where the browser says the person is", () => {
    render(<CameraControls />);
    const before = useMapStore.getState().cameraRequest;
    fireEvent.click(screen.getByRole("button", { name: "Go to my location" }));
    act(() => succeed({ coords: { latitude: 52.1, longitude: -1.25 } }));
    const state = useMapStore.getState();
    expect(state.cameraRequest).toBe(before + 1);
    expect(state.camera.lat).toBe(52.1);
    expect(state.camera.lng).toBe(-1.25);
    expect(state.camera.zoom).toBeGreaterThanOrEqual(14);
  });

  it("keeps a closer zoom the person already has", () => {
    useMapStore.getState().requestCamera({ zoom: 18 });
    render(<CameraControls />);
    fireEvent.click(screen.getByRole("button", { name: "Go to my location" }));
    act(() => succeed({ coords: { latitude: 52.1, longitude: -1.25 } }));
    expect(useMapStore.getState().camera.zoom).toBe(18);
  });

  it("says so, and leaves the map, when the person refuses", () => {
    render(<CameraControls />);
    const before = useMapStore.getState().cameraRequest;
    fireEvent.click(screen.getByRole("button", { name: "Go to my location" }));
    act(() => fail({ code: 1 }));
    expect(useMapStore.getState().cameraRequest).toBe(before);
    expect(useToastStore.getState().toasts[0]?.message).toMatch(/location/i);
  });

  it("is left out where the browser has no geolocation", () => {
    Reflect.deleteProperty(navigator, "geolocation");
    render(<CameraControls />);
    expect(screen.queryByRole("button", { name: "Go to my location" })).toBeNull();
  });
});
