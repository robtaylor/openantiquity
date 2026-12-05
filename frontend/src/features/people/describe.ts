/**
 * A person's page in words: what each contribution was, where each point
 * came from, and how long they have been a member. Built only from what the
 * server sent, with steps, evidence kinds and point reasons taken from
 * `/meta`.
 */

import type { Meta } from "../../api/meta.js";
import { BRITISH_TIME } from "../../ui/dates.js";
import { findById, labelOf, lowerFirst } from "../finding/describe.js";
import type { Contribution } from "./api.js";

/** "You added an aerial photo", "Commented", for the line under a finding. */
export function contributionWords(meta: Meta, item: Contribution, mine: boolean): string {
  switch (item.kind) {
    case "evidence": {
      const kind = item.subkind ? lowerFirst(labelOf(meta.vocab.evidence_kinds, item.subkind)) : "evidence";
      return `${mine ? "You added" : "Added"} ${/^[aeiou]/i.test(kind) ? "an" : "a"} ${kind}`;
    }
    case "comment":
      return mine ? "You commented" : "Commented";
    case "mention": {
      const kind = item.subkind ? lowerFirst(labelOf(meta.vocab.mention_kinds, item.subkind)) : "mention";
      return `${mine ? "You linked" : "Linked"} ${/^[aeiou]/i.test(kind) ? "an" : "a"} ${kind} about it`;
    }
    case "second_look":
      return "You took a second look";
  }
}

/** One entry of `vocab.point_reasons` stands for every `evidence_endorsed_<id>`, as the server names them. */
const ENDORSED_REASON = /^(evidence_endorsed)_\d+$/;

const TIER_REASON = /^tier_(.+)$/;

/**
 * Where a point came from, in a sentence, from its `reason`
 * (`services/reputation.py`): said to the person who got it, or for `"them"`
 * to a moderator reading about them. The server gives both in
 * `vocab.point_reasons`. Without them, as an older server gives none, a
 * tier is named from `vocab.tiers` and any other reason is its code spelt
 * out, with no id after it.
 */
export function pointWords(meta: Meta, reason: string, voice: "you" | "them" = "you"): string {
  const key = ENDORSED_REASON.exec(reason)?.[1] ?? reason;
  const known = findById(meta.vocab.point_reasons, key);
  if (known) return voice === "you" ? known.label : known.about;
  const tier = TIER_REASON.exec(reason)?.[1];
  if (tier !== undefined)
    return `${voice === "you" ? "Your" : "Their"} finding reached ${labelOf(meta.vocab.tiers, tier)}`;
  return key.replaceAll("_", " ");
}

/** "1 point", "2.5 points". */
export function pointsWords(points: number): string {
  const rounded = Math.round(points * 10) / 10;
  return `${rounded} ${rounded === 1 ? "point" : "points"}`;
}

const JOINED = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: BRITISH_TIME });

/** "Joined November 2026". */
export function joinedWords(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : `Joined ${JOINED.format(date)}`;
}
