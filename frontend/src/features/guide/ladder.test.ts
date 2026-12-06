import { describe, expect, it } from "vitest";
import type { Meta } from "../../api/meta.js";
import { metaFixture } from "../../test/fixtures/meta.js";
import {
  ladderRules,
  numberWords,
  shareRangeWords,
  shareWords,
  smallCountWords,
  stateRules,
  timesWords,
  weightWords,
} from "./ladder.js";

function withLadder(change: (ladder: Meta["ladder"]) => void): Meta {
  const meta = structuredClone(metaFixture);
  change(meta.ladder);
  return meta;
}

const ruleFor = (meta: Meta, id: string) => ladderRules(meta).find((rule) => rule.id === id)?.words;
const stateFor = (meta: Meta, id: string) => stateRules(meta).find((rule) => rule.id === id);

describe("numbers in words", () => {
  it("writes a weight as a short number", () => {
    expect(numberWords(2)).toBe("2");
    expect(numberWords(1.5)).toBe("1.5");
    expect(numberWords(7)).toBe("7");
  });

  it("writes a share as a fraction when it is one, and as a percentage when it isn't", () => {
    expect(shareWords(2 / 3)).toBe("2 in 3");
    expect(shareWords(0.5)).toBe("1 in 2");
    expect(shareWords(0.75)).toBe("3 in 4");
    // 0.33 is not a third: a share of exactly a third is above it, so it is never called one.
    expect(shareWords(0.33)).toBe("33%");
    expect(shareWords(0.125)).toBe("1 in 8");
    expect(shareWords(0.155)).toBe("15.5%");
  });

  it("writes a count under ten in words", () => {
    expect(smallCountWords(2)).toBe("two");
    expect(smallCountWords(9)).toBe("nine");
    expect(smallCountWords(10)).toBe("10");
    expect(smallCountWords(2.5)).toBe("2.5");
  });

  it("writes two shares in one sentence alike, as fractions only when both are", () => {
    expect(shareRangeWords(1 / 3, 2 / 3)).toEqual(["1 in 3", "2 in 3"]);
    expect(shareRangeWords(0.33, 2 / 3)).toEqual(["33%", "67%"]);
  });

  it("writes a margin of two as twice", () => {
    expect(timesWords(2)).toBe("twice");
    expect(timesWords(3)).toBe("3 times");
    expect(timesWords(1.5)).toBe("1.5 times");
  });

  it("says what each kind of person counts for, from /meta", () => {
    expect(weightWords(metaFixture)).toBe(
      "A member's answer counts for 1, a trusted member's, a moderator's or an admin's for 1.5 and an archaeologist's for 3.",
    );
    const heavier = withLadder((ladder) => {
      Object.assign(ladder.weights, { trusted: 2, expert: 4, moderator: undefined, admin: undefined });
    });
    expect(weightWords(heavier)).toBe(
      "A member's answer counts for 1, a trusted member's for 2 and an archaeologist's for 4.",
    );
  });

  it("names moderators and admins beside the role they weigh as, when /meta gives their weights", () => {
    const named = withLadder((ladder) => {
      Object.assign(ladder.weights, { moderator: 1.5, admin: 1.5 });
    });
    expect(weightWords(named)).toBe(
      "A member's answer counts for 1, a trusted member's, a moderator's or an admin's for 1.5 and an archaeologist's for 3.",
    );
    const heavy = withLadder((ladder) => {
      Object.assign(ladder.weights, { moderator: 3, admin: 1.5 });
    });
    expect(weightWords(heavy)).toBe(
      "A member's answer counts for 1, a trusted member's or an admin's for 1.5 and an archaeologist's or a moderator's for 3.",
    );
  });

  it("names every role /meta weighs, beside a member or with a weight of its own", () => {
    const asMember = withLadder((ladder) => {
      Object.assign(ladder.weights, { moderator: 1, admin: 1.5 });
    });
    expect(weightWords(asMember)).toBe(
      "A member's or a moderator's answer counts for 1, a trusted member's or an admin's for 1.5 and an archaeologist's for 3.",
    );
    const alone = withLadder((ladder) => {
      Object.assign(ladder.weights, { moderator: 2, admin: 2 });
    });
    expect(weightWords(alone)).toBe(
      "A member's answer counts for 1, a trusted member's for 1.5, an archaeologist's for 3 and a moderator's or an admin's for 2.",
    );
  });
});

