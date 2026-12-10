import { queryOptions, type UseQueryResult, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { apiFetch, isTransient } from "./client.js";
import { type Meta, MetaError, parseMeta } from "./meta.js";

export const META_QUERY_KEY = ["meta"] as const;

export const USE_FIXTURES = import.meta.env.VITE_USE_FIXTURES === "1";

/** The fixture, loaded on demand so it stays out of a normal build. */
async function fixtureMeta(): Promise<Meta> {
  const { metaFixture } = await import("../test/fixtures/meta.js");
  return parseMeta(metaFixture);
}

/**
 * Fetch and check `/meta`. `index.html` is never cached but `/meta` may be
 * kept for five minutes, so just after a deploy the browser can hand the new
 * interface the old server's copy, which `parseMeta` refuses. A copy it
 * refuses is therefore asked for once more past the browser's cache, and
 * only a second refusal fails. A request that fails isn't asked again here.
 */
export async function fetchMeta(signal?: AbortSignal): Promise<Meta> {
  if (USE_FIXTURES) return fixtureMeta();
  const cached = await apiFetch<unknown>("/meta", { signal });
  try {
    return parseMeta(cached);
  } catch (error) {
    if (!(error instanceof MetaError)) throw error;
    return fetchFreshMeta(signal);
  }
}

/** Fetch and check `/meta` past the browser's cache, for a caller whose copy may be behind the server. */
export async function fetchFreshMeta(signal?: AbortSignal): Promise<Meta> {
  if (USE_FIXTURES) return fixtureMeta();
  return parseMeta(await apiFetch<unknown>("/meta", { signal, cache: "reload" }));
}

/** How long to wait before the one automatic second attempt. */
export const META_RETRY_DELAY_MS = 600;

/**
 * Vocabularies, tier definitions and the layer catalogue. Fetched once at
 * start-up and kept for the life of the page. A passing failure is retried
 * once before the person is told.
 */
export function useMeta(): UseQueryResult<Meta, Error> {
  return useQuery({
    queryKey: META_QUERY_KEY,
    queryFn: ({ signal }) => fetchMeta(signal),
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: Number.POSITIVE_INFINITY,
    retry: (failureCount, error) => failureCount < 1 && isTransient(error),
    retryDelay: META_RETRY_DELAY_MS,
  });
}

/** How often the newer copy of `/meta` is asked for again while the page is open. */
export const NEWER_META_CHECK_MS = 30 * 60_000;

/** The newer copy, always fetched past the browser's cache: it is there to be ahead of what the page holds. */
const newerMetaQuery = queryOptions({
  queryKey: ["meta", "newer"],
  queryFn: ({ signal }) => fetchFreshMeta(signal),
  retry: false,
});

/**
 * The newest copy of `/meta` this page holds. The map, and everything else
 * built when the page opened, keeps the page's first copy, because a changed
 * copy would build the map again. This copy sits beside it for what can take
 * a newer answer while the page is open: tile addresses and the rules of next
 * steps. It starts as the page's own copy, and is asked for again every half
 * hour and when the window regains focus after that long, once however many
 * readers it has.
 */
export function useNewerMeta(meta: Meta): Meta {
  const newer = useQuery({
    ...newerMetaQuery,
    // The copy on hand is current when the page opens. Checking starts later.
    initialData: meta,
    initialDataUpdatedAt: Date.now(),
    staleTime: NEWER_META_CHECK_MS,
    refetchInterval: NEWER_META_CHECK_MS,
    refetchOnWindowFocus: true,
  });
  return newer.data;
}

/** How long a caller waits for `/meta` asked again before it goes on without the answer. */
export const META_ASK_WAIT_MS = 10_000;

/**
 * Ask for the newer copy of `/meta` (`useNewerMeta`) again now, when the
 * page meets something neither of its copies names, as a page opened before
 * a deploy does with what the deploy added. `missing` names the thing, and is
 * null when nothing is missing. It is asked when the component meets the
 * thing, and not again while that stays the thing missing, so an answer that
 * still doesn't name it, or no answer, leaves the page as it was. True while
 * a caller might wait for the answer: until it comes or the ask fails, and
 * for no longer than `META_ASK_WAIT_MS`, since a request can hang.
 */
export function useAskingMetaAgain(missing: string | null): boolean {
  const client = useQueryClient();
  const [doneFor, setDoneFor] = useState<string | null>(null);
  useEffect(() => {
    if (missing === null) return;
    let wanted = true;
    const done = () => {
      if (wanted) setDoneFor(missing);
    };
    client.query(newerMetaQuery).then(done, done);
    const limit = setTimeout(done, META_ASK_WAIT_MS);
    return () => {
      wanted = false;
      clearTimeout(limit);
    };
  }, [client, missing]);
  return missing !== null && doneFor !== missing;
}
