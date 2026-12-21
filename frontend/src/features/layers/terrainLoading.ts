import type { Map as MapLibreMap, MapSourceDataEvent, MapStyleDataEvent } from "maplibre-gl";

type MapDataEvent = MapSourceDataEvent | MapStyleDataEvent;

import { useEffect } from "react";
import { create } from "zustand";
import { findView, type Meta } from "../../api/meta.js";
import { isMapLive } from "../../map/MapPane.js";
import { onTileRefused, type TileRefusal } from "../../map/patientTiles.js";
import { useMapStore } from "../../map/store.js";
import { absoluteUrl, DEM_SOURCE, isCoarseTile, viewSourceId } from "../../map/style.js";
import { tileAddresses } from "../../map/tileRefresh.js";

/**
 * How long a terrain view may go on loading before the map says it is
 * being prepared. A cached tile arrives well within this. A tile that has
 * to be drawn first (Decision 0049, point 2) can take a few seconds, and
 * without a word that looks like a black map. A tile the server refuses
 * says why at once, in the server's note (`refusals` below); this is for a
 * slow tile that was not refused.
 */
export const PREPARING_AFTER_MS = 1500;

/** What the server last said when it refused a tile of the terrain in view. */
export interface TerrainRefusal {
  code: string | null;
  /** The server's words for it, or null when it gave none: the notice then says nothing. */
  note: string | null;
  /** True while the tile waits to be asked for again, false once it is given up. */
  retrying: boolean;
}

/** The two panes a terrain view can be in: the map, and the comparison laid over it. */
export type TerrainPane = "main" | "compare";

interface TerrainLoadingState {
  /** True while the terrain in view has been loading for longer than `PREPARING_AFTER_MS`. */
  preparing: boolean;
  /**
   * The latest refusal of a tile of the terrain in each pane. One being asked
   * for again is forgotten once the terrain is in, or the map moves. One
   * given up leaves its part of the pane blank, so it is kept until another
   * view is chosen for that pane, or the pane comes to rest having drawn a
   * tile of its terrain and had none refused since it last rested. A refusal
   * being asked for again never replaces one given up.
   */
  refusals: Record<TerrainPane, TerrainRefusal | null>;
  setPreparing: (preparing: boolean) => void;
  setRefusal: (pane: TerrainPane, refusal: TerrainRefusal | null) => void;
}

export const useTerrainLoading = create<TerrainLoadingState>()((set, get) => ({
  preparing: false,
  refusals: { main: null, compare: null },
  setPreparing: (preparing) => {
    if (get().preparing !== preparing) set({ preparing });
  },
  setRefusal: (pane, refusal) => {
    const { refusals } = get();
    const current = refusals[pane];
    // A tile given up leaves its part blank however the others fare, so one asked for again never replaces it.
    if (refusal?.retrying && current !== null && !current.retrying) return;
    const same =
      current?.code === refusal?.code && current?.note === refusal?.note && current?.retrying === refusal?.retrying;
    if (!same) set({ refusals: { ...refusals, [pane]: refusal } });
  },
}));

/**
 * The refusal the map notice speaks of: the main pane's, or else the
 * comparison pane's. One with the server's words comes before one without,
 * which the notice can't say anything about.
 */
export function shownRefusal(state: Pick<TerrainLoadingState, "refusals">): TerrainRefusal | null {
  const { main, compare } = state.refusals;
  if (main?.note == null && compare?.note != null) return compare;
  return main ?? compare;
}

/** The map source that holds the pixels of a terrain view, or null for a view that isn't terrain. */
export function terrainSourceOf(meta: Meta, viewId: string): string | null {
  const view = findView(meta, viewId);
  if (view?.group !== "lidar") return null;
  return view.type === "raking" ? DEM_SOURCE : viewSourceId(view.id);
}

/**
 * The start of every tile address of a terrain view, up to its first
 * placeholder, absolute as the map asks for it. Null for a view that isn't
 * terrain. A tile token that changes (`?v=`) comes after it.
 */
export function terrainTilePrefix(meta: Meta, viewId: string, origin: string): string | null {
  const source = terrainSourceOf(meta, viewId);
  const template = source === null ? undefined : tileAddresses(meta).get(source)?.[0];
  if (template === undefined) return null;
  const absolute = absoluteUrl(template, origin);
  const placeholder = absolute.indexOf("{");
  return placeholder === -1 ? absolute : absolute.slice(0, placeholder);
}

