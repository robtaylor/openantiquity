import { describe, expect, it } from "vitest";
import {
  RECORD_BASE_FILTERS,
  RECORD_LAYERS,
  recordsLayers,
  recordsLiveSourceId,
  recordsSelectionSourceId,
} from "../../map/overlayLayers.js";
import { DEFAULT_SUN, DEFAULT_TERRAIN } from "../../map/store.js";
import { buildStyle, overlaySourceId } from "../../map/style.js";
import { metaFixture } from "../../test/fixtures/meta.js";
import { AVENUE_RECORD, CONTEXT_LINKS, FIND_RECORD } from "../../test/fixtures/records.js";
import { parseRecordId, recordsDownloadUrl } from "./api.js";
import { recordLayerFilter } from "./filters.js";
import { coverageLabel, groupLinks, verifiedNotes } from "./OpenElsewherePanel.js";
import { elsewherePath, recordPath } from "./paths.js";
import recordsCss from "./records.css?raw";
import { searchFromParams, searchToParams } from "./searchAddress.js";
import { impreciseSquares, precisionText, recordShape } from "./shape.js";
import { decodeEntities } from "./text.js";
import { recordTarget, sourcesOf, spansView } from "./useRecordsOnMap.js";

describe("parseRecordId", () => {
  it("takes whole numbers from 1 up and nothing else", () => {
    expect(parseRecordId("42")).toBe(42);
    for (const bad of [undefined, "", "0", "-1", "1.5", "42abc", "1e3", " 42", "99999999999999999999"]) {
      expect(parseRecordId(bad), String(bad)).toBeNull();
    }
  });
});

describe("recordsDownloadUrl", () => {
  it("asks for the same search as GeoJSON, the backend's largest page", () => {
    const url = new URL(
      recordsDownloadUrl({
        q: " barrow ",
        sources: ["a", "b"],
        categories: ["find"],
        bbox: [-1.86, 51.42, -1.85, 51.43],
      }),
      "http://localhost",
    );
    expect(url.pathname).toBe("/api/v1/records/search");
    // A filter with several values is a repeated parameter.
    expect(url.searchParams.getAll("source")).toEqual(["a", "b"]);
    expect(Object.fromEntries(url.searchParams)).toEqual({
      q: "barrow",
      source: "b",
      category: "find",
      bbox: "-1.8600,51.4200,-1.8500,51.4300",
      limit: "200",
      format: "geojson",
    });
  });
});

describe("recordLayerFilter", () => {
  const known = ["nhle", "pas", "her"];

  it("leaves a layer without a base filter unfiltered while everything shows", () => {
    expect(recordLayerFilter(RECORD_LAYERS.counts, [], [], known)).toBeNull();
    expect(recordLayerFilter(RECORD_LAYERS.outlines, [], [], known)).toEqual(["!=", ["geometry-type"], "Point"]);
  });

  it("hides a record by its category and its one source", () => {
    expect(recordLayerFilter(RECORD_LAYERS.squares, ["find"], ["pas"], known)).toEqual([
      "all",
      RECORD_BASE_FILTERS[RECORD_LAYERS.squares],
      ["!", ["in", ["get", "category"], ["literal", ["find"]]]],
      ["!", ["in", ["get", "source"], ["literal", ["pas"]]]],
    ]);
  });

  it("keeps a count while any source it counts is still on, matching whole keys only", () => {
    const filter = recordLayerFilter(RECORD_LAYERS.counts, [], ["pas"], known);
    expect(filter).toEqual([
      "any",
      ["in", ",nhle,", ["concat", ",", ["coalesce", ["get", "sources"], ""], ","]],
      ["in", ",her,", ["concat", ",", ["coalesce", ["get", "sources"], ""], ","]],
    ]);
  });

  it("hides every count when every source is off", () => {
    expect(recordLayerFilter(RECORD_LAYERS.counts, [], known, known)).toEqual(["==", 1, 0]);
  });
});

