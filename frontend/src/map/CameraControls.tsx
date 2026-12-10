import { Grid2x2, LocateFixed, Minus, Navigation2, Plus } from "lucide-react";
import { IconButton } from "../ui/IconButton.js";
import { toast } from "../ui/toastStore.js";
import { LIMITS } from "./permalink.js";
import { useMapStore } from "./store.js";

/** The closest zoom a jump to the person's location needs to come in to. */
export const LOCATE_MIN_ZOOM = 15;

const LOCATE_FAILURES: Record<number, string> = {
  1: "Location is switched off for this site. Allow it in your browser's settings to jump to where you are.",
  2: "Your location isn't available just now.",
  3: "Finding your location took too long. Try again.",
};

/**
 * Zoom buttons and a compass, for the column of floating buttons on the map.
 *
 * A touch screen has no one-finger way to zoom out, and a two-finger twist
 * turns the map with nothing else on screen to say so. The compass appears
 * whenever the map is turned, points to north, and turns the map back
 * north-up when pressed. It leaves the tilt alone, so pressing it in 3D
 * keeps the 3D view. The 3D button is the way back to a flat map. A map
 * tilted any other way, by Ctrl and drag or two fingers, gets a plan-view
 * button that looks straight down again, north-up.
 */
export function CameraControls() {
  const zoom = useMapStore((state) => state.camera.zoom);
  const bearing = useMapStore((state) => state.camera.bearing);
  const zoomBy = useMapStore((state) => state.zoomBy);
  const resetNorth = useMapStore((state) => state.resetNorth);
  const tilted = useMapStore((state) => state.camera.pitch >= 1);
  const requestCamera = useMapStore((state) => state.requestCamera);
  const turned = bearing !== 0;
  const canLocate = typeof navigator !== "undefined" && "geolocation" in navigator;

  // The position goes to the map and nowhere else.
  const locate = (): void => {
    navigator.geolocation.getCurrentPosition(
      ({ coords }) => {
        const { camera, requestCamera: move } = useMapStore.getState();
        move({ lng: coords.longitude, lat: coords.latitude, zoom: Math.max(camera.zoom, LOCATE_MIN_ZOOM) });
      },
      (error) => toast(LOCATE_FAILURES[error.code] ?? "Your location isn't available just now.", { kind: "error" }),
      { enableHighAccuracy: true, timeout: 15_000, maximumAge: 60_000 },
    );
  };

  return (
    <>
      <IconButton floating label="Zoom in" disabled={zoom >= LIMITS.zoom.max} onClick={() => zoomBy(1)}>
        <Plus size={20} aria-hidden />
      </IconButton>
      <IconButton floating label="Zoom out" disabled={zoom <= LIMITS.zoom.min} onClick={() => zoomBy(-1)}>
        <Minus size={20} aria-hidden />
      </IconButton>
      {canLocate ? (
        <IconButton floating label="Go to my location" onClick={locate}>
          <LocateFixed size={18} aria-hidden />
        </IconButton>
      ) : null}
      {turned ? (
        <IconButton
          floating
          label="Reset to north-up"
          title="Turn the map north-up"
          className="fc-compass"
          onClick={resetNorth}
        >
          {/* The arrow points to north on screen. */}
          <Navigation2
            size={18}
            aria-hidden
            data-testid="compass-needle"
            style={{ transform: `rotate(${-bearing}deg)` }}
          />
        </IconButton>
      ) : null}
      {tilted ? (
        <IconButton
          floating
          label="Back to plan view"
          title="Look straight down, north-up"
          onClick={() => requestCamera({ pitch: 0, bearing: 0 })}
        >
          <Grid2x2 size={18} aria-hidden />
        </IconButton>
      ) : null}
    </>
  );
}
