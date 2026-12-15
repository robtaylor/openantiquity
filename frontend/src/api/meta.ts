/**
 * Hand-written types for `GET /api/v1/meta`, following the shape in
 * docs/architecture/api.md, with a parser that checks a document at run time.
 * Keys keep the API's snake_case. `pnpm gen:api` generates `schema.d.ts` from
 * the backend and then checks, with `scripts/schema-compat.ts`, that what the
 * backend says it serves still fits these types.
 */

import { isFiniteNumber, isRecord, isStringArray } from "./guards.js";

export class MetaError extends Error {
  constructor(message: string) {
    super(`Unexpected /meta document: ${message}`);
    this.name = "MetaError";
  }
}

export type ViewGroup = "lidar" | "imagery" | "historic" | "map" | "geology";

export const VIEW_GROUPS: readonly ViewGroup[] = ["lidar", "imagery", "historic", "map", "geology"];

/** How freely a layer someone else publishes may be reused (Decision 0004). */
export type Reuse = "open" | "share_alike" | "non_commercial" | "link_only";

/**
 * The terms of a layer someone else publishes: its licence by name, the
 * licence's page and its reuse class. The backend sends them for every such
 * layer. They are typed as possibly absent because `parseMeta` doesn't
 * check them, and the map works without them.
 */
export interface LayerTerms {
  licence?: string;
  licence_url?: string;
  reuse?: Reuse;
}

interface ViewBase extends LayerTerms {
  id: string;
  title: string;
  description: string;
  group: ViewGroup;
  attribution: string;
  /** The licence the layer is published under, and where it is, as the backend sends them for every layer. */
  licence?: string;
  licence_url?: string;
  default?: boolean;
}

/** A tiled image. */
export interface RasterView extends ViewBase {
  type: "raster";
  tiles: string[];
  tile_size: number;
  minzoom: number;
  maxzoom: number;
  /** West, south, east, north in degrees. Null or absent means no limit. */
  bounds?: [number, number, number, number] | null;
}

/** Drawn in the browser as a hillshade of the `dem` source. */
export interface RakingView extends ViewBase {
  type: "raking";
}

export type View = RasterView | RakingView;

export interface DemLayer extends LayerTerms {
  tiles: string[];
  tile_size: number;
  encoding: "terrarium" | "mapbox";
  minzoom: number;
  maxzoom: number;
  attribution: string;
  licence?: string;
  licence_url?: string;
}

interface OverlayBase {
  id: string;
  title: string;
  default_opacity?: number;
  attribution?: string;
  licence?: string;
  licence_url?: string;
}

/** An OpenMapTiles-schema vector source that the frontend styles itself. */
export interface OpenMapTilesOverlay extends OverlayBase, LayerTerms {
  type: "openmaptiles";
  tilejson: string;
  glyphs: string;
}

export interface RecordsOverlay extends OverlayBase {
  type: "records";
  tiles: string[];
}

/**
 * Findings are fetched from `GET /findings?bbox=&format=geojson`, because what
 * a viewer may see depends on who they are. Any `tiles` the server still
 * lists are ignored.
 */
export interface FindingsOverlay extends OverlayBase {
  type: "findings";
}

export interface CoverageOverlay extends OverlayBase {
  type: "coverage";
}

export type Overlay = OpenMapTilesOverlay | RecordsOverlay | FindingsOverlay | CoverageOverlay;
export type OverlayType = Overlay["type"];

export interface MetaLayers {
  views: View[];
  dem: DemLayer;
  overlays: Overlay[];
  initial_view: { center: [number, number]; zoom: number };
}

export interface FeatureClass {
  id: string;
  label: string;
  hint: string;
  fish_term: string;
  /** The level a new finding of this class starts at (docs/architecture/sensitivity.md, "The two levels"). */
  sensitivity: "open" | "protected";
  /** Whether a finding of one point is invited to carry on into a line. A server older than the field leaves it out. */
  draws_as_line?: boolean;
}

export interface Period {
  id: string;
  label: string;
  hint: string;
}

/**
 * Whether adding evidence of a kind is logged as a follow-up (`followup_logged`):
 * `field` for work at the site, `official` for the record, `none` for desk work.
 */
export type FollowUp = "field" | "official" | "none";

