import { Copy } from "lucide-react";
import { memo, useId, useMemo, useRef, useState } from "react";
import { type GeoPoint, isFromFineData, type KnownElevationStatus } from "../api/geo.js";
import type { Meta } from "../api/meta.js";
import { USE_FIXTURES } from "../api/useMeta.js";
import { copyWithToast } from "../ui/clipboard.js";
import { useDismiss } from "../ui/useDismiss.js";
import { Attribution, attributionText, useAttributions } from "./attribution.js";
import { formatGridRef, wgs84ToGrid } from "./gridref.js";
import { useMapStore, usePointerStore } from "./store.js";
import { usePointDetail } from "./usePointDetail.js";
import { useMapCover, visibleCentre } from "./visibleArea.js";

/**
 * Figures in the grid reference shown in the readout: six, a 100 m square.
 * The conversion behind it is out by up to six metres in Great Britain (see
 * gridref.ts), which is enough to put the last digit of a 10 m reference in
 * the wrong square. The exact reference comes from the backend's
 * `/geo/point` once the pointer rests, and is given in the readout's title.
 */
export const READOUT_FIGURES = 6;

/** A grid reference for display, or null where neither grid applies. */
export function gridRefText(lng: number, lat: number): string | null {
  const position = wgs84ToGrid(lng, lat);
  return position ? formatGridRef(position, READOUT_FIGURES) : null;
}

export function coordinateText(lng: number, lat: number): string {
  return `${lat.toFixed(5)}, ${lng.toFixed(5)}`;
}

/** Ground height for the readout, to the nearest 10 cm, or a dash while it is not known. */
export function heightText(metres: number | null): string {
  return metres === null ? "– m" : `${metres.toFixed(1)} m`;
}

/** A height that isn't from the one-metre data, to the nearest metre and marked as approximate. */
export function approximateHeightText(metres: number): string {
  return `≈${Math.round(metres)} m`;
}

/**
 * Why a height isn't from the one-metre LIDAR, for each `elevation_status`
 * but `ready`. A status a later server adds has no sentence, and its height
 * is still shown as approximate.
 */
const WHY_NOT_FINE: Readonly<Record<Exclude<KnownElevationStatus, "ready">, string>> = {
  none: "There is no one-metre LIDAR here at all.",
  not_mirrored: "The one-metre LIDAR here exists, but this site hasn't fetched it yet.",
  preparing: "The one-metre LIDAR here is being fetched now.",
  failed: "The one-metre LIDAR here couldn't be read the last time it was tried.",
};

function whyNotFine(status: string): string | undefined {
  return Object.hasOwn(WHY_NOT_FINE, status) ? WHY_NOT_FINE[status as keyof typeof WHY_NOT_FINE] : undefined;
}

/**
 * The readout's height and its title, which says where the height came
 * from. `caveat` is true when the height is approximate or missing, and the
 * title is then the reason, which the readout also puts in the page.
 */
export function heightReadout(
  detail: GeoPoint | null,
  where: string,
): { text: string; title: string; caveat: boolean } {
  if (detail === null) {
    return { text: heightText(null), title: `Ground height ${where}, shown once the pointer rests`, caveat: false };
  }
  if (isFromFineData(detail)) {
    return {
      text: heightText(detail.elevation),
      title: `Ground height ${where}, in metres above sea level, from the one-metre LIDAR`,
      caveat: false,
    };
  }
  const why = whyNotFine(detail.elevation_status);
  const title = (lead: string) => (why ? `${lead} ${why}` : lead);
  if (detail.elevation === null) return { text: heightText(null), title: title(`No height ${where}.`), caveat: true };
  return {
    text: approximateHeightText(detail.elevation),
    title: title(`Approximate ground height ${where}, from the coarser national overview.`),
    caveat: true,
  };
}

/**
 * An approximate or missing height, and why. A title reaches only a mouse, so
 * the height is a button that shows the reason above the bar to a keyboard or
 * a finger, and closes again on Escape or a press elsewhere. While it is
 * closed the reason is in the page as visually hidden text, so a screen reader
 * reads it in line after the height.
 */
function HeightWithReason({ text, reason }: { text: string; reason: string }) {
  const [open, setOpen] = useState(false);
  const reasonId = useId();
  const ref = useRef<HTMLSpanElement>(null);
  useDismiss(ref, open, () => setOpen(false));
  return (
    <span className="fc-status__why" ref={ref}>
      <button
        type="button"
        className="fc-status__item fc-status__height fc-mono"
        title={reason}
        aria-expanded={open}
        aria-controls={reasonId}
        data-testid="status-height"
        onClick={() => setOpen((shown) => !shown)}
      >
        {text}
      </button>
      <span id={reasonId} className={open ? "fc-status__why-text" : "fc-visually-hidden"}>
        {reason}
      </span>
    </span>
  );
}

