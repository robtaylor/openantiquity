import { Plus } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import type { Meta } from "../../api/meta.js";
import { isSupplyNotSetUp } from "../../map/patientTiles.js";
import { useMapStore, useViewAreaStore } from "../../map/store.js";
import { useDrawnFindings } from "../../map/useFindingsOverlay.js";
import { useMapCover, visibleOffset } from "../../map/visibleArea.js";
import { type CoverageSummary, useCoverageStore } from "./coverage/store.js";
import { isTerrainView } from "./coverage/useCoverageOnMap.js";
import { useProfileLine } from "./profile/useProfile.js";
import { type TerrainRefusal, useTerrainLoading } from "./terrainLoading.js";
import "./layers.css";

/** The lead said while the terrain here is still being drawn, whether a tile was put off for it or is slow. */
const PREPARING = "Preparing the terrain here…";

/** The words for a refused tile, in the server's own, or null when it gave none. */
export function refusalWords(refusal: TerrainRefusal): ReactNode {
  const { code, note } = refusal;
  if (note === null) return null;
  if (isSupplyNotSetUp(code)) {
    // The note is two sentences, and the first is the lead. Nothing follows: the tile isn't asked for again.
    const [, lead = note, rest = ""] = /^(.+?[.…])(?:\s+(.*))?$/s.exec(note) ?? [];
    return (
      <>
        <strong>{lead}</strong> {rest}
      </>
    );
  }
  return (
    <>
      <strong>{note}</strong> {refusal.retrying ? "Asking again in a moment." : "Those parts are blank for now."}
    </>
  );
}

/**
 * A live region that is always on the page, so a screen reader hears the
 * words it is given. Many ignore a region that arrives already holding them.
 */
function LiveNotice({ testId, children }: { testId: string; children: ReactNode }) {
  return (
    <div className="fc-map-notice__live" role="status">
      {children === null ? null : (
        <p className="fc-map-notice" data-testid={testId}>
          {children}
        </p>
      )}
    </div>
  );
}

/**
 * Says so on the map when a terrain view has nothing to draw, so a blank or
 * black area isn't read as flat ground: when the server refused a tile of
 * it, by what the refusal's code says; while the terrain is still loading;
 * where the whole view or some squares in it have no one-metre elevation;
 * and when zoomed out below the zoom `/meta` gives for the one-metre data,
 * where the words depend on whether the national overview is built.
 */
export function CoverageNotice({ meta }: { meta: Meta }) {
  const terrain = useMapStore((state) => isTerrainView(meta, state.mainView) || isTerrainView(meta, state.compareView));
  const summary = useCoverageStore((state) => state.summary);
  const preparing = useTerrainLoading((state) => state.preparing);
  const refusal = useTerrainLoading((state) => state.refusal);
  const zoomedOut = useViewAreaStore((state) => state.bounds !== null && state.zoom < meta.terrain.fine_minzoom);
  const words = terrain ? terrainWords(meta, { summary, preparing, refusal, zoomedOut }) : null;
  return <LiveNotice testId="coverage-notice">{words}</LiveNotice>;
}

/** What the coverage notice says about a terrain view on screen, most pressing first, or null for nothing. */
function terrainWords(
  meta: Meta,
  state: {
    summary: CoverageSummary;
    preparing: boolean;
    refusal: TerrainRefusal | null;
    zoomedOut: boolean;
  },
): ReactNode {
  const { summary, preparing, refusal, zoomedOut } = state;
  const refused = refusal === null ? null : refusalWords(refusal);
  if (refused !== null) return refused;
  if (preparing) {
    return (
      <>
        <strong>{PREPARING}</strong> The first look at a place can take a few seconds.
      </>
    );
  }
  if (summary.status === "ready" && summary.gaps > 0) {
    return summary.gaps === summary.cells ? (
      <>
        <strong>No one-metre LIDAR here.</strong> The terrain views have nothing to show in this area yet.
      </>
    ) : (
      "Shaded squares have no one-metre LIDAR, so they show nothing, not flat ground."
    );
  }
  if (zoomedOut) {
    return meta.terrain.overview.built === true
      ? "Zoomed out this far, the terrain is a coarse overview. Zoom in for the one-metre detail."
      : "Zoomed out this far, only places someone has looked at closely are drawn. Zoom in to see the rest.";
  }
  return null;
}

/**
 * Says so on the map when the server sent fewer findings than there are in
 * view, as it does past a set number for one box. What came is drawn, and
 * zooming in shows the rest. It goes when an answer is whole again.
 */
export function FindingsCutShortNotice() {
  const cutShort = useDrawnFindings((state) => state.cutShort);
  return (
    <LiveNotice testId="findings-cut-short-notice">
      {cutShort ? "Not every finding in view is drawn. Zoom in to see the rest." : null}
    </LiveNotice>
  );
}

/**
 * A cross at the middle of the part of the map that shows, clear of the panel
 * or the sheet, while a profile is drawn, where "Add a point at the cross"
 * puts one.
 */
export function ProfileCrosshair() {
  const { open } = useProfileLine();
  const cover = useMapCover((state) => state.cover);
  if (!open) return null;
  const offset = visibleOffset(cover);
  const style: CSSProperties = { left: `calc(50% + ${offset.x}px)`, top: `calc(50% + ${offset.y}px)` };
  return (
    <span className="fc-map-crosshair" aria-hidden="true" data-testid="profile-crosshair" style={style}>
      <Plus size={28} strokeWidth={1.5} />
    </span>
  );
}
