import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { useLocation } from "react-router";
import type { ProfileLimits } from "../../../api/meta.js";
import { useMapStore } from "../../../map/store.js";
import { terrainKeys } from "../keys.js";
import { fetchProfile, profileWait } from "./api.js";
import { LINE_PARAM, type LngLat, PROFILE_PATH, parseLine } from "./line.js";

/** The server's limits on a profile, from `/meta`, or undefined from a server that doesn't give them. */
export function useProfileLimits(): ProfileLimits | undefined {
  return useMapStore((state) => state.meta?.limits?.profile);
}

export interface ProfileLine {
  /** True on the profile panel's address. */
  open: boolean;
  points: LngLat[];
}

/** The line in the address, when the profile panel's address is the one showing. */
export function useProfileLine(): ProfileLine {
  const { pathname, search } = useLocation();
  const open = pathname === PROFILE_PATH;
  const raw = open ? new URLSearchParams(search).get(LINE_PARAM) : null;
  // Parsed once per address, so the same line is the same array from render to render.
  const maxPoints = useProfileLimits()?.max_points ?? null;
  const points = useMemo(() => parseLine(raw, maxPoints), [raw, maxPoints]);
  return { open, points };
}

/**
 * The heights along a line, from `POST /terrain/profile`. The panel and the
 * map both ask, and share the one answer. A profile the server puts off with
 * a wait, as a rate limit or a terrain refusal does, is asked for once more
 * after that wait. Any other failure, or a second refusal, is not retried:
 * the panel says what went wrong and offers to try again.
 */
export function useProfileQuery(points: readonly LngLat[]) {
  const maxSamples = useProfileLimits()?.max_samples ?? null;
  return useQuery({
    queryKey: terrainKeys.profile(points),
    queryFn: ({ signal }) => fetchProfile(points, maxSamples, signal),
    enabled: points.length >= 2,
    staleTime: Number.POSITIVE_INFINITY,
    retry: (failures, error) => failures < 1 && profileWait(error) !== null,
    retryDelay: (_failures, error) => profileWait(error) ?? 0,
  });
}
