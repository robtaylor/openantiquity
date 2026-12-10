/**
 * What a moderator is offered for one person, from what `GET
 * /mod/users/{handle}` says this moderator may do: the roles they may give,
 * whether they may ban or lift a ban, and why each other thing isn't
 * allowed, grouped by the reason. The server decides every one of them, and
 * gives each refusal's words with its code (`services.actions.person_actions`).
 */

import type { RoleWords } from "../../api/meta.js";
import { listWords } from "../../ui/listWords.js";
import { lowerFirst } from "../finding/describe.js";
import { roleWords } from "../people/roles.js";
import type { ModPerson } from "./api.js";

export interface Refusal {
  /** What isn't allowed, such as "Moderator or admin", or null when it is everything. */
  what: string | null;
  why: string;
}

export interface PersonOffer {
  /** The roles this moderator may give them, in the order the server lists them. */
  roles: string[];
  /** The ban this moderator may set or lift, or null for neither. */
  ban: "ban" | "unban" | null;
  /** Each thing that isn't allowed, grouped by why, in the order they come. */
  refusals: Refusal[];
}

/**
 * Refusals that need no sentence: the role they have now, and the ban that
 * is already as it would be made, since the other one is what is offered.
 */
const UNSAID = new Set(["current_role", "already_banned", "not_banned"]);

/** What a refusal says when the server gives no words for it. */
const UNEXPLAINED = "OpenAntiquity doesn't allow this just now.";

/** "Member, trusted member or archaeologist". */
function whatWords(names: readonly string[]): string {
  return listWords(
    names.map((name, index) => (index === 0 ? name : lowerFirst(name))),
    "or",
  );
}

export function personOffer(person: ModPerson, roleVocab: readonly RoleWords[] | undefined): PersonOffer {
  const { actions } = person;
  const roles = Object.entries(actions.roles);
  const banAction = person.banned ? actions.unban : actions.ban;
  const refused: Array<{ what: string; why: string }> = [];
  if (!banAction.allowed && !UNSAID.has(banAction.reason ?? "")) {
    refused.push({ what: person.banned ? "Lift the ban" : "Ban", why: banAction.message ?? UNEXPLAINED });
  }
  for (const [role, action] of roles) {
    if (!action.allowed && !UNSAID.has(action.reason ?? ""))
      refused.push({ what: roleWords(roleVocab, role).label, why: action.message ?? UNEXPLAINED });
  }

  const groups = new Map<string, string[]>();
  for (const { what, why } of refused) groups.set(why, [...(groups.get(why) ?? []), what]);
  const allowedRoles = roles.filter(([, action]) => action.allowed).map(([role]) => role);
  const ban = banAction.allowed ? (person.banned ? "unban" : "ban") : null;
  const everything = groups.size === 1 && allowedRoles.length === 0 && ban === null;
  return {
    roles: allowedRoles,
    ban,
    refusals: [...groups].map(([why, names]) => ({ what: everything ? null : whatWords(names), why })),
  };
}
