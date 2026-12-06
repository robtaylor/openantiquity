/**
 * A person's page in words: what each contribution was, where each point
 * came from, and how long they have been a member. Built only from what the
 * server sent, with steps, evidence kinds and point reasons taken from
 * `/meta`.
 */

import type { Meta } from "../../api/meta.js";
import { labelOf, lowerFirst } from "../finding/describe.js";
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

/**
 * Where a point came from, in a sentence, from its `reason`
 * (`services/reputation.py`). The server gives the words in
 * `vocab.point_reasons`. A reason it gives none for, as an older server
 * gives none at all, is its code spelt out.
 */
export function pointWords(meta: Meta, reason: string): string {
  const reasons = meta.vocab.point_reasons ?? [];
  const key = ENDORSED_REASON.exec(reason)?.[1] ?? reason;
  return reasons.find((entry) => entry.id === key)?.label ?? reason.replaceAll("_", " ");
}

/** "1 point", "2.5 points". */
export function pointsWords(points: number): string {
  const rounded = Math.round(points * 10) / 10;
  return `${rounded} ${rounded === 1 ? "point" : "points"}`;
}

const JOINED = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric", timeZone: "UTC" });

/** "Joined November 2026". */
export function joinedWords(iso: string): string {
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? "" : `Joined ${JOINED.format(date)}`;
}
