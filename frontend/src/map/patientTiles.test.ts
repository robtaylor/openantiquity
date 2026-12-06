import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";
import { apiError } from "../test/apiRoutes.js";
import {
  isSupplyNotSetUp,
  loadPatiently,
  MAX_TRIES,
  MAX_WAIT_MS,
  onTileRefused,
  patientUrl,
  plainUrl,
  registerPatientTiles,
  type TileRefusal,
} from "./patientTiles.js";

const ORIGIN = "https://openantiquity.org";
const TILE = `${ORIGIN}/tiles/lidar/composite/15/16198/10594.png?v=abc`;

/** A tile drawn, with the headers given. */
function drawn(headers: Record<string, string> = {}): Response {
  return new Response("png", { status: 200, headers });
}

/** Every refusal the loader reports while `run` runs. */
async function refusalsDuring(run: () => Promise<unknown>): Promise<TileRefusal[]> {
  const heard: TileRefusal[] = [];
  const stop = onTileRefused((refusal) => heard.push(refusal));
  try {
    await run().catch(() => undefined);
  } finally {
    stop();
  }
  return heard;
}

/** A loader whose waits are noted and take no time, and whose fetch gives each answer in turn. */
function harness(answers: Array<Response | Error>) {
  const waits: number[] = [];
  const asked: string[] = [];
  const fetch = vi.fn(async (url: RequestInfo | URL) => {
    asked.push(String(url));
    const next = answers.shift();
    if (next === undefined) throw new Error("asked more often than the test allowed for");
    if (next instanceof Error) throw next;
    return next;
  });
  const wait = vi.fn(async (ms: number) => {
    waits.push(ms);
  });
  const load = (controller = new AbortController()) =>
    loadPatiently({ url: patientUrl(TILE, ORIGIN) }, controller, { fetch, wait, random: () => 0 });
  return { load, waits, asked, fetch };
}

describe("before the protocol is registered", () => {
  it("leaves every address alone, so MapLibre fetches it itself", async () => {
    vi.resetModules();
    const fresh = await import("./patientTiles.js");
    expect(fresh.patientUrl(TILE, ORIGIN)).toBe(TILE);
  });
});

const protocols = new Map<string, unknown>();
beforeAll(() => {
  registerPatientTiles((name, load) => protocols.set(name, load));
});

describe("which tiles are asked for patiently", () => {
  it("registers a protocol for each scheme a tile address can have", () => {
    expect([...protocols.keys()].sort()).toEqual(["patient+http", "patient+https"]);
  });

  it("wraps this site's own tiles and gives the address back unchanged", () => {
    const wrapped = patientUrl(TILE, ORIGIN);
    expect(wrapped).toBe(`patient+${TILE}`);
    expect(plainUrl(wrapped)).toBe(TILE);
  });

  it("keeps the template's braces", () => {
    const template = `${ORIGIN}/tiles/lidar/composite/{z}/{x}/{y}.png?v=abc`;
    expect(plainUrl(patientUrl(template, ORIGIN))).toBe(template);
  });

  it("wraps the height tiles too", () => {
    const dem = `${ORIGIN}/tiles/dem/{z}/{x}/{y}.png?v=abc`;
    expect(patientUrl(dem, ORIGIN)).toBe(`patient+${dem}`);
  });

  it("leaves other people's tiles, and tiles of ours the server never puts off, alone", () => {
    const theirs = "https://tiles.example.org/tiles/lidar/{z}/{x}/{y}.png";
    expect(patientUrl(theirs, ORIGIN)).toBe(theirs);
    const records = `${ORIGIN}/tiles/records/{z}/{x}/{y}.mvt?v=abc`;
    expect(patientUrl(records, ORIGIN)).toBe(records);
  });
});

