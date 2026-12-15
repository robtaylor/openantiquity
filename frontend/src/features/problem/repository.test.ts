import { describe, expect, it } from "vitest";
import { metaFixture } from "../../test/fixtures/meta.js";
import { SOURCE_URL, sourceUrl } from "./repository.js";

describe("the address of the running site's source", () => {
  it("is the one the server gives", () => {
    expect(sourceUrl({ ...metaFixture.app, source_url: "https://example.org/fork" })).toBe("https://example.org/fork");
  });

  it("is the project's own from a server older than the field", () => {
    const { source_url: _left, ...older } = metaFixture.app;
    expect(sourceUrl(older)).toBe(SOURCE_URL);
  });

  it("is the address as the server gives it, not as a browser would write it", () => {
    // `PreviewBanner` adds `/pull/N` to it, so nothing may be added or changed.
    expect(sourceUrl({ ...metaFixture.app, source_url: "https://Example.org/fork" })).toBe("https://Example.org/fork");
    expect(sourceUrl({ ...metaFixture.app, source_url: "https://example.org" })).toBe("https://example.org");
  });

  it("is never an address that isn't a web address", () => {
    expect(sourceUrl({ ...metaFixture.app, source_url: "javascript:alert(1)" })).toBe(SOURCE_URL);
  });
});
