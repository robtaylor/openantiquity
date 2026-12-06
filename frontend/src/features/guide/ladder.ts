/**
 * The confidence ladder's rules in plain words, for the guide, with every
 * number taken from `/meta`'s `ladder` (the engine's thresholds) and every
 * step and state named by `/meta`'s labels. Nothing here holds a threshold,
 * so the guide says what the server decides by. A step or state this build
 * has no words for is passed over, and one `/meta` doesn't list isn't shown.
 */

import type { Meta } from "../../api/meta.js";
import { listWords } from "../../ui/listWords.js";
import { labelOf } from "../finding/describe.js";

const NUMBER = new Intl.NumberFormat("en-GB", { maximumFractionDigits: 2 });

/** A weight or a count as a short number: "2", "1.5". */
export function numberWords(value: number): string {
  return NUMBER.format(value);
}

/**
 * A share between 0 and 1: "2 in 3" when it is that fraction exactly, and
 * a percentage otherwise, so 0.33 is never passed off as a third.
 */
export function shareWords(share: number): string {
  for (let whole = 2; whole <= 10; whole += 1) {
    const part = Math.round(share * whole);
    if (part > 0 && Math.abs(part / whole - share) < 1e-9) return `${part} in ${whole}`;
  }
  return `${NUMBER.format(share * 100)}%`;
}

const SMALL_COUNTS = ["none", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine"];

/** A count of people or kinds, in words under ten: "two", "12". */
export function smallCountWords(value: number): string {
  return (Number.isInteger(value) && SMALL_COUNTS[value]) || numberWords(value);
}

/**
 * Two shares in one sentence, written alike: both as fractions when both
 * are one exactly, and otherwise both as percentages, rounded to whole ones.
 */
export function shareRangeWords(low: number, high: number): [string, string] {
  const fractions: [string, string] = [shareWords(low), shareWords(high)];
  if (fractions.every((words) => !words.endsWith("%"))) return fractions;
  const percent = (share: number) => `${Math.round(share * 100)}%`;
  return [percent(low), percent(high)];
}

/** How many times one weight is another: "twice", "3 times". */
export function timesWords(value: number): string {
  return value === 2 ? "twice" : `${numberWords(value)} times`;
}

/** Whose answer each weight in `ladder.weights` is, in the order the guide names them. */
const WHOSE: readonly [keyof Meta["ladder"]["weights"], string][] = [
  ["member", "a member's"],
  ["trusted", "a trusted member's"],
  ["expert", "an archaeologist's"],
  ["moderator", "a moderator's"],
  ["admin", "an admin's"],
];

/**
 * "A member's answer counts for 1, a trusted member's, a moderator's or an
 * admin's for 1.5 and an archaeologist's for 3." Every role `ladder.weights`
 * gives is named: beside the role whose weight it shares, or with its own
 * weight when it shares none. A server older than `moderator` and `admin`
 * gives neither, and they aren't named.
 */
export function weightWords(meta: Meta): string {
  const groups: { weight: number; whose: string[] }[] = [];
  for (const [role, whose] of WHOSE) {
    const weight = meta.ladder.weights[role];
    if (weight === undefined) continue;
    const group = groups.find((each) => each.weight === weight);
    if (group) group.whose.push(whose);
    else groups.push({ weight, whose: [whose] });
  }
  const parts = groups.map(({ weight, whose }, index) => {
    const people = listWords(whose, "or");
    return index === 0
      ? `${people.charAt(0).toUpperCase()}${people.slice(1)} answer counts for ${numberWords(weight)}`
      : `${people} for ${numberWords(weight)}`;
  });
  return `${listWords(parts, "and")}.`;
}

export interface RuleWords {
  id: string;
  label: string;
  /** What it takes, with the server's numbers. */
  words: string;
}

type Words = (meta: Meta, label: (id: string) => string) => string;

/** What each step above the first needs, by tier id. */
const TIER_WORDS: Record<string, Words> = {
  seen: ({ ladder: { seen } }) =>
    `Yes answers from other people add up to ${numberWords(seen.weight)} or more, from at least ${smallCountWords(seen.observers)} people, and are at least ${shareWords(seen.ratio)} of the weight of every answer.`,
  corroborated: ({ ladder: { corroborated: rule, evidence } }, label) =>
    `${label("seen")}, and at least ${smallCountWords(rule.strands)} kinds of evidence at the desk support it, each added by someone other than the finder or endorsed by someone whose answer counts for at least ${numberWords(evidence.endorsement_weight)}. Answers naming what it is add up to ${numberWords(rule.class_support)} or more, and at least ${shareWords(rule.class_agreement)} of that weight, from at least ${smallCountWords(rule.class_people)} people, names the same thing.`,
  probable: (meta, label) => {
    const { probable } = meta.ladder;
    const checks = listWords(
      meta.vocab.checks.map((check) => `“${check.question}”`),
      "and",
    );
    return `${label("corroborated")}, and each check is cleared${checks ? `: ${checks}` : ""}. A check is cleared when the answers of people who can see the feature and say no to its question add up to ${numberWords(probable.check_weight)} or more, and to more than ${timesWords(probable.check_margin)} the weight of those who explain the feature that way. It also needs a yes from a trusted member or an archaeologist, or yes answers adding up to ${numberWords(probable.seen_without_reviewer)}.`;
  },
  ground_checked: ({ ladder: { evidence } }) =>
    `A visit or survey that supports it, endorsed by someone else whose answer counts for at least ${numberWords(evidence.endorsement_weight)}, or added by a trusted member or an archaeologist. It needn't have climbed the steps below.`,
};

/** What puts a finding in each state other than open and withdrawn, by state id. */
const STATE_WORDS: Record<string, Words> = {
  known: ({ ladder: { evidence } }) =>
    `The link to the record adds up to ${numberWords(evidence.known_weight)} or more, counting whoever linked it and everyone who endorsed the link.`,
  disputed: ({ ladder: { disputed } }) => {
    const [low, high] = shareRangeWords(disputed.ratio_low, disputed.ratio_high);
    return `Yes and no answers each add up to ${numberWords(disputed.weight)} or more, and yes is more than ${low} and less than ${high} of the weight. Evidence pointing both ways disputes it too.`;
  },
  ruled_out: ({ ladder: { ruled_out: rule } }) =>
    `No answers add up to ${numberWords(rule.unseen)} or more and yes is at most ${shareWords(rule.ratio)} of the weight, or one explanation adds up to ${numberWords(rule.explanation)} or more and to more than the yes answers.`,
};

function rulesOf(meta: Meta, list: ReadonlyArray<{ id: string; label: string }>, words: Record<string, Words>) {
  const label = (id: string) => labelOf(meta.vocab.tiers, id);
  return list.flatMap((entry): RuleWords[] => {
    const say = words[entry.id];
    return say ? [{ id: entry.id, label: entry.label, words: say(meta, label) }] : [];
  });
}

/** What each step `/meta` lists needs, in the ladder's order, for the steps this build has words for. */
export function ladderRules(meta: Meta): RuleWords[] {
  return rulesOf(meta, meta.vocab.tiers, TIER_WORDS);
}

/** What puts a finding in each state `/meta` lists that this build has words for. */
export function stateRules(meta: Meta): RuleWords[] {
  return rulesOf(meta, meta.vocab.states, STATE_WORDS);
}