export interface EvidenceKind {
  id: string;
  label: string;
  strand: string;
  group: string;
  hint: string;
  /** Checked by `parseMeta`. A value this build doesn't know is read as no follow-up. */
  follow_up: FollowUp;
}

export interface Tier {
  id: string;
  label: string;
  description: string;
  base_score: number;
}

export interface FindingState {
  id: string;
  label: string;
  description: string;
}

export interface Check {
  id: string;
  question: string;
  hint: string;
}

export interface Explanation {
  id: string;
  label: string;
  hint: string;
}

export interface MentionKind {
  id: string;
  label: string;
}

export interface RecordCategory {
  id: string;
  label: string;
  colour: string;
}

/**
 * What meets one next step, the backend's `confidence.STEP_RULES`: a second
 * look, or evidence of the kinds listed. `id` is the step's code.
 */
export interface NextStepRule {
  id: string;
  /**
   * The step's work, named for the person who might do it, such as "Look on
   * the ground", and what it asks of them in a sentence. Checked by `parseMeta`.
   */
  label: string;
  description: string;
  met_by: "second_look" | "evidence";
  evidence_kinds: string[];
  record_relations: string[];
  outcome: string | null;
  stance: string | null;
  endorsement: string;
  needs_verification: boolean;
}

/**
 * The words for one location level (Decision 0005), open or protected
 * (Decision 0032), in the order of the levels, lowest first. Checked by
 * `parseMeta`.
 */
export interface SensitivityLevel {
  id: string;
  label: string;
  /** Who sees the exact place and who sees the square, in a sentence. An older server adds the downloads rule. */
  who_sees: string;
  /** Why someone shown only the square isn't shown the place, and what would change that. Null for open. */
  square_sentence: string | null;
  /**
   * Who a download gives the exact place to, when fewer people than the page
   * shows it to, or null. Absent from a server older than the field.
   */
  downloads?: string | null;
  /** The kinds of viewer who see the exact place, such as "member" or "moderator". */
  exact_for: string[];
}

/** A reason someone may give for reporting something to the moderators. */
export interface ReportReason {
  id: string;
  label: string;
  hint: string;
  /** Hours within which the law says a report for this reason must be dealt with, or null. */
  due_hours: number | null;
}

/**
 * What an outside viewer in `GET /context/links` shows, such as old maps,
 * in the order the Open elsewhere panel lists them, with the words for each.
 */
export interface LinkShowsTerm {
  id: string;
  label: string;
  description: string;
}

/** Where an outside viewer has something to show, most local first, such as "Great Britain". */
export interface LinkCoverageTerm {
  id: string;
  label: string;
}

/** What the research found when it opened an outside viewer: a link's `verified`, in words. */
export interface LinkVerifiedTerm {
  id: string;
  label: string;
  description: string;
}

