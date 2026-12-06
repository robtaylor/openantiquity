/**
 * Which parts of moderation a role opens. No route says these, so they are
 * copied from the server's checks in `services/moderation.py` and listed as a known gap in
 * docs/architecture/moderation.md. What a moderator may do to one person
 * comes from `GET /mod/users/{handle}` instead (`personActions.ts`).
 */

import type { Role } from "./api.js";

const ROLES: readonly Role[] = ["member", "trusted", "expert", "moderator", "admin"];

function asRole(role: string | null): Role | null {
  return ROLES.find((entry) => entry === role) ?? null;
}

/** Moderators and admins see `/mod` and moderate content. */
export function isModerator(role: string | null): boolean {
  const known = asRole(role);
  return known === "moderator" || known === "admin";
}

/** Admins alone see the markings without a keeper and remove them (Decision 0040). */
export function isAdmin(role: string | null): boolean {
  return asRole(role) === "admin";
}

/** Trusted members, archaeologists, moderators and admins approve photos (Decision 0009). */
export function mayApprovePhotos(role: string | null): boolean {
  const known = asRole(role);
  return known !== null && known !== "member";
}
