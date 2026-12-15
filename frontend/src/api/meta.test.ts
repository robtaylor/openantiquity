import { describe, expect, it } from "vitest";
import { metaFixture } from "../test/fixtures/meta.js";
import { defaultView, findView, isColour, MetaError, parseMeta } from "./meta.js";

// biome-ignore lint/suspicious/noExplicitAny: these tests break the document in ways its type forbids
type Breakable = any;

function broken(change: (meta: Breakable) => void): unknown {
  const copy = structuredClone(metaFixture);
  change(copy);
  return copy;
}

describe("parseMeta", () => {
  it("accepts the fixture", () => {
    expect(parseMeta(structuredClone(metaFixture))).toEqual(metaFixture);
  });

  it("reads the pull request a preview is of, and takes the live site's document without one", () => {
    expect(metaFixture.app.preview_pull_request).toBeUndefined();
    const preview = broken((m) => {
      m.app.preview_pull_request = 12;
    });
    expect(parseMeta(preview).app.preview_pull_request).toBe(12);
  });

  it("takes an older server's document without words for roles", () => {
    expect(parseMeta(broken((m) => delete m.vocab.roles)).vocab.roles).toBeUndefined();
  });

  it("takes an older server's document without words for the feed's groups", () => {
    expect(parseMeta(broken((m) => delete m.vocab.activity_groups)).vocab.activity_groups).toBeUndefined();
  });

  it("takes an older server's document without words for moderation", () => {
    const older = parseMeta(
      broken((m) => {
        delete m.vocab.moderation_targets;
        delete m.vocab.moderation_actions;
        delete m.vocab.report_outcomes;
      }),
    );
    expect(older.vocab.moderation_targets).toBeUndefined();
    expect(older.vocab.moderation_actions).toBeUndefined();
    expect(older.vocab.report_outcomes).toBeUndefined();
  });

  it("takes an older server's document without words for a stance, an outcome or a credit", () => {
    const older = parseMeta(
      broken((m) => {
        delete m.vocab.stances;
        delete m.vocab.outcomes;
        delete m.vocab.credit_kinds;
      }),
    );
    expect(older.vocab.stances).toBeUndefined();
    expect(older.vocab.outcomes).toBeUndefined();
    expect(older.vocab.credit_kinds).toBeUndefined();
    expect(parseMeta(broken((m) => delete m.vocab.point_reasons)).vocab.point_reasons).toBeUndefined();
    expect(parseMeta(broken((m) => delete m.vocab.help_kinds)).vocab.help_kinds).toBeUndefined();
  });

  it("takes an older server's document without limits, or with some groups of them", () => {
    expect(parseMeta(broken((m) => delete m.limits)).limits).toBeUndefined();
    expect(parseMeta(broken((m) => (m.limits = {}))).limits?.profile).toBeUndefined();
  });

  it("reads the words for what moved a step, and takes an older server's document without them", () => {
    expect(parseMeta(metaFixture).vocab.step_causes?.map((cause) => cause.id)).toContain("second_look");
    const older = broken((m) => {
      delete m.vocab.step_causes;
    });
    expect(parseMeta(older).vocab.step_causes).toBeUndefined();
  });

  it("accepts an overview whose build can't be read, which the server sends as null", () => {
    const meta = broken((m) => {
      m.terrain.overview.built = null;
    });
    expect(() => parseMeta(meta)).not.toThrow();
  });

  it("accepts the example from the architecture document", () => {
    const meta = broken((m) => {
      m.layers.views = [
        {
          id: "composite",
          title: "Composite",
          description: "...",
          group: "lidar",
          type: "raster",
          tiles: ["/tiles/lidar/composite/{z}/{x}/{y}.png"],
          tile_size: 512,
          minzoom: 7,
          maxzoom: 16,
          attribution: "...",
          bounds: null,
          default: true,
        },
        { id: "raking", title: "Raking light", group: "lidar", type: "raking", description: "...", attribution: "..." },
      ];
      m.layers.dem = {
        tiles: ["/tiles/dem/{z}/{x}/{y}.png"],
        tile_size: 512,
        encoding: "terrarium",
        minzoom: 7,
        maxzoom: 16,
        attribution: "...",
      };
    });
    expect(() => parseMeta(meta)).not.toThrow();
  });

  it.each([
    ["not an object", () => null, "not an object"],
    ["no views", (m: Breakable) => (m.layers.views = []), '"layers.views" is empty'],
    ["a duplicate view", (m: Breakable) => m.layers.views.push(m.layers.views[0]), "appears twice"],
    ["a raster view without tiles", (m: Breakable) => (m.layers.views[0].tiles = []), 'needs a non-empty "tiles" list'],
    ["an unknown view type", (m: Breakable) => (m.layers.views[0].type = "wms"), 'unknown type "wms"'],
    ["an unknown group", (m: Breakable) => (m.layers.views[0].group = "weather"), 'unknown group "weather"'],
    [
      "two raking views",
      (m: Breakable) =>
        m.layers.views.push({ ...m.layers.views.find((v: Breakable) => v.type === "raking"), id: "raking2" }),
      "more than one raking view",
    ],
    ["no dem", (m: Breakable) => delete m.layers.dem, '"layers.dem" is missing'],
    ["an unknown dem encoding", (m: Breakable) => (m.layers.dem.encoding = "gsi"), 'unknown dem encoding "gsi"'],
    ["an overlay without tiles", (m: Breakable) => delete m.layers.overlays[1].tiles, 'overlay "records" needs'],
    ["an unknown overlay type", (m: Breakable) => (m.layers.overlays[0].type = "wmts"), 'unknown type "wmts"'],
    ["a bad centre", (m: Breakable) => (m.layers.initial_view.center = [1]), "is not [lon, lat]"],
    ["a missing vocabulary", (m: Breakable) => delete m.vocab.tiers, '"vocab.tiers" is not a list'],
    ["a dem with no zoom range", (m: Breakable) => delete m.layers.dem.minzoom, "needs a numeric minzoom and maxzoom"],
    [
      "a dem whose zoom range is text",
      (m: Breakable) => (m.layers.dem.maxzoom = "15"),
      '"layers.dem" needs a numeric minzoom and maxzoom',
    ],
    [
      "a zoom range that runs backwards",
      (m: Breakable) => (m.layers.views[0].minzoom = 18),
      "zoom range that runs backwards",
    ],
    [
      "bounds that are not numbers",
      (m: Breakable) => (m.layers.views[0].bounds = ["-7.11", "49.85", "2.09", "55.88"]),
      "bounds that are not four numbers",
    ],
    ["bounds with a corner missing", (m: Breakable) => (m.layers.views[0].bounds = [-7, 49, 2]), "not four numbers"],
    [
      "a record category colour the map cannot read",
      (m: Breakable) => (m.vocab.record_categories[0].colour = "tomato-ish"),
      `record category "${metaFixture.vocab.record_categories[0]?.id}" has a colour the map cannot read`,
    ],
    [
      "a record category with no colour",
      (m: Breakable) => delete m.vocab.record_categories[1].colour,
      "has a colour the map cannot read",
    ],
    [
      "two overlays of one kind, which would give two map layers one id",
      (m: Breakable) => m.layers.overlays.push({ ...m.layers.overlays[0], id: "osm2" }),
      'more than one overlay of type "openmaptiles"',
    ],
    [
      "sign-in providers as bare names, as an earlier draft had them",
      (m: Breakable) => (m.auth.providers = ["email", "google"]),
      'each of "auth.providers" needs an id, a label and an enabled flag',
    ],
    [
      "a provider with no enabled flag, which would be offered whether or not it works",
      (m: Breakable) => delete m.auth.providers[0].enabled,
      'each of "auth.providers" needs an id, a label and an enabled flag',
    ],
    ["no step rules", (m: Breakable) => delete m.vocab.next_steps, '"vocab.next_steps" is not a list'],
    [
      "a step rule that doesn't say what meets it",
      (m: Breakable) => delete m.vocab.next_steps[0].met_by,
      'each of "vocab.next_steps" needs an id, its words, what meets it and its evidence kinds',
    ],
    [
      "a step rule with no words for the work, which help wanted names it by",
      (m: Breakable) => delete m.vocab.next_steps[1].label,
      'each of "vocab.next_steps" needs an id, its words, what meets it and its evidence kinds',
    ],
    ["no level words", (m: Breakable) => delete m.vocab.sensitivity_levels, '"vocab.sensitivity_levels" is not a list'],
    [
      "a level that doesn't say who sees it",
      (m: Breakable) => delete m.vocab.sensitivity_levels[1].who_sees,
      'each of "vocab.sensitivity_levels" needs an id, a label, who sees it and its square sentence',
    ],
    [
      "an evidence kind that doesn't say whether it is a follow-up",
      (m: Breakable) => delete m.vocab.evidence_kinds[5].follow_up,
      'each of "vocab.evidence_kinds" needs an id and whether it is a follow-up',
    ],
    [
      "a feed group with no kinds",
      (m: Breakable) => delete m.vocab.activity_groups[0].kinds,
      'each of "vocab.activity_groups" needs a list of kinds',
    ],
    [
      "a moderation target with no phrase",
      (m: Breakable) => delete m.vocab.moderation_targets[0].phrase,
      'each of "vocab.moderation_targets" needs a phrase and a this_phrase',
    ],
    [
      "a moderation action with no label",
      (m: Breakable) => delete m.vocab.moderation_actions[0].label,
      'each of "vocab.moderation_actions" needs an id and a label',
    ],
    [
      "a stance with no label",
      (m: Breakable) => delete m.vocab.stances[0].label,
      'each of "vocab.stances" needs an id and a label',
    ],
    [
      "a point reason with no label",
      (m: Breakable) => delete m.vocab.point_reasons[0].label,
      'each of "vocab.point_reasons" needs an id and a label',
    ],
    [
      "a kind of help with no line",
      (m: Breakable) => delete m.vocab.help_kinds[0].line,
      'each of "vocab.help_kinds" needs an id, a name and a line',
    ],
    ["a role with no hint", (m: Breakable) => delete m.vocab.roles[1].hint, 'each of "vocab.roles" needs a hint'],
    ["no report reasons", (m: Breakable) => delete m.vocab.report_reasons, '"vocab.report_reasons" is not a list'],
    ["age bands that aren't a list", (m: Breakable) => (m.auth.age_bands = "16_17"), '"auth.age_bands" is not a list'],
    [
      "no under-18 field visit notice",
      (m: Breakable) => delete m.notices.field_visit_16_17,
      '"notices.field_visit_16_17" is missing',
    ],
    ["no limits on lines and shapes", (m: Breakable) => delete m.shapes, '"shapes" needs every limit'],
    [
      "a line length limit given as text",
      (m: Breakable) => (m.shapes.line_max_length_m = "600000"),
      '"shapes" needs every limit',
    ],
    [
      "the points for trusted given as text",
      (m: Breakable) => (m.limits.moderation.trusted_at_points = "50"),
      '"limits.moderation" needs trusted_at_points',
    ],
    [
      "a search limit given as text",
      (m: Breakable) => (m.limits.records.query_max_chars = "200"),
      '"limits.records" needs query_max_chars',
    ],
    [
      "scan limits given as text",
      (m: Breakable) => (m.limits.scan.max_exclude = "100"),
      '"limits.scan" needs every limit on a scan',
    ],
    [
      "profile limits given as text",
      (m: Breakable) => (m.limits.profile.max_points = "200"),
      '"limits.profile" needs max_points and max_samples',
    ],
    ["no terrain facts", (m: Breakable) => delete m.terrain, '"terrain" needs the zoom of the one-metre data'],
    [
      "a fine zoom given as text",
      (m: Breakable) => (m.terrain.fine_minzoom = "13"),
      '"terrain" needs the zoom of the one-metre data',
    ],
    [
      "no word on the overview",
      (m: Breakable) => delete m.terrain.overview,
      '"terrain.overview" needs whether it is built',
    ],
    [
      "an overview built flag given as text",
      (m: Breakable) => (m.terrain.overview.built = "yes"),
      '"terrain.overview" needs whether it is built',
    ],
    ["no link kinds", (m: Breakable) => delete m.vocab.link_shows, '"vocab.link_shows" is not a list'],
    ["no link coverages", (m: Breakable) => delete m.vocab.link_coverages, '"vocab.link_coverages" is not a list'],
    ["no link checks", (m: Breakable) => delete m.vocab.link_verified, '"vocab.link_verified" is not a list'],
    [
      "a link coverage with no label",
      (m: Breakable) => delete m.vocab.link_coverages[0].label,
      'each of "vocab.link_coverages" needs an id and a label',
    ],
    [
      "no address for the contribution licence",
      (m: Breakable) => delete m.app.contribution_licence_url,
      '"app" needs the contribution licence and where to read it',
    ],
    ["a contact that is neither text nor null", (m: Breakable) => delete m.app.contact, '"app.contact" is neither'],
    ["a report address given as a number", (m: Breakable) => (m.app.report_email = 1), '"app.report_email" is neither'],
    ["a source address given as a number", (m: Breakable) => (m.app.source_url = 1), '"app.source_url" is not text'],
    ["a source address given as null", (m: Breakable) => (m.app.source_url = null), '"app.source_url" is not text'],
    [
      "a preview's pull request given as text",
      (m: Breakable) => (m.app.preview_pull_request = "12"),
      '"app.preview_pull_request" is not a pull request number',
    ],
    [
      "a preview's pull request given as null",
      (m: Breakable) => (m.app.preview_pull_request = null),
      '"app.preview_pull_request" is not a pull request number',
    ],
    [
      "a preview's pull request of zero",
      (m: Breakable) => (m.app.preview_pull_request = 0),
      '"app.preview_pull_request" is not a pull request number',
    ],
    [
      "step causes that aren't a list",
      (m: Breakable) => (m.vocab.step_causes = "vote"),
      '"vocab.step_causes" is not a list',
    ],
    [
      "a step cause with no words",
      (m: Breakable) => (m.vocab.step_causes = [{ id: "vote" }]),
      'each of "vocab.step_causes" needs an id and a label',
    ],
    ["no ladder", (m: Breakable) => delete m.ladder, '"ladder" is missing'],
    [
      "a ladder with no weight for an archaeologist",
      (m: Breakable) => delete m.ladder.weights.expert,
      '"ladder.weights" needs member, trusted, expert',
    ],
    [
      "a ladder whose seen rule is given as text",
      (m: Breakable) => (m.ladder.seen.ratio = "2/3"),
      '"ladder.seen" needs weight, observers, ratio',
    ],
    ["a ladder with no ruled-out rule", (m: Breakable) => delete m.ladder.ruled_out, '"ladder.ruled_out" needs'],
  ])("rejects %s", (_name, change, message) => {
    const value = _name === "not an object" ? null : broken(change as (meta: Breakable) => void);
    expect(() => parseMeta(value)).toThrow(MetaError);
    expect(() => parseMeta(value)).toThrow(message);
  });
});

describe("isColour", () => {
  it("takes the notations MapLibre reads", () => {
    for (const colour of [
      "#d9544d",
      "#D95",
      "#d9544d80",
      "rgb(217, 84, 77)",
      "rgba(217 84 77 / 0.5)",
      "hsl(3 65% 58%)",
      "tomato",
    ]) {
      expect(isColour(colour), colour).toBe(true);
    }
  });

  it("refuses anything else", () => {
    for (const colour of ["tomato-ish", "#d9544", "#gggggg", "", "rgb(", "url(x)", 12, null, undefined]) {
      expect(isColour(colour), String(colour)).toBe(false);
    }
  });
});

describe("view helpers", () => {
  it("finds views and the default", () => {
    expect(findView(metaFixture, "slope")?.title).toBe("Slope");
    expect(findView(metaFixture, "nope")).toBeUndefined();
    expect(defaultView(metaFixture).id).toBe("composite");
  });
});