describe("what each step needs", () => {
  it("states the real thresholds for each step", () => {
    expect(ruleFor(metaFixture, "seen")).toBe(
      "Yes answers from other people add up to 2 or more, from at least two people, and are at least 2 in 3 of the weight of every answer.",
    );
    expect(ruleFor(metaFixture, "corroborated")).toBe(
      "Seen by others, and at least two kinds of evidence at the desk support it, each added by someone other than the finder or endorsed by someone whose answer counts for at least 1. Answers naming what it is add up to 2 or more, and at least 2 in 3 of that weight, from at least two people, names the same thing.",
    );
    expect(ruleFor(metaFixture, "probable")).toBe(
      "Corroborated, and each check is cleared: “Could it be modern?”, “Could it be natural?” and “Could it be a fault in the data?”. A check is cleared when the answers of people who can see the feature and say no to its question add up to 2 or more, and to more than twice the weight of those who explain the feature that way. It also needs a yes from a trusted member or an archaeologist, or yes answers adding up to 7.",
    );
    expect(ruleFor(metaFixture, "ground_checked")).toBe(
      "A visit or survey that supports it, endorsed by someone else whose answer counts for at least 1, or added by a trusted member or an archaeologist. It needn't have climbed the steps below.",
    );
    expect(ruleFor(metaFixture, "spotted")).toBeUndefined();
  });

  it("follows the numbers /meta gives, never its own", () => {
    const stricter = withLadder((ladder) => {
      ladder.seen = { weight: 3, observers: 3, ratio: 0.75 };
      ladder.corroborated.strands = 3;
      ladder.probable.seen_without_reviewer = 9;
    });
    expect(ruleFor(stricter, "seen")).toBe(
      "Yes answers from other people add up to 3 or more, from at least three people, and are at least 3 in 4 of the weight of every answer.",
    );
    expect(ruleFor(stricter, "corroborated")).toMatch(/at least three kinds of evidence/);
    expect(ruleFor(stricter, "probable")).toMatch(/adding up to 9\.$/);
  });

  it("names each step and state by /meta's label, and passes over one it has no words for", () => {
    const meta = structuredClone(metaFixture);
    meta.vocab.tiers.push({
      id: "scheduled",
      label: "Scheduled",
      description: "Now protected by law.",
      base_score: 100,
    });
    expect(ladderRules(meta).map((rule) => rule.id)).toEqual(["seen", "corroborated", "probable", "ground_checked"]);
    meta.vocab.tiers = meta.vocab.tiers.map((tier) => (tier.id === "seen" ? { ...tier, label: "Seen" } : tier));
    expect(ruleFor(meta, "corroborated")).toMatch(/^Seen, and at least two/);
    // A step /meta no longer lists has no rule shown.
    meta.vocab.tiers = meta.vocab.tiers.filter((tier) => tier.id !== "probable");
    expect(ruleFor(meta, "probable")).toBeUndefined();
  });

  it("says how a finding leaves the ladder or matches a record, in /meta's numbers", () => {
    expect(stateFor(metaFixture, "known")).toEqual({
      id: "known",
      label: "Matches a known record",
      words:
        "The link to the record adds up to 2 or more, counting whoever linked it and everyone who endorsed the link.",
    });
    expect(stateFor(metaFixture, "disputed")?.words).toBe(
      "Yes and no answers each add up to 2 or more, and yes is more than 33% and less than 67% of the weight. Evidence pointing both ways disputes it too.",
    );
    expect(stateFor(metaFixture, "ruled_out")?.words).toBe(
      "No answers add up to 3 or more and yes is at most 33% of the weight, or one explanation adds up to 3 or more and to more than the yes answers.",
    );
    expect(stateFor(metaFixture, "ruled_out")?.label).toBe("Explained");
    const meta = structuredClone(metaFixture);
    meta.vocab.states = meta.vocab.states.filter((state) => state.id !== "disputed");
    expect(stateRules(meta).map((rule) => rule.id)).toEqual(["known", "ruled_out"]);
  });
});
