/**
 * The kinds of help on offer, so people can pick the sort of work they like
 * (docs/DESIGN.md, "Five minutes at a time"): second looks, one kind for
 * each strand of desk evidence (old maps, aerial photos, heritage records
 * and so on), going to look on the ground, and finding it on record.
 *
 * The strands, their evidence kinds, which steps a second look meets and
 * the words for each step code come from `/meta` (`vocab.next_steps`, read
 * through `finding/describe.ts`, whose `isAnswerStep` decides which steps
 * are blind). The server sends the steps grouped by code, counts the
 * evidence step's findings by each strand they lack, and lists one strand's
 * findings (`GET /review/tasks`). What each kind of helper is called, such
 * as "Map detectives", and what the work is come from `/meta`'s
 * `vocab.help_kinds`. A server older than the field, or a kind it names no
 * helper for, is worded by what `/meta` already says of the work: the first
 * kind of evidence in a strand, or the step's own label and description.
 * The icons are the interface's own.
 */

import {
  BookOpen,
  Eye,
  Footprints,
  HandHelping,
  Layers,
  Link2,
  type LucideIcon,
  Map as MapIcon,
  Plane,
  ScrollText,
} from "lucide-react";
import type { Meta } from "../../api/meta.js";
import { isAnswerStep, stepRule } from "../finding/describe.js";
import { findingStepPath } from "../finding/stepLink.js";
import type { TaskGroup, TaskItem } from "./api.js";

export interface HelpKind {
  /** Its address under `/help/`. */
  id: string;
  /** What the people who do it are called, such as "Map detectives". */
  name: string;
  /** What the work is, in a sentence. */
  line: string;
  /** The server's step code. Second looks have several, and use the queue instead. */
  code: string;
  /** The evidence strand, for a kind of desk evidence. */
  strand: string | null;
  /** Done blind, through the second-look queue, never from a list that names the finding. */
  blind: boolean;
  icon: LucideIcon;
}

export const SECOND_LOOK_KIND = "second-look";

const EVIDENCE_STEP = "need_strand";

/** What each kind of help is drawn with, by its address. Any other is drawn with a helping hand. */
const ICONS: Record<string, LucideIcon> = {
  [SECOND_LOOK_KIND]: Eye,
  lidar: Layers,
  aerial: Plane,
  historic_map: MapIcon,
  records: Link2,
  literature: BookOpen,
  need_ground: Footprints,
  need_official: ScrollText,
};

/** The step codes that are a kind of help of their own, after the strands, in the order offered. */
const FIELD_CODES = ["need_ground", "need_official"];

/** The step a second look is asked for, which `/meta` words when the server names no helper. */
const SECOND_LOOK_CODE = "need_observers";

/** The id `vocab.help_kinds` gives second looks. */
const SECOND_LOOK_HELPER = "second_look";

function iconFor(id: string): LucideIcon {
  return ICONS[id] ?? HandHelping;
}

function helper(meta: Meta, id: string): { name: string; line: string } | undefined {
  const known = meta.vocab.help_kinds?.find((entry) => entry.id === id);
  return known ? { name: known.name, line: known.line } : undefined;
}

/** "need_photo" becomes "Need photo", for a step code even `/meta` has no words for. */
function codeName(code: string): string {
  const words = code.replaceAll("_", " ");
  return words.charAt(0).toUpperCase() + words.slice(1);
}

function secondLookKind(meta: Meta): HelpKind {
  const rule = stepRule(meta, SECOND_LOOK_CODE);
  const words = helper(meta, SECOND_LOOK_HELPER) ?? {
    name: rule?.label ?? "Second looks",
    line: rule?.description ?? "",
  };
  return {
    id: SECOND_LOOK_KIND,
    ...words,
    code: SECOND_LOOK_CODE,
    strand: null,
    blind: true,
    icon: iconFor(SECOND_LOOK_KIND),
  };
}

