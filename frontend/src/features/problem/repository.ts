import type { Meta } from "../../api/meta.js";
import { safeHref } from "../../map/safeHref.js";

/**
 * Where OpenAntiquity's code and its issues are kept: a public repository on
 * GitHub (Decision 0026). The server says where the running site's source is
 * (`/meta`'s `app.source_url`), and this is only what `sourceUrl` falls back
 * to for a server older than that field.
 */
export const SOURCE_URL = "https://github.com/robtaylor/openantiquity";

/**
 * Where the source of the running site is, as the server gives it. The project
 * is AGPL, so this is the address a person is offered for it. A server older
 * than the field, or one that sends something that isn't a web address, gets
 * `SOURCE_URL`.
 */
export function sourceUrl(app: Meta["app"]): string {
  const given = app.source_url;
  // As given, not as `safeHref` normalises it: `PreviewBanner` adds `/pull/N` to it.
  return given !== undefined && safeHref(given) !== undefined ? given : SOURCE_URL;
}

/** The project's own issues, which a fork's copy still reports to. */
export const ISSUES_URL = `${SOURCE_URL}/issues`;
/** GitHub's form for a new issue, which takes `title` and `body` from its address. */
export const NEW_ISSUE_URL = `${ISSUES_URL}/new`;

/** A commit as it is usually shown: its first seven characters. */
export function shortCommit(commit: string): string {
  return commit.slice(0, 7);
}