export interface Vocab {
  feature_classes: FeatureClass[];
  periods: Period[];
  evidence_kinds: EvidenceKind[];
  tiers: Tier[];
  states: FindingState[];
  checks: Check[];
  explanations: Explanation[];
  mention_kinds: MentionKind[];
  record_categories: RecordCategory[];
  /** Which steps a second look meets, and which evidence meets the rest. Checked by `parseMeta`. */
  next_steps: NextStepRule[];
  report_reasons: ReportReason[];
  /** The `shows`, `coverage` and `verified` values of `GET /context/links`, with their words. Checked by `parseMeta`. */
  link_shows: LinkShowsTerm[];
  link_coverages: LinkCoverageTerm[];
  link_verified: LinkVerifiedTerm[];
  /** Each level's words, lowest first. Checked by `parseMeta`. */
  sensitivity_levels: SensitivityLevel[];
  /**
   * What may move a finding a step on the ladder, each with the sentence the
   * timeline shows. Absent from a server older than the field. Checked by
   * `parseMeta` when present.
   */
  step_causes?: StepCause[];
  /**
   * What each role is called, and what it means in a sentence. Absent from a
   * server older than the field. Checked by `parseMeta` when present.
   */
  roles?: RoleWords[];
  /**
   * The kinds of activity, in the groups the feed's filter offers, with the
   * words for each group. Absent from a server older than the field. Checked
   * by `parseMeta` when present.
   */
  activity_groups?: ActivityGroupWords[];
  /**
   * What a report or a moderator's action can be about, named three ways.
   * Absent from a server older than the field. Checked by `parseMeta` when
   * present.
   */
  moderation_targets?: ModerationTargetWords[];
  /** What the moderation log says each kind of action did: "hid". Absent from an older server. */
  moderation_actions?: IdLabel[];
  /** What the log says of a resolved report: "upheld a report on". Absent from an older server. */
  report_outcomes?: IdLabel[];
  /** How a piece of evidence bears on the claim, most helpful first: "Supports it". Absent from an older server. */
  stances?: IdLabel[];
  /** What a site visit, survey or dig found, most helpful first: "Found it". Absent from an older server. */
  outcomes?: IdLabel[];
  /** What a finding's credits say each person did, to follow their name: "spotted it". Absent from an older server. */
  credit_kinds?: IdLabel[];
  /**
   * Where a member's points came from, by the reason each award is written
   * with, said to the person who got them. `evidence_endorsed` stands for
   * each `evidence_endorsed_<id>`. Absent from an older server.
   */
  point_reasons?: PointReasonWords[];
  /**
   * The kinds of help Help wanted offers, by `second_look`, the strand of
   * desk evidence or the step code the work is for: what the people who do
   * it are called and what the work is. Absent from an older server.
   */
  help_kinds?: HelpKindWords[];
}

export interface PointReasonWords extends IdLabel {
  /** The same, said to a moderator reading about the person. */
  about: string;
}

export interface HelpKindWords {
  id: string;
  /** The people who do it: "Map detectives". */
  name: string;
  /** What the work is, in a sentence. */
  line: string;
}

/** A word or phrase for an id. */
export interface IdLabel {
  id: string;
  label: string;
}

export interface ModerationTargetWords {
  id: string;
  /** For a heading: "Comment". */
  label: string;
  /** For a sentence: "a comment". */
  phrase: string;
  /** For a button's name and a dialog's title: "this comment". */
  this_phrase: string;
}

export interface ActivityGroupWords {
  id: string;
  label: string;
  /** The `ActivityKind`s the group asks the feed for. */
  kinds: string[];
}

export interface RoleWords {
  id: string;
  label: string;
  hint: string;
}

export interface StepCause {
  id: string;
  label: string;
}

export interface SourceSummary {
  key: string;
  name: string;
  publisher: string;
  licence: string;
  /** Where the licence is published, when the source says. */
  licence_url?: string | null;
  attribution: string;
  /**
   * What to show a visitor beside the map: the licence's short name, such as
   * "OGL v3", and the credit line. `licence` and `attribution` are the terms
   * in full, with the research's notes, for the about page's list of sources.
   * The server fills these from them when a source has none of its own.
   */
  licence_label: string;
  credit: string;
  homepage: string | null;
  category: string;
  /** "bulk" for a source whose records are stored here. Any other value is a source that may only be linked (Decision 0007). */
  access: string;
  record_count: number | null;
}

/**
 * A way to sign in, such as Google or an emailed link. The server lists every
 * provider it knows, in display order. Only those with `enabled` set have
 * credentials and a working flow, and the sign-in sheet offers only those.
 */
export interface SignInProvider {
  id: string;
  label: string;
  enabled: boolean;
}

export interface FindReporting {
  scheme: string;
  url: string | null;
  text: string;
}

/** The contributor terms the welcome step asks people to accept: a short summary, and where the full terms are. */
export interface ContributorTerms {
  summary: string;
  /** A path on this site, such as "/about#terms", or a full https address. */
  url: string;
}

/**
 * The limits on a finding's line or shape, and the curve's name, from the
 * backend's `services.shapes` and `services.looked_at`. The drawing tool
 * reads them here rather than keeping copies, so the two can't drift.
 */
export interface ShapeLimits {
  path_max_points: number;
  shape_max_vertices: number;
  shape_max_across_m: number;
  line_max_length_m: number;
  shape_max_gap_m: number;
  curve: string;
  /** How far from what second looks were given on a changed shape may lie and still count as kept, in metres. */
  looked_at_max_move_m: number;
  /** How much of what second looks were given on must be kept, as a fraction. */
  looked_at_min_kept: number;
}