/** Every kind of help, in the order offered, including kinds that have nothing waiting just now. */
export function helpKinds(meta: Meta, groups: readonly TaskGroup[]): HelpKind[] {
  const kinds: HelpKind[] = [secondLookKind(meta)];
  // The strands of the evidence step, in the vocabulary's order.
  const wanted = stepRule(meta, EVIDENCE_STEP)?.evidence_kinds ?? [];
  const strands: string[] = [];
  for (const kind of meta.vocab.evidence_kinds) {
    if (wanted.includes(kind.id) && !strands.includes(kind.strand)) strands.push(kind.strand);
  }
  for (const strand of strands) {
    const first = meta.vocab.evidence_kinds.find((kind) => kind.strand === strand);
    const words = helper(meta, strand) ?? { name: first?.label ?? codeName(strand), line: first?.hint ?? "" };
    kinds.push({ id: strand, ...words, code: EVIDENCE_STEP, strand, blind: false, icon: iconFor(strand) });
  }
  for (const code of FIELD_CODES) kinds.push(codeKind(meta, code));
  // A step this build has no entry for still gets listed, in /meta's words.
  for (const group of groups) {
    if (isAnswerStep(meta, group.code) || kinds.some((kind) => kind.code === group.code)) continue;
    kinds.push(codeKind(meta, group.code, group.items.find((item) => item.step)?.step?.prompt));
  }
  return kinds;
}

/** Step codes as the server writes them, such as `need_ground`. */
const STEP_CODE = /^need_[a-z_]+$/;

/**
 * A kind for a step code, in the server's words for the helper where it gives
 * them, and in `/meta`'s words for the step where it doesn't. A page left
 * open across a deploy can meet a code its `/meta` doesn't name either,
 * which is named from the code, with the task's own prompt.
 */
export function codeKind(meta: Meta, code: string, prompt?: string): HelpKind {
  const rule = stepRule(meta, code);
  const words = helper(meta, code) ?? {
    name: rule?.label ?? codeName(code),
    line: rule?.description ?? prompt ?? "Findings that need this next.",
  };
  return { id: code, ...words, code, strand: null, blind: false, icon: iconFor(code) };
}

/**
 * The kind an address names: one of ours, or a step code this build has no
 * entry for, which `/meta` lists or which looks like one.
 */
export function kindFromAddress(meta: Meta, id: string): HelpKind | null {
  const known = findKind(helpKinds(meta, []), id);
  if (known) return known;
  const code = stepRule(meta, id) !== undefined || STEP_CODE.test(id);
  return code && !isAnswerStep(meta, id) ? codeKind(meta, id) : null;
}

export function findKind(kinds: readonly HelpKind[], id: string): HelpKind | undefined {
  return kinds.find((kind) => kind.id === id);
}

/**
 * The tasks of this kind among those loaded: for a strand, the pages the
 * server sent for that strand alone. Second looks are never listed by their
 * finding.
 */
export function kindTasks(kind: HelpKind, groups: readonly TaskGroup[]): TaskItem[] {
  if (kind.blind) return [];
  const items = groups.filter((group) => group.code === kind.code).flatMap((group) => group.items);
  // Only a step that names its finding is listed, however the server groups it.
  return items.filter((item) => item.finding !== null && item.step !== null);
}

/**
 * How many findings want this kind of help, as the server counts them: a
 * whole group's total, or for a strand the evidence group's count of the
 * findings lacking it. Second looks count the busiest of their groups,
 * because one finding can want several of them at once.
 */
export function kindCount(meta: Meta, kind: HelpKind, groups: readonly TaskGroup[]): number {
  if (kind.blind) {
    return Math.max(0, ...groups.filter((group) => isAnswerStep(meta, group.code)).map((group) => group.total));
  }
  const group = groups.find((each) => each.code === kind.code);
  if (!group) return 0;
  if (kind.strand === null) return group.total;
  return group.strands.find((each) => each.strand === kind.strand)?.total ?? 0;
}

export function countWords(count: number): string {
  if (count === 0) return "Nothing waiting";
  return `${count} ${count === 1 ? "finding" : "findings"}`;
}

/** A task's finding, opened with the form for this kind of work ready. */
export function taskPath(kind: HelpKind, item: TaskItem): string {
  return findingStepPath(item.public_id, item.code, kind.strand);
}
