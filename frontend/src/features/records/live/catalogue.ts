import type { LiveSourceOut } from "../api.js";
import { type LiveReading, MAX_LIVE_RECORDS, READABLE_FORMATS } from "./parse.js";

/**
 * The live sources (Decision 0007): indexes we may not store, which the
 * visitor's own browser asks when they look at an area. The server's
 * catalogue says how to ask each one. This turns a catalogue entry into a
 * request for one area, and leaves out the entries this browser can't use:
 * ones that ask for a single record rather than an area, ones whose address
 * isn't a secure web address on someone else's server, ones whose answer
 * it has no reader for, and ones it can't credit (see `creditableOnScreen`).
 */

export interface LiveSource extends LiveReading {
  key: string;
  name: string;
  publisher: string;
  /** The credit to show beside its records, as the server gives it. */
  credit: string;
  /** The licence to show with the credit, as the server gives it. */
  licence: string | null;
  /**
   * Where the credit must be shown: `layer`, once for the source wherever its
   * records are listed, or `record`, beside each record. The server takes it
   * as `record` where the research didn't say, and so does this.
   */
  creditPlacement: "layer" | "record";
  /** The publisher's home page, where the catalogue names one. */
  homepage: string | null;
  coverage: string;
  /** "area" fills a box, "point" the centre of the view. */
  query: "area" | "point";
  pattern: string;
  /** How to link one record to its page on the publisher's site, with `{field}` placeholders. */
  linkTemplate: string;
  /** The query parameter that caps how many records the source sends, and the most it allows. */
  limitParam: string | null;
  maxLimit: number | null;
  /** The source is asked nothing while the map is zoomed out further than this. */
  minZoom: number;
}

/** West, south, east and north edges of the view, and its centre, in degrees. */
export interface LiveArea {
  west: number;
  south: number;
  east: number;
  north: number;
}

const AREA_PLACEHOLDERS = ["{west}", "{south}", "{east}", "{north}"];
const POINT_PLACEHOLDERS = ["{lat}", "{lon}"];
const ALL_PLACEHOLDERS = [...AREA_PLACEHOLDERS, ...POINT_PLACEHOLDERS];

export class LiveCatalogueError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "LiveCatalogueError";
  }
}

function queryKind(pattern: string): LiveSource["query"] | null {
  // Anything else in braces, such as a record id, can't be filled in from a view.
  const rest = ALL_PLACEHOLDERS.reduce((text, placeholder) => text.replaceAll(placeholder, ""), pattern);
  if (/[{}]/.test(rest)) return null;
  if (AREA_PLACEHOLDERS.every((placeholder) => pattern.includes(placeholder))) return "area";
  if (POINT_PLACEHOLDERS.every((placeholder) => pattern.includes(placeholder))) return "point";
  return null;
}

/**
 * True when a live source's records can be shown with the credit Decision
 * 0007 asks for: the server marks it shown and gives the credit to show, and
 * the catalogue says how to link each record to its page. The server leaves
 * out every source it doesn't show, so this only guards against an older or
 * a misconfigured server.
 */
export function creditableOnScreen(item: Pick<LiveSourceOut, "shown" | "credit" | "link_template">): boolean {
  return item.shown && Boolean(item.credit?.trim()) && Boolean(item.link_template?.trim());
}

/** The catalogue entry as a source this browser can ask, or null when it can't. */
export function liveSourceFrom(item: LiveSourceOut): LiveSource | null {
  if (!creditableOnScreen(item) || item.credit === null || item.link_template === null) return null;
  if (!READABLE_FORMATS.has(item.answer_format)) return null;
  const query = queryKind(item.query_pattern);
  // The catalogue names the lowest zoom of every source asked for an area or a point, and keeps
  // each request to a few kilometres with it. One that names none isn't asked.
  if (query === null || item.min_zoom === null) return null;
  try {
    // Filled with a real place, so the check is of the address that would be asked.
    liveRequestUrl(
      { key: item.key, query, pattern: item.query_pattern, limitParam: item.limit_param, maxLimit: item.max_limit },
      { west: -2, south: 51, east: -1.9, north: 51.1 },
      "https://origin.invalid",
    );
  } catch {
    return null;
  }
  return {
    key: item.key,
    name: item.name,
    publisher: item.publisher,
    credit: item.credit,
    licence: item.licence_label,
    creditPlacement: item.credit_placement ?? "record",
    homepage: item.homepage,
    coverage: item.coverage,
    query,
    pattern: item.query_pattern,
    format: item.answer_format,
    nameField: item.name_field,
    idField: item.id_field,
    creditField: item.credit_field,
    preferredCreditField: item.preferred_credit_field,
    licenceField: item.licence_field,
    linkTemplate: item.link_template,
    limitParam: item.limit_param,
    maxLimit: item.max_limit,
    minZoom: item.min_zoom,
  };
}

export function liveSourcesFrom(items: readonly LiveSourceOut[]): LiveSource[] {
  const seen = new Set<string>();
  const sources: LiveSource[] = [];
  for (const item of items) {
    const source = liveSourceFrom(item);
    if (source && !seen.has(source.key)) {
      seen.add(source.key);
      sources.push(source);
    }
  }
  return sources;
}

function degrees(value: number): string {
  if (!Number.isFinite(value)) throw new LiveCatalogueError(`A live query was given ${value} for a position`);
  return value.toFixed(5);
}

/**
 * The address to ask for an area. It must be https and must not be our own
 * server: what a live source holds is never sent to, or through, OpenAntiquity.
 * Where the source has a cap parameter, it asks for one more record than the
 * map draws, so a fuller answer is known to be cut short, and never more
 * than the source allows.
 */
export function liveRequestUrl(
  source: Pick<LiveSource, "key" | "query" | "pattern" | "limitParam" | "maxLimit">,
  area: LiveArea,
  ownOrigin: string = window.location.origin,
): string {
  const centre = { lon: (area.west + area.east) / 2, lat: (area.south + area.north) / 2 };
  const values: Record<string, string> = {
    "{west}": degrees(area.west),
    "{south}": degrees(area.south),
    "{east}": degrees(area.east),
    "{north}": degrees(area.north),
    "{lat}": degrees(centre.lat),
    "{lon}": degrees(centre.lon),
  };
  const filled = Object.entries(values).reduce((text, [key, value]) => text.replaceAll(key, value), source.pattern);
  let url: URL;
  try {
    url = new URL(filled);
  } catch {
    throw new LiveCatalogueError(`Live source ${source.key} has an address that isn't a web address`);
  }
  if (url.protocol !== "https:") throw new LiveCatalogueError(`Live source ${source.key} isn't on https`);
  if (url.origin === new URL(ownOrigin).origin) {
    throw new LiveCatalogueError(`Live source ${source.key} points at this site, which must never hold live data`);
  }
  if (source.limitParam) {
    const wanted = MAX_LIVE_RECORDS + 1;
    url.searchParams.set(source.limitParam, String(source.maxLimit ? Math.min(source.maxLimit, wanted) : wanted));
  }
  return url.href;
}