describe("a tile the server is too busy to draw", () => {
  it("is asked for again after the wait the server named, and then drawn", async () => {
    const { load, waits, asked } = harness([
      apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } }),
      drawn(),
    ]);

    const loaded = await load();

    expect(new TextDecoder().decode(loaded.data)).toBe("png");
    expect(asked).toEqual([TILE, TILE]);
    expect(waits).toEqual([1000]);
  });

  it("waits a little longer each time it is put off", async () => {
    const busy = () => apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } });
    const { load, waits } = harness([busy(), busy(), busy(), drawn()]);

    await load();

    expect(waits).toHaveLength(3);
    expect(waits[1]).toBeGreaterThan(waits[0] ?? 0);
    expect(waits[2]).toBeGreaterThan(waits[1] ?? 0);
  });

  it("is given up as failed once it has been put off too often, with the status the server gave", async () => {
    const { load, fetch, waits } = harness(
      Array.from({ length: MAX_TRIES }, () =>
        apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } }),
      ),
    );

    await expect(load()).rejects.toMatchObject({ status: 503, url: TILE });
    expect(fetch).toHaveBeenCalledTimes(MAX_TRIES);
    expect(waits.reduce((sum, ms) => sum + ms, 0)).toBeLessThanOrEqual(MAX_WAIT_MS);
  });

  it("isn't asked for again sooner than the server says, so a wait past the limit fails it at once", async () => {
    const { load, waits, fetch } = harness([
      apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "600" } }),
    ]);

    await expect(load()).rejects.toMatchObject({ status: 503 });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(waits).toEqual([]);
  });

  it("is asked for again once its wait has run out the limit, and no more", async () => {
    const unavailable = () => apiError(503, "elevation_unavailable", "Not now.", { headers: { "Retry-After": "20" } });
    const { load, waits, fetch } = harness([unavailable(), unavailable()]);

    await expect(load()).rejects.toMatchObject({ status: 503, code: "elevation_unavailable" });
    expect(fetch).toHaveBeenCalledTimes(2);
    expect(waits).toEqual([20_000]);
    expect(waits.reduce((sum, ms) => sum + ms, 0)).toBeLessThanOrEqual(MAX_WAIT_MS);
  });

  it("stops waiting when the map no longer wants the tile", async () => {
    const controller = new AbortController();
    const fetch = vi.fn(async () => apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } }));
    const wait = vi.fn(async (_ms: number, signal: AbortSignal) => {
      controller.abort();
      signal.throwIfAborted();
    });

    const loading = loadPatiently({ url: patientUrl(TILE, ORIGIN) }, controller, { fetch, wait, random: () => 0 });

    await expect(loading).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("a tile the server is limiting", () => {
  it("is asked for again after the wait a rate limit names, as a busy one is", async () => {
    const { load, waits } = harness([
      apiError(429, "rate_limited", "Not now.", { headers: { "Retry-After": "2" } }),
      drawn(),
    ]);

    const loaded = await load();

    expect(new TextDecoder().decode(loaded.data)).toBe("png");
    expect(waits).toEqual([2000]);
  });

  it("fails at once when a rate limit names no wait", async () => {
    const { load, fetch } = harness([apiError(429, "rate_limited")]);

    await expect(load()).rejects.toMatchObject({ status: 429, code: "rate_limited" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("a tile asking again won't help", () => {
  it.each(["elevation_supply_refused", "elevation_credentials_missing"])(
    "is answered as a tile with nothing in it when it is refused as %s, whatever wait it names",
    async (code) => {
      const { load, fetch, waits } = harness([apiError(503, code, "Not now.", { headers: { "Retry-After": "1" } })]);

      const loaded = await load();

      expect(loaded.data.byteLength).toBe(0);
      expect(loaded.cacheControl ?? null).toBeNull();
      expect(loaded.expires ?? null).toBeNull();
      expect(fetch).toHaveBeenCalledTimes(1);
      expect(waits).toEqual([]);
    },
  );

  it("still says why, as a tile given up", async () => {
    const { load } = harness([
      apiError(503, "elevation_credentials_missing", "Not now.", { headers: { "Retry-After": "20" } }),
    ]);

    const heard = await refusalsDuring(load);

    expect(heard).toEqual([
      { url: TILE, status: 503, code: "elevation_credentials_missing", note: null, retrying: false },
    ]);
  });

  it("is asked for once each time the map asks for it", async () => {
    const refusal = () => apiError(503, "elevation_supply_refused");
    const { load, fetch } = harness([refusal(), refusal()]);

    await load();
    await load();

    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("is told apart by its code, so the map's notice can say the supply isn't set up", () => {
    expect(isSupplyNotSetUp("elevation_credentials_missing")).toBe(true);
    expect(isSupplyNotSetUp("elevation_supply_refused")).toBe(true);
    expect(isSupplyNotSetUp("tiles_busy")).toBe(false);
    expect(isSupplyNotSetUp(null)).toBe(false);
  });
});

describe("a tile waiting while the page is hidden", () => {
  let hidden = false;
  beforeEach(() => {
    hidden = true;
    vi.spyOn(document, "visibilityState", "get").mockImplementation(() => (hidden ? "hidden" : "visible"));
  });
  afterEach(() => {
    hidden = false;
  });

  it("isn't asked for again until the page is seen", async () => {
    const asked: string[] = [];
    const fetch = vi.fn(async (url: RequestInfo | URL) => {
      asked.push(String(url));
      return asked.length === 1
        ? apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } })
        : drawn();
    });
    const loading = loadPatiently({ url: patientUrl(TILE, ORIGIN) }, new AbortController(), {
      fetch,
      wait: async () => undefined,
      random: () => 0,
    });

    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(fetch).toHaveBeenCalledTimes(1);

    hidden = false;
    document.dispatchEvent(new Event("visibilitychange"));
    await expect(loading).resolves.toBeDefined();
    expect(fetch).toHaveBeenCalledTimes(2);
  });

  it("waits a moment at random once the page is seen, so the tiles it held don't all go at once", async () => {
    const waits: number[] = [];
    const fetch = vi.fn(async () =>
      fetch.mock.calls.length === 1
        ? apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } })
        : drawn(),
    );
    const loading = loadPatiently({ url: patientUrl(TILE, ORIGIN) }, new AbortController(), {
      fetch,
      wait: async (ms: number) => {
        waits.push(ms);
      },
      random: () => 0.5,
    });
    await new Promise((resolve) => setTimeout(resolve, 20));

    hidden = false;
    document.dispatchEvent(new Event("visibilitychange"));
    await loading;

    expect(waits).toEqual([1200, 200]);
  });

  it("stops waiting when the map no longer wants the tile", async () => {
    const controller = new AbortController();
    const fetch = vi.fn(async () => apiError(503, "tiles_busy", "Not now.", { headers: { "Retry-After": "1" } }));
    const loading = loadPatiently({ url: patientUrl(TILE, ORIGIN) }, controller, {
      fetch,
      wait: async () => undefined,
      random: () => 0,
    });
    await new Promise((resolve) => setTimeout(resolve, 20));
    controller.abort();

    await expect(loading).rejects.toMatchObject({ name: "AbortError" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe("what is said about a refusal", () => {
  it("names each refusal's code and whether it is being asked for again", async () => {
    const { load } = harness([
      apiError(503, "elevation_preparing", "Not now.", { headers: { "Retry-After": "20" } }),
      apiError(503, "tiles_busy", "Not now.", { note: "The terrain server is busy.", headers: { "Retry-After": "1" } }),
      drawn(),
    ]);

    const heard = await refusalsDuring(load);

    expect(heard).toEqual([
      { url: TILE, status: 503, code: "elevation_preparing", note: null, retrying: true },
      { url: TILE, status: 503, code: "tiles_busy", note: "The terrain server is busy.", retrying: true },
    ]);
  });

  it("says when a refused tile is given up", async () => {
    const { load } = harness([apiError(502, "elevation_fetch_failed")]);

    const heard = await refusalsDuring(load);

    expect(heard).toEqual([{ url: TILE, status: 502, code: "elevation_fetch_failed", note: null, retrying: false }]);
  });

  it("has no code for a refusal that isn't the server's own envelope", async () => {
    const { load } = harness([new Response("<html>Bad gateway</html>", { status: 502 })]);

    const heard = await refusalsDuring(load);

    expect(heard).toEqual([{ url: TILE, status: 502, code: null, note: null, retrying: false }]);
  });

  it("stops telling a listener once it has stopped listening", async () => {
    const heard: TileRefusal[] = [];
    const stop = onTileRefused((refusal) => heard.push(refusal));
    stop();
    const { load } = harness([apiError(404, "not_found")]);

    await expect(load()).rejects.toMatchObject({ status: 404 });
    expect(heard).toEqual([]);
  });
});

describe("a tile that fails for another reason", () => {
  it("fails at once when the server is unavailable and names no wait", async () => {
    const { load, fetch, waits } = harness([apiError(503, "tiles_busy")]);

    await expect(load()).rejects.toMatchObject({ status: 503 });
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(waits).toEqual([]);
  });

  it("fails at once on any other refusal", async () => {
    const { load, fetch } = harness([apiError(404, "not_found")]);

    await expect(load()).rejects.toMatchObject({ status: 404, url: TILE, code: "not_found" });
    expect(fetch).toHaveBeenCalledTimes(1);
  });

  it("passes on a failure to reach the server", async () => {
    const { load } = harness([new TypeError("Failed to fetch")]);

    await expect(load()).rejects.toThrow("Failed to fetch");
  });
});

describe("a tile that is drawn", () => {
  it("carries the server's word on how long it may be kept", async () => {
    const { load } = harness([drawn({ "Cache-Control": "public, max-age=31536000, immutable" })]);

    const loaded = await load();

    expect(loaded.cacheControl).toBe("public, max-age=31536000, immutable");
  });

  it("is asked for with the signal the map can cancel it by", async () => {
    const controller = new AbortController();
    const fetch = vi.fn(async (_url: RequestInfo | URL, init?: RequestInit) => {
      expect(init?.signal).toBe(controller.signal);
      return drawn();
    });

    await loadPatiently({ url: patientUrl(TILE, ORIGIN) }, controller, { fetch });

    expect(fetch).toHaveBeenCalledTimes(1);
  });
});