describe("impreciseSquares", () => {
  const point = (id: number, precision: number | null, lon = -1.85, lat = 51.43) => ({
    id,
    geometry: { type: "Point" as const, coordinates: [lon, lat] },
    properties: { id, category: "find", source: "pas-finds", precision_m: precision },
  });

  it("draws each record a tile places only to a square as its grid square, once however many tiles hold it", () => {
    const squares = impreciseSquares([point(7, 1000), point(7, 1000), point(8, 5)]);
    expect(squares.features).toHaveLength(1);
    const [only] = squares.features;
    expect(only?.geometry.type).toBe("Polygon");
    expect(only?.properties).toMatchObject({ id: 7, category: "find", source: "pas-finds" });
    // The same square its own page draws.
    const page = recordShape({ lon: -1.85, lat: 51.43, precision_m: 1000, geometry: {} });
    expect(only?.geometry).toEqual(page.collection.features[0]?.geometry);
  });

  it("leaves out exact records, and anything a tile carries that isn't a point with an id", () => {
    expect(impreciseSquares([point(1, null), point(2, 999)]).features).toEqual([]);
    expect(
      impreciseSquares([{ id: undefined, geometry: { type: "Point", coordinates: [0, 0] }, properties: {} }]).features,
    ).toEqual([]);
  });
});

describe("recordShape", () => {
  it("draws an exact record as its own geometry, with its centre marked", () => {
    const shape = recordShape(AVENUE_RECORD);
    expect(shape.imprecise).toBe(false);
    expect(shape.collection.features.map((feature) => feature.geometry.type)).toEqual(["LineString", "Point"]);
  });

  it("draws a record published to a kilometre square as that grid square, never as a point", () => {
    const shape = recordShape(FIND_RECORD);
    expect(shape.imprecise).toBe(true);
    expect(shape.square).toMatch(/^SU\d{4}$/);
    expect(shape.collection.features).toHaveLength(1);
    const [only] = shape.collection.features;
    expect(only?.geometry.type).toBe("Polygon");
    expect(only?.properties.imprecise).toBe(true);
    expect(precisionText(FIND_RECORD.precision_m, shape.square)).toBe(
      `Published only to the one-kilometre square ${shape.square}, so the map shows the square, not a spot.`,
    );
  });

  it("draws a coarser record as a square of its own size", () => {
    const shape = recordShape({ ...FIND_RECORD, precision_m: 10_000 });
    expect(shape.square).toBeNull();
    const geometry = shape.collection.features[0]?.geometry;
    if (geometry?.type !== "Polygon") throw new Error("a coarse record is drawn as a polygon");
    const ring = geometry.coordinates[0] ?? [];
    const latSpan = Math.max(...ring.map((p) => p[1] ?? 0)) - Math.min(...ring.map((p) => p[1] ?? 0));
    expect(latSpan * 111_320).toBeCloseTo(10_000, -2);
  });

  it("falls back to the record's point when its geometry can't be drawn", () => {
    const shape = recordShape({ ...AVENUE_RECORD, geometry: { type: "Nonsense" } });
    expect(shape.collection.features).toEqual([
      {
        type: "Feature",
        geometry: { type: "Point", coordinates: [AVENUE_RECORD.lon, AVENUE_RECORD.lat] },
        properties: { imprecise: false },
      },
    ]);
  });

  it("says plainly how exact a position is", () => {
    expect(precisionText(null, null)).toBe("The source doesn't say how exact this position is.");
    expect(precisionText(25, null)).toBe("Exact to within about 25 m.");
    expect(precisionText(1, null)).toBe("Exact to about a metre.");
  });
});