/** What `POST /terrain/profile` takes, from the backend's `terrain.service`. */
export interface ProfileLimits {
  max_points: number;
  max_samples: number;
}

/** The one number a moderator's lists rest on, from the backend's `services.reputation`. */
export interface ModerationLimits {
  /** The points that make a member eligible to be made trusted. Points never make anyone trusted alone. */
  trusted_at_points: number;
}

/** What a search of the records and of places reads, from the backend's `services.records`. */
export interface RecordLimits {
  /** The longest text searched for, in characters. A longer one is refused with 422. */
  query_max_chars: number;
}

/** What "Scan a square" may ask for and report, from the backend's `services.squares`. */
export interface ScanLimits {
  /** The most squares `GET /squares/next` takes in `exclude`. */
  max_exclude: number;
  /** The longest time, in seconds, a result may say was spent on a square. */
  max_seconds: number;
  /** The most findings a result may count. */
  max_findings: number;
  /** The largest box, in square kilometres, `GET /squares/coverage` answers for. */
  max_coverage_km2: number;
}

/**
 * Limits the interface used to copy from the backend, each read from the
 * constant the server checks. Optional as a whole and group by group: a
 * server older than a group doesn't send it, and what the interface does
 * without it is said where it reads it.
 */
export interface Limits {
  profile?: ProfileLimits;
  scan?: ScanLimits;
  records?: RecordLimits;
  moderation?: ModerationLimits;
}

export interface Meta {
  app: {
    name: string;
    version: string;
    /** The licence what members add is published under, by its short name, such as "CC BY 4.0". */
    contribution_licence: string;
    /** Where that licence can be read. Checked by `parseMeta`. */
    contribution_licence_url: string;
    /**
     * Who to write to about OpenAntiquity, an email address or a web address:
     * `FIELDCLUB_CONTACT` in the backend's settings, or null while it is
     * unset. Checked by `parseMeta`.
     */
    contact: string | null;
    /** The commit the running build was made from, 40 hex digits, or null when the server can't tell. */
    commit: string | null;
    /** Where a problem report may be emailed, or null, and then the report form offers no email link. */
    report_email: string | null;
    /**
     * The pull request this site is a preview of, when it is one. The live
     * site leaves it out. Checked by `parseMeta`.
     */
    preview_pull_request?: number;
    /**
     * Where the source of the running site is published. A server older than
     * the field leaves it out. Read through `sourceUrl`, which checks it.
     */
    source_url?: string;
  };
  /** Every provider, in the order the sign-in sheet shows them. Offer only the enabled ones. Saving anything needs an account. */
  auth: {
    providers: SignInProvider[];
    /**
     * True when the server offers `POST /auth/dev-login`, which only a
     * development or test server does. The backend always sends it; it is
     * typed as possibly absent because older fixtures lack it.
     */
    dev_login?: boolean;
    /** The contributor terms. Always sent by the backend; optional here because older fixtures lack it. */
    terms?: ContributorTerms;
    /**
     * The age bands the welcome step accepts, youngest first, which follow
     * the minimum age (`FIELDCLUB_MIN_AGE`, Decision 0009). Always sent by
     * the backend; optional here because older fixtures lack it.
     */
    age_bands?: string[];
  };
  vocab: Vocab;
  layers: MetaLayers;
  sources: SourceSummary[];
  notices: {
    field_visit: Record<string, string[]>;
    field_visit_16_17: string;
    sensitivity: string;
    /** Where to report an object found in the ground, by nation (Decision 0005). `url` is null where there is no one address. */
    find_reporting: Record<string, FindReporting>;
  };
  /**
   * Facts for the map's terrain notices: the zoom from which tiles are drawn
   * from the one-metre data, and whether the national overview below it is
   * built (null when its manifest can't be read). Checked by `parseMeta`.
   */
  terrain: TerrainFacts;
  shapes: ShapeLimits;
  /** See `Limits`. Absent from a server older than it. */
  limits?: Limits;
  /**
   * The confidence engine's thresholds, every one once, and what one
   * person's agreement weighs by role, read from the engine at each request
   * (docs/architecture/confidence.md). Checked by `parseMeta`.
   */
  ladder: Ladder;
}

