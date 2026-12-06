/**
 * Moderation in words: what a reported or acted-on thing is, what a
 * moderator did, and when a report is due. Built only from what the server
 * sent. Targets, actions, levels, tiers and report reasons are all named by
 * `/meta`.
 */

import type { Meta } from "../../api/meta.js";
import { findById, labelOf, levelWord } from "../finding/describe.js";
import { pointWords } from "../people/describe.js";
import { roleWords } from "../people/roles.js";
import type { Action, Report, Target, TargetKind } from "./api.js";

/** What a kind of target is called three ways, from `/meta`: "Comment", "a comment", "this comment". */
export interface TargetWords {
  label: string;
  phrase: string;
  /** The phrase with no article, to follow one of the sentence's own: "this comment", "The comment couldn't be hidden". */
  noun: string;
  thisPhrase: string;
}

/**
 * The words for a kind of target. A server older than the field, or a kind
 * it names no words for, is said by the kind's own id, which is true of
 * every kind and tells two kinds apart.
 */
function capitalised(kind: string): string {
  const words = kind.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function targetWords(meta: Meta | undefined, kind: TargetKind): TargetWords {
  const known = findById(meta?.vocab.moderation_targets, kind);
  if (known) {
    return {
      label: known.label,
      phrase: known.phrase,
      noun: known.phrase.replace(/^an? /, ""),
      thisPhrase: known.this_phrase,
    };
  }
  const noun = kind.replaceAll("_", " ");
  return { label: capitalised(kind), phrase: `the ${noun}`, noun, thisPhrase: `this ${noun}` };
}

/** What a target is, in a phrase: "a comment on Ring ditch by the long barrow", "the person QuietBarrow42". */
export function targetPhrase(meta: Meta | undefined, target: Target): string {
  if (target.kind === "user") return target.title ? `${target.title}` : "a person who has left";
  if (target.kind === "finding") return target.title ? `the finding “${target.title}”` : "a finding";
  if (target.kind === "investigation") return target.title ? `the investigation “${target.title}”` : "an investigation";
  const on = target.finding ? ` on “${target.finding.title}”` : "";
  return `${targetWords(meta, target.kind).phrase}${on}`;
}

/** Where a target is now, beside it: hidden, removed by its author, gone. */
export function targetState(target: Target): string | null {
  if (!target.exists) return "It no longer exists.";
  if (target.removed) return target.kind === "user" ? "They have deleted their account." : "Its author removed it.";
  if (target.hidden) return "Hidden by a moderator.";
  return null;
}

function text(value: unknown): string | null {
  return typeof value === "string" ? value : null;
}

/** What changed, from the action's data: "from Member to Trusted member", "from protected to open". */
function change(meta: Meta, action: Action): string | null {
  if (action.action === "remove_marking") return markingWords(action.data?.to_revision);
  const from = text(action.data?.from);
  const to = text(action.data?.to);
  if (from === null || to === null) return null;
  if (action.action === "change_role")
    return `from ${roleWords(meta.vocab.roles, from).label} to ${roleWords(meta.vocab.roles, to).label}`;
  if (action.action === "change_sensitivity") return `from ${levelWord(meta, from)} to ${levelWord(meta, to)}`;
  return null;
}

/** Where an admin put an orphaned marking back to: an earlier shape, or none. */
function markingWords(toRevision: unknown): string | null {
  if (toRevision === null) return "and removed its line or shape";
  return typeof toRevision === "number" ? `to its shape at revision ${toRevision}` : null;
}

/** What the log says the actor did, from `/meta`, or null when the server gives no words for it. */
function verbOf(meta: Meta, action: Action): string | null {
  const verb = findById(meta.vocab.moderation_actions, action.action)?.label ?? null;
  if (verb === null || action.action !== "resolve_report") return verb;
  const outcome = text(action.data?.outcome);
  return findById(meta.vocab.report_outcomes, outcome ?? "")?.label ?? verb;
}

/** One entry of the log in a sentence: "Ada Lovelace hid a comment on “Ring ditch”." */
export function actionSentence(meta: Meta, action: Action): string {
  const verb = verbOf(meta, action);
  const who = `${action.actor.display_name} ${verb ?? "acted on"} ${targetPhrase(meta, action.target)}`;
  const detail = verb === null ? null : change(meta, action);
  return `${who}${detail ? ` ${detail}` : ""}.`;
}

/** The reasons whose reports the law gives a deadline, from `/meta`. */
export function deadlineReasons(meta: Meta): string[] {
  return meta.vocab.report_reasons.filter((reason) => reason.due_hours !== null).map((reason) => reason.id);
}

export function reasonLabel(meta: Meta, reason: string): string {
  return labelOf(meta.vocab.report_reasons, reason);
}

const DUE = new Intl.DateTimeFormat("en-GB", {
  weekday: "short",
  day: "numeric",
  month: "short",
  hour: "2-digit",
  minute: "2-digit",
});

/** "Due by Fri 13 Nov, 14:00", or "Overdue since …" once that has passed. */
export function dueWords(report: Pick<Report, "due_at">, now: number = Date.now()): string | null {
  if (report.due_at === null) return null;
  const due = new Date(report.due_at);
  if (Number.isNaN(due.getTime())) return null;
  return due.getTime() < now ? `Overdue since ${DUE.format(due)}` : `Due by ${DUE.format(due)}`;
}

/**
 * The open reports in the order to read them: those with a legal deadline
 * first, soonest due first, then the rest oldest first, each report once.
 */
export function queueOrder(urgent: readonly Report[], rest: readonly Report[]): Report[] {
  const first = [...urgent]
    .filter((report) => report.due_at !== null)
    .sort((a, b) => (a.due_at ?? "").localeCompare(b.due_at ?? "") || a.id - b.id);
  const seen = new Set(first.map((report) => report.id));
  return [...first, ...rest.filter((report) => !seen.has(report.id))];
}

/** "A, B and C". */
function listWords(items: readonly string[]): string {
  if (items.length <= 1) return items.join("");
  return `${items.slice(0, -1).join(", ")} and ${items.at(-1)}`;
}

/**
 * Where one source of a member's points came from, for a moderator: the
 * steps their finding reached together in one sentence, then each other
 * reason. Said of them, not to them.
 */
export function pointSourceWords(meta: Meta, reasons: readonly string[]): string[] {
  // In the ladder's order, whatever order the server lists them in.
  const rank = (tier: string): number => {
    const at = meta.vocab.tiers.findIndex((known) => known.id === tier);
    return at === -1 ? meta.vocab.tiers.length : at;
  };
  const steps = reasons
    .flatMap((reason) => {
      const tier = /^tier_(.+)$/.exec(reason)?.[1];
      return tier === undefined ? [] : [tier];
    })
    .sort((a, b) => rank(a) - rank(b))
    .map((tier) => labelOf(meta.vocab.tiers, tier));
  const others = reasons
    .filter((reason) => !reason.startsWith("tier_"))
    .map((reason) => pointWords(meta, reason, "them"));
  return [...(steps.length > 0 ? [`Their finding reached ${listWords(steps)}`] : []), ...others];
}
