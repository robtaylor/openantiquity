import { Grid2x2, LocateFixed, Minus, Navigation2, Plus } from "lucide-react";
import { IconButton } from "../ui/IconButton.js";
import { useToastStore } from "../ui/toastStore.js";
import { LIMITS } from "./permalink.js";
import { useMapStore } from "./store.js";

/** The zoom a jump to the device's position comes in to, if the map is further out. */
const LOCATION_ZOOM = 15;

/** Ask the device where it is and move the map there, or say why it can't. */
function goToMyLocation() {
  const fail = () =>
    useToastStore.getState().show("Couldn't find your location. Check that this site may use it.", { kind: "error" });
  if (typeof navigator === "undefined" || !navigator.geolocation) {
    fail();
    return;
  }
  navigator.geolocation.getCurrentPosition(({ coords }) => {
    const { camera, requestCamera } = useMapStore.getState();
    requestCamera({ lng: coords.longitude, lat: coords.latitude, zoom: Math.max(camera.zoom, LOCATION_ZOOM) });
  }, fail);
}

/**
 * Zoom buttons and a compass, for the column of floating buttons on the map.
 *
 * A touch screen has no one-finger way to zoom out, and a two-finger twist
 * turns the map with nothing else on screen to say so. The compass appears
 * whenever the map is turned, points to north, and turns the map back
 * north-up when pressed. It leaves the tilt alone, so pressing it in 3D
 * keeps the 3D view. The 3D button is the way back to a flat map. A map
 * tilted any other way, by Ctrl and drag or two fingers, gets a plan-view
 * button that looks straight down again, north-up. A location button moves
 * the map to where the device says it is.
 */
export function CameraControls() {
  const zoom = useMapStore((state) => state.camera.zoom);
  const bearing = useMapStore((state) => state.camera.bearing);
  const zoomBy = useMapStore((state) => state.zoomBy);
  const resetNorth = useMapStore((state) => state.resetNorth);
  const tilted = useMapStore((state) => state.camera.pitch >= 1);
  const requestCamera = useMapStore((state) => state.requestCamera);
  const turned = bearing !== 0;

  return (
    <>
      <IconButton floating label="Zoom in" disabled={zoom >= LIMITS.zoom.max} onClick={() => zoomBy(1)}>
        <Plus size={20} aria-hidden />
      </IconButton>
      <IconButton floating label="Zoom out" disabled={zoom <= LIMITS.zoom.min} onClick={() => zoomBy(-1)}>
        <Minus size={20} aria-hidden />
      </IconButton>
      <IconButton floating label="Go to my location" onClick={goToMyLocation}>
        <LocateFixed size={20} aria-hidden />
      </IconButton>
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