describe("recordTarget", () => {
  const at = { lng: -1.85, lat: 51.43 };

  it("opens a record, zooms into a count and shows a live record, taking the topmost", () => {
    expect(recordTarget([{ layer: { id: RECORD_LAYERS.squares }, properties: { id: 7 }, id: undefined }], at)).toEqual({
      kind: "record",
      id: 7,
    });
    expect(recordTarget([{ layer: { id: RECORD_LAYERS.outlines }, properties: {}, id: 9 }], at)).toEqual({
      kind: "record",
      id: 9,
    });
    expect(
      recordTarget([{ layer: { id: RECORD_LAYERS.counts }, properties: { count: 5 }, id: undefined }], at),
    ).toEqual({
      kind: "count",
      ...at,
    });
    expect(
      recordTarget(
        [
          { layer: { id: RECORD_LAYERS.live }, properties: { source: "wilts", id: "MWI1" }, id: undefined },
          { layer: { id: RECORD_LAYERS.squares }, properties: { id: 7 }, id: undefined },
        ],
        at,
      ),
    ).toEqual({ kind: "live", source: "wilts", id: "MWI1" });
  });

  it("passes over the inside of an area that fills the whole view, and reaches what lies under it", () => {
    const region = { layer: { id: RECORD_LAYERS.fills }, properties: {}, id: 9 };
    const monument = { layer: { id: RECORD_LAYERS.fills }, properties: {}, id: 4 };
    const fillsView = (id: number): boolean => id === 9;
    // A project area the size of a county would otherwise take every click inside it.
    expect(recordTarget([region], at, fillsView)).toBeNull();
    expect(recordTarget([region, monument], at, fillsView)).toEqual({ kind: "record", id: 4 });
    // Its outline still opens it, and so does its inside once it no longer fills the view.
    expect(recordTarget([{ layer: { id: RECORD_LAYERS.outlines }, properties: {}, id: 9 }], at, fillsView)).toEqual({
      kind: "record",
      id: 9,
    });
    expect(recordTarget([region], at, () => false)).toEqual({ kind: "record", id: 9 });
    expect(recordTarget([region], at)).toEqual({ kind: "record", id: 9 });
  });

  it("ignores features it can't open", () => {
    expect(recordTarget([], at)).toBeNull();
    expect(
      recordTarget([{ layer: { id: RECORD_LAYERS.squares }, properties: { id: "x" }, id: undefined }], at),
    ).toBeNull();
    expect(recordTarget([{ layer: { id: RECORD_LAYERS.selectionPoint }, properties: {}, id: 1 }], at)).toBeNull();
  });
});

describe("sourcesOf", () => {
  it("collects a record's source and every source a count names", () => {
    expect(
      sourcesOf([
        { properties: { source: "nhle" } },
        { properties: { sources: "her,pas" } },
        { properties: { sources: "" } },
      ]).sort(),
    ).toEqual(["her", "nhle", "pas"]);
  });
});

describe("groupLinks", () => {
  const { vocab } = metaFixture;

  it("groups by what each viewer shows, in /meta's order and words, and within a group puts the most local first", () => {
    const groups = groupLinks(CONTEXT_LINKS.items, vocab);
    expect(groups.map((group) => group.label)).toEqual(["Old maps", "Aerial photographs"]);
    expect(groups[0]?.description).toBe("Maps of this place from the last two hundred years.");
    expect(groups[1]?.links.map((link) => link.key)).toEqual(["he-apex-viewer", "britain-from-above-map"]);
  });

  it("drops links that aren't web addresses", () => {
    const keys = groupLinks(CONTEXT_LINKS.items, vocab).flatMap((group) => group.links.map((link) => link.key));
    expect(keys).not.toContain("hostile-link");
  });

  it("puts a viewer of a kind /meta doesn't name last, under its own name", () => {
    const [aerial, maps] = CONTEXT_LINKS.items;
    if (!aerial || !maps) throw new Error("the fixture has at least two links");
    const later = { ...maps, shows: "radio_archives" } as unknown as typeof maps;
    const groups = groupLinks([later, { ...maps, shows: "other" }, aerial], vocab);
    expect(groups.map((group) => group.label)).toEqual(["Aerial photographs", "Other", "radio_archives"]);
    expect(groups[2]?.description).toBeNull();
  });

  it("puts a viewer of an area /meta doesn't name last in its group", () => {
    const [aerial, , britain] = CONTEXT_LINKS.items;
    if (!aerial || !britain) throw new Error("the fixture has three links");
    const far = { ...aerial, key: "far", coverage: "isle_of_man" } as unknown as typeof aerial;
    const groups = groupLinks([far, britain, aerial], vocab);
    expect(groups[0]?.links.map((link) => link.key)).toEqual(["he-apex-viewer", "britain-from-above-map", "far"]);
  });
});

describe("coverageLabel", () => {
  it("names the area a viewer covers in /meta's words, or keeps a name it has no words for", () => {
    expect(coverageLabel(metaFixture.vocab, "uk")).toBe("The United Kingdom");
    expect(coverageLabel(metaFixture.vocab, "wider")).toBe("Beyond the UK too");
    expect(coverageLabel(metaFixture.vocab, "isle_of_man")).toBe("isle_of_man");
  });
});

