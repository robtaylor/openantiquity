import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { metaFixture } from "../../test/fixtures/meta.js";
import { targetFixture } from "../../test/fixtures/people.js";
import { TargetSummary } from "./TargetSummary.js";

describe("TargetSummary", () => {
  it("links a web address", () => {
    render(
      <MemoryRouter>
        <TargetSummary meta={metaFixture} target={targetFixture({ url: "https://example.org/page" })} />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: "https://example.org/page" })).toHaveAttribute(
      "href",
      "https://example.org/page",
    );
  });

  it("heads a target with the server's name for its kind, or a plain one from an older server", () => {
    const zzz = structuredClone(metaFixture);
    zzz.vocab.moderation_targets = [
      { id: "comment", label: "Zzz comment", phrase: "a zzz comment", this_phrase: "this zzz comment" },
    ];
    const { unmount } = render(
      <MemoryRouter>
        <TargetSummary meta={zzz} target={targetFixture()} />
      </MemoryRouter>,
    );
    expect(screen.getByText("Zzz comment")).toBeInTheDocument();
    unmount();
    const { moderation_targets: _targets, ...vocab } = metaFixture.vocab;
    render(
      <MemoryRouter>
        <TargetSummary meta={{ ...metaFixture, vocab }} target={targetFixture({ kind: "user" })} />
      </MemoryRouter>,
    );
    // The old word for a person was "Person"; an older server gives the kind's own id.
    expect(screen.getByText("User")).toBeInTheDocument();
  });

  it.each(["javascript:alert(1)", "data:text/html,<script>alert(1)</script>", "vbscript:x", "/relative"])(
    "shows %s as words a moderator can't follow",
    (url) => {
      const { container } = render(
        <MemoryRouter>
          <TargetSummary meta={metaFixture} target={targetFixture({ url })} />
        </MemoryRouter>,
      );
      expect(screen.getByText(url)).toBeInTheDocument();
      expect(container.querySelector(`a[href="${CSS.escape(url)}"]`)).toBeNull();
      expect([...container.querySelectorAll("a")].map((a) => a.getAttribute("href"))).not.toContain(url);
    },
  );
});
