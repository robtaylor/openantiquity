import { describe, expect, it } from "vitest";
import { metaFixture } from "../../test/fixtures/meta.js";
import { drawsAsLine } from "./MarkForm.js";

function featureClass(id: string) {
  const found = metaFixture.vocab.feature_classes.find((item) => item.id === id);
  if (!found) throw new Error(`no class ${id} in the fixture`);
  return found;
}

describe("the classes that invite a line", () => {
  it("are the ones the server marks", () => {
    expect(drawsAsLine({ ...featureClass("enclosure"), draws_as_line: true })).toBe(true);
    expect(drawsAsLine({ ...featureClass("road"), draws_as_line: false })).toBe(false);
    expect(drawsAsLine(featureClass("road"))).toBe(true);
  });

  it("are the interface's own from a server older than the mark", () => {
    const { draws_as_line: _road, ...road } = featureClass("road");
    const { draws_as_line: _enclosure, ...enclosure } = featureClass("enclosure");
    expect(drawsAsLine(road)).toBe(true);
    expect(drawsAsLine(enclosure)).toBe(false);
  });
});
