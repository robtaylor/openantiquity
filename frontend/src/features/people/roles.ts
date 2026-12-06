/**
 * What each role is called, and what it means in a sentence, from `/meta`'s
 * `vocab.roles`. A server older than the field gives none: a role is then
 * named by its id with no hint, which is true if plain.
 */

import type { RoleWords } from "../../api/meta.js";
import type { components } from "../../api/schema.js";
import { useMapStore } from "../../map/store.js";

export type Role = components["schemas"]["Role"];

/** The words for roles in the loaded `/meta`, or undefined from a server that gives none. */
export function useRoles(): readonly RoleWords[] | undefined {
  return useMapStore((state) => state.meta?.vocab.roles);
}

export function roleWords(roles: readonly RoleWords[] | undefined, role: string): { label: string; hint: string } {
  const known = roles?.find((entry) => entry.id === role);
  return known ? { label: known.label, hint: known.hint } : { label: role.replaceAll("_", " "), hint: "" };
}
