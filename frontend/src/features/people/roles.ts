/**
 * What each role is called, and what it means in a sentence, from `/meta`'s
 * `vocab.roles`. A server older than the field gives none: a role is then
 * named by its id with no hint, which is true if plain.
 */

import type { components } from "../../api/schema.js";
import { useMapStore } from "../../map/store.js";

export type Role = components["schemas"]["Role"];

export function roleWords(role: string): { label: string; hint: string } {
  const known = useMapStore.getState().meta?.vocab.roles?.find((entry) => entry.id === role);
  return known ? { label: known.label, hint: known.hint } : { label: role.replaceAll("_", " "), hint: "" };
}