describe("verifiedNotes", () => {
  it("explains each way the links were found, other than opening, once, in /meta's order", () => {
    const notes = verifiedNotes(CONTEXT_LINKS.items, metaFixture.vocab);
    expect(notes.map((note) => note.label)).toEqual(["Redirects", "Not checked"]);
    expect(notes[1]?.description).toBe("Nobody has checked yet that it opens.");
  });

  it("says nothing when every link was checked, or for a finding /meta has no words for", () => {
    const checked = CONTEXT_LINKS.items.map((link) => ({ ...link, verified: "yes" as const }));
    expect(verifiedNotes(checked, metaFixture.vocab)).toEqual([]);
    const later = CONTEXT_LINKS.items.map((link) => ({ ...link, verified: "tried_twice" }) as unknown as typeof link);
    expect(verifiedNotes(later, metaFixture.vocab)).toEqual([]);
  });
});

describe("elsewherePath", () => {
  it("rounds the spot to about a metre", () => {
    expect(elsewherePath(-1.854213456, 51.428612345)).toBe("/elsewhere?lon=-1.85421&lat=51.42861");
  });
});

describe("the records overlay's style", () => {
  it("draws both layers a records tile can carry, live records and the open record, all in one stack", () => {
    const style = buildStyle(
      metaFixture,
      {
        sun: DEFAULT_SUN,
        hillshadeExaggeration: 2,
        terrain: DEFAULT_TERRAIN,
        overlays: { records: { visible: true, opacity: 1 } },
        showRuledOut: false,
        showRecordCounts: false,
        failing: {},
      },
      "composite",
      { origin: "http://localhost" },
    );
    const tiles = overlaySourceId("records");
    expect(style.sources[recordsLiveSourceId(tiles)]).toMatchObject({ type: "geojson" });
    expect(style.sources[recordsSelectionSourceId(tiles)]).toMatchObject({ type: "geojson" });
    const ids = style.layers.map((layer) => layer.id);
    for (const id of Object.values(RECORD_LAYERS)) expect(ids, id).toContain(id);
    const byId = (id: string) =>
      style.layers.find((layer) => layer.id === id) as { "source-layer"?: string } | undefined;
    expect(byId(RECORD_LAYERS.squares)?.["source-layer"]).toBe("records");
    expect(byId(RECORD_LAYERS.counts)?.["source-layer"]).toBe("record_counts");
    // The open record is drawn above the records, and findings above everything.
    expect(ids.indexOf(RECORD_LAYERS.selectionPoint)).toBeGreaterThan(ids.indexOf(RECORD_LAYERS.squares));
    expect(ids.indexOf("findings-points")).toBeGreaterThan(ids.indexOf(RECORD_LAYERS.selectionPoint));
  });

  it("keeps the terrain in sight: squares only for points, outlines thin, and counts that never overlap", () => {
    const layers = recordsLayers(metaFixture, overlaySourceId("records"));
    const byId = (id: string) => layers.find((entry) => entry.layer.id === id);
    const squares = byId(RECORD_LAYERS.squares)?.layer as { filter?: unknown };
    // A record with an outline is not also given a square at its middle, nor one placed only to a square a spot.
    expect(squares.filter).toEqual([
      "all",
      ["in", ["geometry-type"], ["literal", ["Point", "MultiPoint"]]],
      ["<", ["coalesce", ["get", "precision_m"], 0], 1000],
    ]);
    const fills = byId(RECORD_LAYERS.fills);
    expect(fills?.opacity["fill-opacity"]).toBeLessThanOrEqual(0.1);
    // Outlines wait until their shapes can be read: hundreds of thousands of them would net the terrain over.
    expect((fills?.layer as { minzoom?: number } | undefined)?.minzoom).toBe(15);
    expect((byId(RECORD_LAYERS.outlines)?.layer as { minzoom?: number } | undefined)?.minzoom).toBe(15);
    const outlines = byId(RECORD_LAYERS.outlines);
    expect(outlines?.opacity["line-opacity"]).toBeLessThanOrEqual(0.6);
    const counts = byId(RECORD_LAYERS.counts)?.layer as { layout: Record<string, unknown> };
    expect(counts.layout["icon-allow-overlap"]).toBe(false);
    expect(counts.layout["icon-ignore-placement"]).toBeUndefined();
    expect(byId(RECORD_LAYERS.counts)?.opacity["icon-opacity"]).toBeLessThanOrEqual(0.75);
  });
});

