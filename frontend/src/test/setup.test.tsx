import { render } from "@testing-library/react";
import { useEffect } from "react";
import { describe, expect, it } from "vitest";

/** The frames that ran, by the name the test gave each. */
const ran: string[] = [];

/** Asks for a frame as it unmounts, as a component that tidies up in a frame would. */
function AsksAsItGoes() {
  useEffect(() => () => void requestAnimationFrame(() => ran.push("asked while unmounting")), []);
  return null;
}

/** Longer than jsdom's frame of 16.7 ms, several times over. */
const aFewFrames = () => new Promise((resolve) => setTimeout(resolve, 80));

// These tests run in the order written: each second one reads what the first left behind.
describe("the frames a test leaves behind", () => {
  it("is left with one it asked for and one its page will ask for as it unmounts", () => {
    requestAnimationFrame(() => ran.push("asked in a test"));
    render(<AsksAsItGoes />);
    expect(ran).toEqual([]);
  });

  it("finds neither has run in the next test", async () => {
    await aFewFrames();
    expect(ran).toEqual([]);
  });

  it("still runs a frame the test waits for, and not one it cancelled", async () => {
    requestAnimationFrame(() => ran.push("waited for"));
    cancelAnimationFrame(requestAnimationFrame(() => ran.push("cancelled")));
    await aFewFrames();
    expect(ran).toEqual(["waited for"]);
  });
});