/** What one person's agreement weighs, by role. */
export interface LadderWeights {
  member: number;
  trusted: number;
  expert: number;
  /** Absent from a server older than the field. Not checked by `parseMeta`. */
  moderator?: number;
  admin?: number;
}

/**
 * The numbers each rung and state is decided by. A weight is a sum of the
 * weights of the people concerned, and a ratio is a share between 0 and 1.
 */
export interface Ladder {
  weights: LadderWeights;
  /** Seen by others: the summed weight of yeses, how many people said yes, and the share of yes. */
  seen: { weight: number; observers: number; ratio: number };
  /**
   * Corroborated: how many desk strands support it, the share of the weight
   * that names the leading class, how many people name it, and the weight
   * that must name a class at all.
   */
  corroborated: { strands: number; class_agreement: number; class_people: number; class_support: number };
  /**
   * Probable: the weight that clears a check, how many times the weight of
   * the matching explanation it must be, and the weight of yeses that will do
   * without a trusted reviewer's.
   */
  probable: { check_weight: number; check_margin: number; seen_without_reviewer: number };
  /** The weight of endorsement that makes evidence independent, and that makes a matching record known. */
  evidence: { endorsement_weight: number; known_weight: number };
  /** Disputed: the weight on each side, with the share of yes strictly between the two ratios. */
  disputed: { weight: number; ratio_low: number; ratio_high: number };
  /** Ruled out: the weight of noes with the share of yes at most `ratio`, or one explanation's weight. */
  ruled_out: { unseen: number; ratio: number; explanation: number };
}

/** Each part of `ladder` and the numbers in it, for `parseMeta`. */
const LADDER_FIELDS: Record<keyof Ladder, readonly string[]> = {
  weights: ["member", "trusted", "expert"],
  seen: ["weight", "observers", "ratio"],
  corroborated: ["strands", "class_agreement", "class_people", "class_support"],
  probable: ["check_weight", "check_margin", "seen_without_reviewer"],
  evidence: ["endorsement_weight", "known_weight"],
  disputed: ["weight", "ratio_low", "ratio_high"],
  ruled_out: ["unseen", "ratio", "explanation"],
};

export interface TerrainFacts {
  fine_minzoom: number;
  catalogue_tiles: number;
  overview: { built: boolean | null; built_at: string | null; tiles: number };
}

function check(condition: boolean, message: string): asserts condition {
  if (!condition) throw new MetaError(message);
}

function checkTiles(value: unknown, where: string): void {
  check(isStringArray(value) && value.length > 0, `${where} needs a non-empty "tiles" list`);
}

function checkZoomRange(layer: Record<string, unknown>, where: string): void {
  check(isFiniteNumber(layer.minzoom) && isFiniteNumber(layer.maxzoom), `${where} needs a numeric minzoom and maxzoom`);
  check(layer.minzoom >= 0 && layer.minzoom <= layer.maxzoom, `${where} has a zoom range that runs backwards`);
}