/**
 * The parts of the readout that follow the pointer. Kept apart from the
 * credits so that a pointer move re-renders only these.
 */
function PointerReadout({ compact }: { compact: boolean }) {
  const pointer = usePointerStore((state) => state.position);
  const camera = useMapStore((state) => state.camera);
  const cover = useMapCover((state) => state.cover);

  // With no pointer on the map, the middle of the part that isn't under the panel or the sheet.
  const position = pointer ?? visibleCentre(camera, cover);
  const gridRef = gridRefText(position.lng, position.lat);
  const where = pointer ? "under the pointer" : "at the centre of the map";
  const { detail, missing } = usePointDetail(compact ? null : position);
  const exactRef = detail?.grid_ref ?? null;
  const height = heightReadout(detail, where);

  return (
    <>
      <span
        className="fc-status__gridref fc-mono"
        title={exactRef ? `Grid reference ${where}: ${exactRef}` : `Grid reference ${where}`}
        data-testid="status-gridref"
      >
        {gridRef ?? "Off the grid"}
      </span>
      {gridRef ? (
        // Reaching the button takes the pointer off the map, so this copies the middle of the map:
        // the server's exact reference once it has answered, or the readout's own.
        <button
          type="button"
          className="fc-status__copy"
          aria-label="Copy the grid reference of the middle of the map"
          title="Copy the grid reference of the middle of the map"
          onClick={() => void copyWithToast(exactRef ?? gridRef, `Copied ${exactRef ?? gridRef}`)}
        >
          <Copy size={14} aria-hidden />
        </button>
      ) : null}
      {compact ? null : (
        <>
          <span
            className="fc-status__item fc-mono"
            title={`Latitude and longitude ${where}`}
            data-testid="status-coords"
          >
            {coordinateText(position.lng, position.lat)}
          </span>
          {missing ? null : (
            <>
              {height.caveat ? (
                <HeightWithReason text={height.text} reason={height.title} />
              ) : (
                <span className="fc-status__item fc-mono" title={height.title} data-testid="status-height">
                  {height.text}
                </span>
              )}
            </>
          )}
          <span className="fc-status__item fc-mono" title="Zoom level" data-testid="status-zoom">
            z{camera.zoom.toFixed(1)}
          </span>
        </>
      )}
    </>
  );
}

/**
 * The readout along the bottom edge: grid reference, latitude and longitude,
 * ground height, zoom and attribution. It follows the pointer, and falls back
 * to the centre of the map on touch screens, where there is no pointer to
 * follow. The height comes from the server once the pointer has rested, and
 * is left out if the server cannot give one. A height that isn't from the
 * one-metre LIDAR is shown as approximate, and pressing it says why. The compact form, for phones,
 * keeps the grid reference and attribution only, and asks the server nothing.
 */
export const StatusBar = memo(function StatusBar({ meta, compact }: { meta: Meta; compact: boolean }) {
  const attributions = useAttributions(meta);
  const creditText = useMemo(() => attributions.map(attributionText).join(" · "), [attributions]);
  const [expanded, setExpanded] = useState(false);
  const creditsId = useId();
  const creditsRef = useRef<HTMLDivElement>(null);
  useDismiss(creditsRef, expanded, () => setExpanded(false));

  return (
    <footer className={compact ? "fc-status fc-status--compact" : "fc-status"}>
      <PointerReadout compact={compact} />
      {USE_FIXTURES ? (
        <span className="fc-status__flag" title="Running on fixture data with no backend">
          {compact ? "Fixtures" : "Fixture data"}
        </span>
      ) : null}
      <div className="fc-status__credits" ref={creditsRef}>
        <button
          type="button"
          className="fc-status__credits-button"
          aria-expanded={expanded}
          aria-controls={creditsId}
          title="Show all map credits"
          onClick={() => setExpanded((open) => !open)}
        >
          {creditText || "Map credits"}
        </button>
        {expanded ? (
          <div className="fc-status__credits-list" id={creditsId}>
            <p className="fc-status__credits-title">Map data</p>
            <ul>
              {attributions.map((line) => (
                <li key={line}>
                  <Attribution html={line} />
                </li>
              ))}
            </ul>
          </div>
        ) : null}
      </div>
    </footer>
  );
});
