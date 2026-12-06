/**
 * The facts the notices state that come from `/meta` rather than the page:
 * the minimum age and its bands, and the sign-in providers on offer.
 */

import type { Meta } from "../../api/meta.js";

/** Each band the backend knows, by its youngest age and how it is said. */
const BANDS: Record<string, { youngest: number; words: string }> = {
  "16_17": { youngest: 16, words: "16 or 17" },
  "18_plus": { youngest: 18, words: "18 and over" },
};

/** The bands the backend sends that this build knows, youngest first. */
export function knownBands(meta: Meta): { id: string; youngest: number; words: string }[] {
  // Older documents lack the list. The backend's default minimum is 16, which accepts both bands.
  const ids = meta.auth.age_bands ?? ["16_17", "18_plus"];
  return ids
    .flatMap((id) => {
      const band = BANDS[id];
      return band ? [{ id, ...band }] : [];
    })
    .sort((a, b) => a.youngest - b.youngest);
}

/** The youngest age a contributor may be. */
export function minimumAge(meta: Meta): number {
  return knownBands(meta)[0]?.youngest ?? 18;
}

/** Whether members aged 16 or 17 may contribute, and so get the rules that apply to them. */
export function takesUnder18s(meta: Meta): boolean {
  return minimumAge(meta) < 18;
}

/** "16 or 17, or 18 and over", or "18 and over". */
export function ageBandWords(meta: Meta): string {
  // A band can hold "or" itself, so each is set off with a comma.
  return knownBands(meta)
    .map((band) => band.words)
    .join(", or ");
}

/** The labels of the outside sign-in providers on offer, not counting the emailed link. */
export function signInProviders(meta: Meta): string[] {
  return meta.auth.providers
    .filter((provider) => provider.enabled && provider.id !== "email")
    .map((provider) => provider.label);
}

/** Whether an emailed sign-in link is on offer. */
export function offersEmailLink(meta: Meta): boolean {
  return meta.auth.providers.some((provider) => provider.id === "email" && provider.enabled);
}