/** Named colours are letters only. Anything with other characters must be hex or a colour function. */
const COLOUR_PATTERN = /^(#(?:[0-9a-f]{3,4}|[0-9a-f]{6}|[0-9a-f]{8})|(?:rgb|hsl)a?\([^()]+\)|[a-z]+)$/i;

/**
 * Whether MapLibre will take this as a colour. It reads CSS hex, rgb() and
 * hsl() notations and the named colours. A name is taken on trust here, and
 * a misspelt one is caught when the map refuses the style.
 */
export function isColour(value: unknown): value is string {
  return typeof value === "string" && COLOUR_PATTERN.test(value.trim());
}

/**
 * Check the parts of the document the map cannot work without and return it
 * typed. The map is built entirely from `layers`, so a malformed catalogue
 * should fail here with a clear message, not as a blank canvas.
 */
export function parseMeta(value: unknown): Meta {
  check(isRecord(value), "not an object");
  const { app, auth, vocab, layers, sources, notices } = value;
  check(isRecord(app) && typeof app.name === "string", '"app.name" is missing');
  check(
    typeof app.contribution_licence === "string" && typeof app.contribution_licence_url === "string",
    '"app" needs the contribution licence and where to read it',
  );
  for (const key of ["contact", "commit", "report_email"]) {
    check(app[key] === null || typeof app[key] === "string", `"app.${key}" is neither text nor null`);
  }
  check(app.source_url === undefined || typeof app.source_url === "string", '"app.source_url" is not text');
  check(
    app.preview_pull_request === undefined ||
      (Number.isInteger(app.preview_pull_request) && (app.preview_pull_request as number) > 0),
    '"app.preview_pull_request" is not a pull request number',
  );
  check(isRecord(auth) && Array.isArray(auth.providers), '"auth.providers" is missing');
  for (const provider of auth.providers as unknown[]) {
    check(
      isRecord(provider) &&
        typeof provider.id === "string" &&
        typeof provider.label === "string" &&
        typeof provider.enabled === "boolean",
      'each of "auth.providers" needs an id, a label and an enabled flag',
    );
  }
  check(auth.age_bands === undefined || isStringArray(auth.age_bands), '"auth.age_bands" is not a list of bands');
  check(isRecord(vocab), '"vocab" is missing');
  for (const key of [
    "feature_classes",
    "periods",
    "evidence_kinds",
    "tiers",
    "states",
    "checks",
    "explanations",
    "mention_kinds",
    "record_categories",
    "next_steps",
    "report_reasons",
    "link_shows",
    "link_coverages",
    "link_verified",
    "sensitivity_levels",
  ]) {
    check(Array.isArray(vocab[key]), `"vocab.${key}" is not a list`);
  }
  // The finding's page, the marking form and the level choosers name and explain each level by these.
  for (const level of vocab.sensitivity_levels as unknown[]) {
    check(
      isRecord(level) &&
        typeof level.id === "string" &&
        typeof level.label === "string" &&
        typeof level.who_sees === "string" &&
        (level.square_sentence === null || typeof level.square_sentence === "string") &&
        (level.downloads === undefined || level.downloads === null || typeof level.downloads === "string") &&
        isStringArray(level.exact_for),
      'each of "vocab.sensitivity_levels" needs an id, a label, who sees it and its square sentence',
    );
  }
  // The follow-up timeline picks its entries by this.
  for (const kind of vocab.evidence_kinds as unknown[]) {
    check(
      isRecord(kind) && typeof kind.id === "string" && typeof kind.follow_up === "string",
      'each of "vocab.evidence_kinds" needs an id and whether it is a follow-up',
    );
  }
  // The timeline says why a step happened by these. A server older than the field leaves it out.
  check(vocab.step_causes === undefined || Array.isArray(vocab.step_causes), '"vocab.step_causes" is not a list');
  // The Open elsewhere panel names every group, area and check by these, and the timeline each step's cause.
  const labelled = [
    "link_shows",
    "link_coverages",
    "link_verified",
    "step_causes",
    "roles",
    "activity_groups",
    "moderation_targets",
    "moderation_actions",
    "report_outcomes",
    "stances",
    "outcomes",
    "credit_kinds",
    "point_reasons",
  ];
  for (const reason of (vocab.point_reasons ?? []) as Array<Record<string, unknown>>) {
    check(typeof reason.about === "string", 'each of "vocab.point_reasons" needs an about');
  }
  check(vocab.help_kinds === undefined || Array.isArray(vocab.help_kinds), '"vocab.help_kinds" is not a list');
  for (const kind of (vocab.help_kinds ?? []) as Array<Record<string, unknown>>) {
    check(
      typeof kind.id === "string" && typeof kind.name === "string" && typeof kind.line === "string",
      'each of "vocab.help_kinds" needs an id, a name and a line',
    );
  }
  for (const key of labelled) {
    check(vocab[key] === undefined || Array.isArray(vocab[key]), `"vocab.${key}" is not a list`);
  }
  for (const key of labelled) {
    for (const term of (vocab[key] ?? []) as unknown[]) {
      check(
        isRecord(term) && typeof term.id === "string" && typeof term.label === "string",
        `each of "vocab.${key}" needs an id and a label`,
      );
    }
  }
  for (const group of (vocab.activity_groups ?? []) as Array<Record<string, unknown>>) {
    check(
      Array.isArray(group.kinds) && group.kinds.every((kind) => typeof kind === "string"),
      'each of "vocab.activity_groups" needs a list of kinds',
    );
  }
  for (const target of (vocab.moderation_targets ?? []) as Array<Record<string, unknown>>) {
    check(
      typeof target.phrase === "string" && typeof target.this_phrase === "string",
      'each of "vocab.moderation_targets" needs a phrase and a this_phrase',
    );
  }
  for (const role of (vocab.roles ?? []) as Array<Record<string, unknown>>) {
    check(typeof role.hint === "string", 'each of "vocab.roles" needs a hint');
  }
  // Which steps are blind rests on these, so a rule that can't be read stops here rather than listing a
  // second look's finding by name in help wanted (Decision 0008).
  for (const rule of vocab.next_steps as unknown[]) {
    check(
      isRecord(rule) &&
        typeof rule.id === "string" &&
        typeof rule.label === "string" &&
        typeof rule.description === "string" &&
        (rule.met_by === "second_look" || rule.met_by === "evidence") &&
        isStringArray(rule.evidence_kinds),
      'each of "vocab.next_steps" needs an id, its words, what meets it and its evidence kinds',
    );
  }
  // Category colours go straight into the map style, which MapLibre refuses whole if one does not parse.
  for (const category of vocab.record_categories as unknown[]) {
    check(isRecord(category) && typeof category.id === "string", "a record category has no id");
    check(isColour(category.colour), `record category "${category.id}" has a colour the map cannot read`);
  }
  check(Array.isArray(sources), '"sources" is not a list');
  check(isRecord(notices), '"notices" is missing');
  check(typeof notices.field_visit_16_17 === "string", '"notices.field_visit_16_17" is missing');
  check(isRecord(notices.find_reporting), '"notices.find_reporting" is missing');

  const { shapes } = value;
  check(
    isRecord(shapes) &&
      [
        "path_max_points",
        "shape_max_vertices",
        "shape_max_across_m",
        "line_max_length_m",
        "shape_max_gap_m",
        "looked_at_max_move_m",
        "looked_at_min_kept",
      ].every((key) => isFiniteNumber(shapes[key])) &&
      typeof shapes.curve === "string",
    '"shapes" needs every limit on a line or shape',
  );

  const { limits } = value;
  check(limits === undefined || isRecord(limits), '"limits" is not an object');
  if (limits !== undefined) {
    const { profile, scan, records, moderation } = limits;
    check(
      moderation === undefined || (isRecord(moderation) && isFiniteNumber(moderation.trusted_at_points)),
      '"limits.moderation" needs trusted_at_points',
    );
    check(
      records === undefined || (isRecord(records) && isFiniteNumber(records.query_max_chars)),
      '"limits.records" needs query_max_chars',
    );
    check(
      scan === undefined ||
        (isRecord(scan) &&
          ["max_exclude", "max_seconds", "max_findings", "max_coverage_km2"].every((key) => isFiniteNumber(scan[key]))),
      '"limits.scan" needs every limit on a scan',
    );
    check(
      profile === undefined ||
        (isRecord(profile) && isFiniteNumber(profile.max_points) && isFiniteNumber(profile.max_samples)),
      '"limits.profile" needs max_points and max_samples',
    );
  }

  // The guide states the ladder's numbers, so a rule it can't read stops here rather than printing a gap.
  const { ladder } = value;
  check(isRecord(ladder), '"ladder" is missing');
  for (const [part, fields] of Object.entries(LADDER_FIELDS)) {
    const rule = ladder[part];
    check(
      isRecord(rule) && fields.every((field) => isFiniteNumber(rule[field])),
      `"ladder.${part}" needs ${fields.join(", ")}`,
    );
  }

  const { terrain } = value;
  check(isRecord(terrain) && isFiniteNumber(terrain.fine_minzoom), '"terrain" needs the zoom of the one-metre data');
  check(
    isRecord(terrain.overview) && (terrain.overview.built === null || typeof terrain.overview.built === "boolean"),
    '"terrain.overview" needs whether it is built',
  );

  check(isRecord(layers), '"layers" is missing');
  const { views, dem, overlays, initial_view: initialView } = layers;
  check(Array.isArray(views) && views.length > 0, '"layers.views" is empty');
  const viewIds = new Set<string>();
  let rakingCount = 0;
  for (const view of views as unknown[]) {
    check(isRecord(view) && typeof view.id === "string" && view.id !== "", "a view has no id");
    const where = `view "${view.id}"`;
    check(!viewIds.has(view.id), `${where} appears twice`);
    viewIds.add(view.id);
    check(typeof view.title === "string", `${where} has no title`);
    check((VIEW_GROUPS as readonly unknown[]).includes(view.group), `${where} has unknown group "${view.group}"`);
    if (view.type === "raster") {
      checkTiles(view.tiles, where);
      check(isFiniteNumber(view.tile_size) && view.tile_size > 0, `${where} has no tile_size`);
      checkZoomRange(view, where);
      check(
        view.bounds === null ||
          view.bounds === undefined ||
          (Array.isArray(view.bounds) && view.bounds.length === 4 && view.bounds.every(isFiniteNumber)),
        `${where} has bounds that are not four numbers`,
      );
    } else {
      check(view.type === "raking", `${where} has unknown type "${view.type}"`);
      rakingCount += 1;
    }
  }
  check(rakingCount <= 1, "more than one raking view");

  check(isRecord(dem), '"layers.dem" is missing');
  checkTiles(dem.tiles, '"layers.dem"');
  check(isFiniteNumber(dem.tile_size) && dem.tile_size > 0, '"layers.dem" has no tile_size');
  checkZoomRange(dem, '"layers.dem"');
  check(dem.encoding === "terrarium" || dem.encoding === "mapbox", `unknown dem encoding "${dem.encoding}"`);

  check(Array.isArray(overlays), '"layers.overlays" is not a list');
  const overlayIds = new Set<string>();
  const overlayTypes = new Set<unknown>();
  for (const overlay of overlays as unknown[]) {
    check(isRecord(overlay) && typeof overlay.id === "string" && overlay.id !== "", "an overlay has no id");
    const where = `overlay "${overlay.id}"`;
    check(!overlayIds.has(overlay.id), `${where} appears twice`);
    overlayIds.add(overlay.id);
    check(typeof overlay.title === "string", `${where} has no title`);
    // Each kind of overlay is drawn by one fixed set of map layers, so the catalogue can hold one of each.
    check(!overlayTypes.has(overlay.type), `more than one overlay of type "${overlay.type}"`);
    overlayTypes.add(overlay.type);
    if (overlay.type === "openmaptiles") {
      check(typeof overlay.tilejson === "string", `${where} has no tilejson`);
      check(typeof overlay.glyphs === "string", `${where} has no glyphs`);
    } else if (overlay.type === "records") {
      checkTiles(overlay.tiles, where);
    } else {
      check(overlay.type === "findings" || overlay.type === "coverage", `${where} has unknown type "${overlay.type}"`);
    }
  }

  check(isRecord(initialView), '"layers.initial_view" is missing');
  const { center, zoom } = initialView;
  check(
    Array.isArray(center) && center.length === 2 && center.every(isFiniteNumber),
    '"layers.initial_view.center" is not [lon, lat]',
  );
  check(isFiniteNumber(zoom), '"layers.initial_view.zoom" is not a number');

  return value as unknown as Meta;
}

export function findView(meta: Meta, id: string): View | undefined {
  return meta.layers.views.find((view) => view.id === id);
}

/** A view's title for display, or its id when the catalogue does not have it. */
export function viewTitle(meta: Meta, id: string): string {
  return findView(meta, id)?.title ?? id;
}

/** The overlay of this type. `parseMeta` allows at most one of each. */
export function findOverlay<T extends OverlayType>(meta: Meta, type: T): Extract<Overlay, { type: T }> | undefined {
  return meta.layers.overlays.find((overlay): overlay is Extract<Overlay, { type: T }> => overlay.type === type);
}

/** The raking view. `parseMeta` allows at most one. */
export function rakingView(meta: Meta): RakingView | undefined {
  return meta.layers.views.find((view): view is RakingView => view.type === "raking");
}

export function defaultView(meta: Meta): View {
  const view = meta.layers.views.find((v) => v.default === true) ?? meta.layers.views[0];
  if (!view) throw new MetaError('"layers.views" is empty');
  return view;
}
