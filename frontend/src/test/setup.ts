import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

/** Cancels the frames a test asked for that haven't run. Set below, where there is a window. */
let cancelFrames = (): void => {};

afterEach(() => {
  cleanup();
  // After the unmount, so a frame a page asks for as it goes is cancelled with the rest.
  cancelFrames();
});

// jsdom has no matchMedia. Components only use it to pick the phone layout,
// so tests default to the desktop answer and can override it per test.
if (typeof window !== "undefined" && typeof window.matchMedia !== "function") {
  window.matchMedia = (query: string): MediaQueryList => ({
    matches: false,
    media: query,
    onchange: null,
    addEventListener: () => {},
    removeEventListener: () => {},
    addListener: () => {},
    removeListener: () => {},
    dispatchEvent: () => false,
  });
}

// A frame a test asks for and doesn't see run is cancelled when it ends. Left
// alone, it runs in the next test of the file, and one that moves focus can
// take it from what that test has just focused (`focusAfter` in
// `features/mark/focus.ts`, `useReveal` in `features/finding/FindingPanel.tsx`).
if (typeof window !== "undefined") {
  const pending = new Set<number>();
  const request = window.requestAnimationFrame.bind(window);
  const cancel = window.cancelAnimationFrame.bind(window);
  window.requestAnimationFrame = (callback: FrameRequestCallback): number => {
    const id = request((time) => {
      pending.delete(id);
      callback(time);
    });
    pending.add(id);
    return id;
  };
  window.cancelAnimationFrame = (id: number): void => {
    pending.delete(id);
    cancel(id);
  };
  cancelFrames = () => {
    for (const id of pending) cancel(id);
    pending.clear();
  };
}