describe("decodeEntities", () => {
  it("turns the common entities back into characters, once", () => {
    expect(decodeEntities("Monitoring &amp; Recording")).toBe("Monitoring & Recording");
    expect(decodeEntities("&lt;b&gt; &quot;x&quot; &#39;y&#39; &#x27;z&#x27;")).toBe(`<b> "x" 'y' 'z'`);
    // One pass only, so an escaped entity stays an entity.
    expect(decodeEntities("&amp;lt;")).toBe("&lt;");
    // Unknown names, control characters and surrogates are left as they were.
    expect(decodeEntities("&bogus; &#0; &#xD800; &#x110000;")).toBe("&bogus; &#0; &#xD800; &#x110000;");
    expect(decodeEntities("No entities")).toBe("No entities");
  });
});

describe("the record search in the address", () => {
  it("writes only what differs from a new search, with the API's names", () => {
    expect(searchToParams({ q: "", sources: [], categories: [], scope: "view" }).toString()).toBe("");
    expect(
      searchToParams({
        q: "long barrow",
        sources: ["nhle-scheduled"],
        categories: ["monument", "find"],
        scope: "everywhere",
      }).toString(),
    ).toBe("q=long+barrow&scope=everywhere&category=monument&category=find&source=nhle-scheduled");
  });

  it("reads an address back, dropping what the catalogue doesn't know", () => {
    const params = new URLSearchParams(
      `q=${"x".repeat(250)}&scope=nowhere&category=find&category=find&category=bogus&source=bogus&source=${metaFixture.sources[0]?.key}`,
    );
    const terms = searchFromParams(params, metaFixture);
    expect(terms.q).toHaveLength(200);
    expect(terms.scope).toBe("view");
    expect(terms.categories).toEqual(["find"]);
    expect(terms.sources).toEqual([metaFixture.sources[0]?.key]);
  });

  it("cuts an address's search at the length the server gives, whatever it is", () => {
    const meta = { ...metaFixture, limits: { ...metaFixture.limits, records: { query_max_chars: 12 } } };
    expect(searchFromParams(new URLSearchParams(`q=${"x".repeat(250)}`), meta).q).toHaveLength(12);
  });

  it("keeps a long search whole when the server hasn't said how long one may be", () => {
    const { limits: _limits, ...older } = metaFixture;
    expect(searchFromParams(new URLSearchParams(`q=${"x".repeat(250)}`), older).q).toHaveLength(250);
  });
});

describe("recordPath", () => {
  it("encodes the id, so it can only ever name a record's page", () => {
    expect(recordPath(101)).toBe("/r/101");
    expect(recordPath("../account?x=1")).toBe("/r/..%2Faccount%3Fx%3D1");
  });
});

describe("spansView", () => {
  const size = { width: 1000, height: 800 };

  it("is true for pieces that reach every edge of the view between them", () => {
    expect(
      spansView(
        [
          { x: -200, y: -50 },
          { x: 600, y: 300 },
          { x: 1200, y: 900 },
        ],
        size,
      ),
    ).toBe(true);
  });

  it("is false for an area with an edge in the view, and for something long and thin across it", () => {
    expect(
      spansView(
        [
          { x: 100, y: -50 },
          { x: 1200, y: 900 },
        ],
        size,
      ),
    ).toBe(false);
    expect(
      spansView(
        [
          { x: -200, y: 380 },
          { x: 1200, y: 420 },
        ],
        size,
      ),
    ).toBe(false);
    expect(spansView([], size)).toBe(false);
  });
});

describe("a category swatch in a panel", () => {
  it("carries a 1 px outline in --text-muted, as UI.md asks, not the map squares' dark one", () => {
    const rule = /\.fc-record-swatch\s*\{([^}]*)\}/.exec(recordsCss)?.[1] ?? "";
    expect(rule).toMatch(/outline:\s*1px solid var\(--text-muted\)/);
    expect(rule).not.toContain("var(--bg)");
  });
});
