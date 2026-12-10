import { describe, expect, it } from "vitest";
import { metaFixture } from "../../test/fixtures/meta.js";
import { roleWords } from "./roles.js";

const ROLES = metaFixture.vocab.roles;

describe("what a role is called", () => {
  it("is read from the vocabulary it is given, with its hint", () => {
    expect(roleWords(ROLES, "expert")).toEqual({
      label: "Archaeologist",
      hint: "A recognised archaeologist or records officer.",
    });
  });

  it("is the role's id with no hint when an older server gives no words for roles", () => {
    expect(roleWords(undefined, "expert")).toEqual({ label: "expert", hint: "" });
  });

  it("is the role's id with no hint for a role it has no words for", () => {
    expect(roleWords(ROLES, "a_later_role")).toEqual({ label: "a later role", hint: "" });
  });
});
