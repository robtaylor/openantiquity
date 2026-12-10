import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import { createElement, type ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { metaFixture } from "../test/fixtures/meta.js";
import { json } from "../test/http.js";
import { MetaError } from "./meta.js";
import {
  fetchFreshMeta,
  fetchMeta,
  META_ASK_WAIT_MS,
  NEWER_META_CHECK_MS,
  useAskingMetaAgain,
  useNewerMeta,
} from "./useMeta.js";

/** `/meta` as a server older than this build sends it, without the ladder. */
function withoutLadder(): unknown {
  const { ladder: _ladder, ...rest } = structuredClone(metaFixture);
  return rest;
}

/** Answer each `fetch` with the next of `answers`, noting what it was asked with. */
function stubFetch(...answers: Array<Response | Error>) {
  const mock = vi.fn(async (_url: string, _init?: RequestInit) => {
    const next = answers.shift();
    if (next === undefined) throw new Error("asked more often than the test allowed for");
    if (next instanceof Error) throw next;
    return next;
  });
  vi.stubGlobal("fetch", mock);
  return mock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("a copy of /meta the interface can't read", () => {
  it("is asked for once more past the browser's cache, and the fresh answer is read", async () => {
    const mock = stubFetch(json(withoutLadder()), json(metaFixture));

    await expect(fetchMeta()).resolves.toEqual(metaFixture);

    expect(mock).toHaveBeenCalledTimes(2);
    expect(mock.mock.calls[0]?.[1]?.cache).toBeUndefined();
    expect(mock.mock.calls[1]?.[1]?.cache).toBe("reload");
  });

  it("fails as before when the fresh answer can't be read either", async () => {
    const mock = stubFetch(json(withoutLadder()), json(withoutLadder()));

    await expect(fetchMeta()).rejects.toBeInstanceOf(MetaError);
    expect(mock).toHaveBeenCalledTimes(2);
  });

  it("isn't asked for again when the request itself fails", async () => {
    const mock = stubFetch(new TypeError("Failed to fetch"));

    await expect(fetchMeta()).rejects.toMatchObject({ code: "network_error" });
    expect(mock).toHaveBeenCalledTimes(1);
  });

  it("asks once when the first answer can be read", async () => {
    const mock = stubFetch(json(metaFixture));

    await expect(fetchMeta()).resolves.toEqual(metaFixture);
    expect(mock).toHaveBeenCalledTimes(1);
  });
});

describe("a fresh copy of /meta", () => {
  it("is asked for past the browser's cache at once", async () => {
    const mock = stubFetch(json(metaFixture));

    await expect(fetchFreshMeta()).resolves.toEqual(metaFixture);

    expect(mock).toHaveBeenCalledTimes(1);
    expect(mock.mock.calls[0]?.[1]?.cache).toBe("reload");
  });

  it("isn't asked for a second time when it can't be read, as it is already past the cache", async () => {
    const mock = stubFetch(json(withoutLadder()));

    await expect(fetchFreshMeta()).rejects.toBeInstanceOf(MetaError);
    expect(mock).toHaveBeenCalledTimes(1);
  });
});

/** `/meta` as a later version of the server sends it. */
const laterMeta = { ...metaFixture, app: { ...metaFixture.app, version: "0.2.0" } };

/** A place for hooks to run that shares one newer copy between them, as a page does. */
function onePage() {
  const client = new QueryClient();
  return ({ children }: { children: ReactNode }) => createElement(QueryClientProvider, { client }, children);
}

describe("the newer copy of /meta a page keeps", () => {
  it("is asked for once each half hour however many readers it has, past the browser's cache", async () => {
    vi.useFakeTimers();
    const mock = stubFetch(json(laterMeta), json(metaFixture));
    const wrapper = onePage();
    const first = renderHook(() => useNewerMeta(metaFixture), { wrapper });
    await vi.advanceTimersByTimeAsync(10 * 60_000);
    // A reader that comes later, as a finding's page does, falls into step with the first.
    const later = renderHook(() => useNewerMeta(metaFixture), { wrapper });
    await vi.advanceTimersByTimeAsync(NEWER_META_CHECK_MS - 5 * 60_000);
    expect(mock).toHaveBeenCalledTimes(1);
    expect(mock.mock.calls[0]?.[1]?.cache).toBe("reload");
    expect(first.result.current).toEqual(laterMeta);
    expect(later.result.current).toEqual(laterMeta);

    await vi.advanceTimersByTimeAsync(NEWER_META_CHECK_MS);
    expect(mock).toHaveBeenCalledTimes(2);
  });
});

describe("asking for /meta again about something the page can't name", () => {
  /** The hook under test beside a reader of the newer copy, as a finding's page has them. */
  const asked = (missing: string | null) =>
    renderHook(() => ({ asking: useAskingMetaAgain(missing), newer: useNewerMeta(metaFixture) }), {
      wrapper: onePage(),
    });

  it("asks for nothing while nothing is missing", async () => {
    const mock = stubFetch();
    const page = asked(null);
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(page.result.current.asking).toBe(false);
    expect(mock).not.toHaveBeenCalled();
  });

  it("asks at once, past the browser's cache, and says it is asking until the answer is the newer copy", async () => {
    const mock = stubFetch(json(laterMeta));
    const page = asked("need_survey");
    expect(page.result.current.asking).toBe(true);
    await waitFor(() => expect(page.result.current.asking).toBe(false));
    expect(page.result.current.newer).toEqual(laterMeta);
    expect(mock).toHaveBeenCalledTimes(1);
    expect(mock.mock.calls[0]?.[1]?.cache).toBe("reload");
  });

  it.each([
    ["fails", () => new Response("Bad gateway", { status: 502 })],
    ["can't be read", () => json(withoutLadder())],
  ])("stops asking when the ask %s, and leaves the copy it had", async (_how, answer) => {
    stubFetch(answer());
    const page = asked("need_survey");
    await waitFor(() => expect(page.result.current.asking).toBe(false));
    expect(page.result.current.newer).toEqual(metaFixture);
  });

  it("stops saying it is asking after ten seconds with no answer, as a request can hang", async () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      vi.fn(() => new Promise<Response>(() => undefined)),
    );
    const page = asked("need_survey");
    await act(() => vi.advanceTimersByTimeAsync(META_ASK_WAIT_MS - 1));
    expect(page.result.current.asking).toBe(true);
    await act(() => vi.advanceTimersByTimeAsync(1));
    expect(page.result.current.asking).toBe(false);
  });
});
