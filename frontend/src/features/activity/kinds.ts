/**
 * The kinds of activity, grouped the way the feed's filter offers them. The
 * kinds are the API's `ActivityKind`; the groups and their names are
 * `/meta`'s `vocab.activity_groups`.
 */

import type { Meta } from "../../api/meta.js";
import type { ActivityKind } from "./api.js";

/** The kinds that are notifications to one person only, never in the feed (docs/architecture/activity.md). */
export const NOTIFICATION_ONLY = [
  "investigation_invitation",
  "keeping_offered",
  "keeper_gone",
  "shape_suggested",
  "suggestion_decided",
] as const satisfies readonly ActivityKind[];

export type FeedKind = Exclude<ActivityKind, (typeof NOTIFICATION_ONLY)[number]>;

/** Every kind the feed lists, which this build knows how to say. Typed so that a new kind in the schema doesn't build until it is here. */
const FEED_KINDS = {
  finding_created: true,
  tier_changed: true,
  state_changed: true,
  observation_added: true,
  evidence_added: true,
  followup_logged: true,
  comment_added: true,
  mention_added: true,
  investigation_published: true,
  shape_extended: true,
  keeper_changed: true,
} as const satisfies Record<FeedKind, true>;

/** A group of kinds the feed's filter offers as one choice. Its name and its kinds come from `/meta`. */
export interface KindGroup {
  id: string;
  label: string;
  kinds: FeedKind[];
}

/**
 * The groups the filter offers, as `/meta` names them, in its order. A kind
 * this build doesn't know is left out, and a group left with none isn't
 * offered, so a choice always asks for what it says. A server older than the
 * field names none, and the filter then offers no choice of kind.
 */
export function activityGroups(meta: Meta | null): KindGroup[] {
  const groups: KindGroup[] = [];
  for (const group of meta?.vocab.activity_groups ?? []) {
    const kinds = group.kinds.filter((kind): kind is FeedKind => Object.hasOwn(FEED_KINDS, kind));
    if (kinds.length > 0) groups.push({ id: group.id, label: group.label, kinds });
  }
  return groups;
}

/** The kinds to ask for, for the groups chosen. None chosen asks for every kind. */
export function kindsFor(groups: readonly KindGroup[], chosen: readonly string[]): FeedKind[] {
  return groups.filter((group) => chosen.includes(group.id)).flatMap((group) => group.kinds);
}

/** Whether this build knows a kind the server sent. */
export function isActivityKind(value: unknown): value is ActivityKind {
  return (
    typeof value === "string" &&
    (Object.hasOwn(FEED_KINDS, value) || (NOTIFICATION_ONLY as readonly string[]).includes(value))
  );
}
