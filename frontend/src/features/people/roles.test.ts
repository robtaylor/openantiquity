import { beforeEach, describe, expect, it } from "vitest";
import { useMapStore } from "../../map/store.js";
import { metaFixture } from "../../test/fixtures/meta.js";
import { roleWords } from "./roles.js";

describe("what a role is called", () => {
  beforeEach(() => {
    useMapStore.setState({ meta: metaFixture });
  });

  it("is read from /meta, with its hint", () => {
    expect(roleWords("expert")).toEqual({
      label: "Archaeologist",
      hint: "A recognised archaeologist or records officer.",
    });
    expect(roleWords("trusted").label).toBe("Trusted member");
  });

  it("is the role's id with no hint when an older server gives no words for roles", () => {
    const { roles: _roles, ...vocab } = metaFixture.vocab;
    useMapStore.setState({ meta: { ...metaFixture, vocab } });
    expect(roleWords("expert")).toEqual({ label: "expert", hint: "" });
  });

  it("is the role's id with no hint for a role it has no words for", () => {
    expect(roleWords("a_later_role")).toEqual({ label: "a later role", hint: "" });
  });
});
