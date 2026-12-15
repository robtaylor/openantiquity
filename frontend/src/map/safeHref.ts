/**
 * The checks every link drawn from data goes through. Plain TypeScript with
 * no JSX and no imports, so the browser tests' configuration
 * (`tsconfig.node.json`), which has no JSX, can type-check a module that
 * uses them, such as `features/problem/repository.ts`. This is their one
 * home: import them from here.
 */

/**
 * The address if it is an absolute http or https link, normalised, and
 * otherwise undefined. Anything from another service that becomes an `href`
 * goes through this, so a `javascript:` or `data:` address never does.
 */
export function safeHref(value: string | null | undefined): string | undefined {
  if (!value) return undefined;
  try {
    const url = new URL(value, "https://invalid.example/");
    // A relative address would resolve against the placeholder host above.
    if (url.hostname === "invalid.example") return undefined;
    return url.protocol === "https:" || url.protocol === "http:" ? url.href : undefined;
  } catch {
    return undefined;
  }
}

/** A link we may follow: an http(s) address as `safeHref` allows, or a path on this site. */
export function safeLinkHref(value: string | null | undefined): string | undefined {
  if (value && /^\/(?![/\\])/.test(value)) return value;
  return safeHref(value);
}