/**
 * Whether a refused tile is one of a terrain view's own, given the start of
 * that view's tile addresses (`terrainTilePrefix`). A tile of the coarse
 * stand-in under the view starts the same and isn't: the sharp tiles draw
 * over it, so one that doesn't arrive leaves nothing blank to speak of.
 */
export function refusalIsOf(prefix: string | null, url: string): boolean {
  return prefix !== null && url.startsWith(prefix) && !isCoarseTile(url);
}

/**
 * Watches one pane's terrain source. For the main pane, once it has been
 * loading for a while, `useTerrainLoading` says so; when its tiles are in, or
 * the map is idle, it stops saying so. For either pane, a refusal of one of
 * its tiles is noted at once, with its code and note, whether the tile is
 * being asked for again or was given up.
 *
 * A move doesn't mend a tile given up: MapLibre keeps a failed tile that is
 * still in view and doesn't ask for it again. So the refusal is forgotten
 * only once the pane is idle having drawn a tile of the terrain, and had none
 * refused, since it was last idle. That is so after a move to ground that
 * draws, and after another attempt at the source that succeeds, which loads
 * its tiles again with no move at all. A move that brought no tiles leaves
 * it said. A pane that closes takes its refusal with it.
 */
export function useTerrainLoadingOnMap(meta: Meta, map: MapLibreMap | null, pane: TerrainPane): void {
  useEffect(() => {
    if (!map || !isMapLive(map)) return;
    const { setPreparing } = useTerrainLoading.getState();
    const setRefusal = (refusal: TerrainRefusal | null): void => useTerrainLoading.getState().setRefusal(pane, refusal);
    const refusal = (): TerrainRefusal | null => useTerrainLoading.getState().refusals[pane];
    const paneView = (state: { mainView: string; compareView: string | null }): string | null =>
      pane === "main" ? state.mainView : state.compareView;
    let timer: ReturnType<typeof setTimeout> | null = null;
    /** Since the map was last idle: whether a tile of the terrain was drawn, and whether one was refused. */
    let drawn = false;
    let refused = false;
    const watched = (event: MapDataEvent): boolean => {
      const view = paneView(useMapStore.getState());
      return event.dataType === "source" && view !== null && event.sourceId === terrainSourceOf(meta, view);
    };
    const settle = (): void => {
      if (timer !== null) clearTimeout(timer);
      timer = null;
      if (pane === "main") setPreparing(false);
      // A tile that was asked for again is in now. One given up still leaves its part blank.
      if (refusal()?.retrying) setRefusal(null);
    };
    const onMoveStart = (): void => {
      // The move drops the tiles that were waiting, so nothing is being asked for again.
      if (refusal()?.retrying) setRefusal(null);
    };
    const onIdle = (): void => {
      settle();
      if (drawn && !refused) setRefusal(null);
      drawn = false;
      refused = false;
    };
    const onLoading = (event: MapDataEvent): void => {
      // Only the main pane says the terrain is being prepared.
      if (pane !== "main" || !watched(event) || timer !== null || useTerrainLoading.getState().preparing) return;
      timer = setTimeout(() => {
        timer = null;
        setPreparing(true);
      }, PREPARING_AFTER_MS);
    };
    const onData = (event: MapDataEvent): void => {
      if (!watched(event) || event.dataType !== "source") return;
      if (event.tile) drawn = true;
      if (event.isSourceLoaded) settle();
    };
    const onRefused = ({ url, code, note, retrying }: TileRefusal): void => {
      const view = paneView(useMapStore.getState());
      const prefix = view === null ? null : terrainTilePrefix(meta, view, window.location.origin);
      if (!refusalIsOf(prefix, url)) return;
      refused = true;
      setRefusal({ code, note, retrying });
    };
    const stopListening = onTileRefused(onRefused);
    const unsubscribe = useMapStore.subscribe((next, previous) => {
      if (paneView(next) !== paneView(previous)) setRefusal(null);
    });
    map.on("dataloading", onLoading);
    map.on("sourcedata", onData);
    map.on("idle", onIdle);
    map.on("movestart", onMoveStart);
    return () => {
      stopListening();
      unsubscribe();
      map.off("dataloading", onLoading);
      map.off("sourcedata", onData);
      map.off("idle", onIdle);
      map.off("movestart", onMoveStart);
      settle();
      setRefusal(null);
    };
  }, [meta, map, pane]);
}
