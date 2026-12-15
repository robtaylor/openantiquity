import { Crosshair, Link2, MountainSnow, Spline, Trash2, Undo2, Unplug } from "lucide-react";
import { type ReactNode, useEffect, useMemo, useRef } from "react";
import { useNavigate } from "react-router";
import { ApiError } from "../../../api/client.js";
import { isSupplyNotSetUp } from "../../../map/patientTiles.js";
import { heightText } from "../../../map/StatusBar.js";
import { useMapStore, useViewAreaStore } from "../../../map/store.js";
import { uncoveredBounds, useMapCover } from "../../../map/visibleArea.js";
import { Button } from "../../../ui/Button.js";
import { copyWithToast } from "../../../ui/clipboard.js";
import { EmptyState } from "../../../ui/EmptyState.js";
import { Skeleton } from "../../../ui/Skeleton.js";
import { AddToInvestigation } from "../../investigations/AddToInvestigation.js";
import { useDocumentTitle } from "../../placeholders.js";
import { PanelFrame } from "../../shell/PanelFrame.js";
import { type ProfileOut, profileItem, profileRefusal } from "./api.js";
import { distanceText, framingFor, lineLengthM, PROFILE_PATH, profilePath } from "./line.js";
import { ProfileChart } from "./ProfileChart.js";
import { useProfileCross, useProfileHover } from "./store.js";
import { useProfileLimits, useProfileLine, useProfileQuery } from "./useProfile.js";
import "./profile.css";
import { appViewport } from "../../../ui/viewport.js";

/** How long until a put-off profile is asked for again, in words. */
function waitText(ms: number): string {
  const seconds = Math.max(1, Math.ceil(ms / 1000));
  return seconds === 1 ? "a second" : `${seconds} seconds`;
}

function resolutionText(metres: number): string {
  return metres <= 1 ? "every metre" : `every ${Number(metres.toFixed(1))} m`;
}

function Facts({ profile }: { profile: ProfileOut }) {
  const heights = profile.samples.flatMap((sample) => (sample.elevation === null ? [] : [sample.elevation]));
  const lowest = heights.length > 0 ? Math.min(...heights) : null;
  const highest = heights.length > 0 ? Math.max(...heights) : null;
  const gaps = heights.length < profile.samples.length;
  return (
    <>
      <dl className="fc-profile__facts">
        <div>
          <dt>Length</dt>
          <dd className="fc-mono">{distanceText(profile.length_m)}</dd>
        </div>
        <div>
          <dt>Heights read</dt>
          <dd className="fc-mono">{resolutionText(profile.resolution_m)}</dd>
        </div>
        <div>
          <dt>Lowest</dt>
          <dd className="fc-mono">{heightText(lowest)}</dd>
        </div>
        <div>
          <dt>Highest</dt>
          <dd className="fc-mono">{heightText(highest)}</dd>
        </div>
        {lowest !== null && highest !== null ? (
          <div>
            <dt>Difference</dt>
            <dd className="fc-mono">{heightText(highest - lowest)}</dd>
          </div>
        ) : null}
      </dl>
      <p className="fc-field__hint">
        Heights are metres above sea level, read from the 1 m LIDAR where the line is short enough.
        {profile.resolution_m > 1
          ? " This line is long, so they come from a coarser grid; draw a shorter one for detail."
          : ""}
        {gaps ? " Gaps in the line are places with no height data." : ""}
      </p>
    </>
  );
}

/**
 * The height profile: draw a line on the map, see the shape of the ground
 * along it. The line lives in the address, so a profile can be shared.
 */
export function ProfilePanel() {
  useDocumentTitle("Height profile");
  const navigate = useNavigate();
  const { points } = useProfileLine();
  const limits = useProfileLimits();
  const maxPoints = limits?.max_points ?? null;
  const maxSamples = limits?.max_samples ?? null;
  const profile = useProfileQuery(points);
  const hover = useProfileHover((state) => state.hover);
  const setHover = useProfileHover((state) => state.setHover);
  const locateCross = useProfileCross((state) => state.locate);
  const length = useMemo(() => lineLengthM(points), [points]);

  // A profile opened from a link may be somewhere else, or under the panel.
  // The map goes to it, once, so drawing more of it later doesn't move the
  // map under the pointer. It waits for the map to say what it shows, so a
  // link that also carries the view keeps it when the whole line is in sight.
  const framed = useRef(false);
  const viewBounds = useViewAreaStore((state) => state.bounds);
  useEffect(() => {
    if (framed.current || points.length === 0 || viewBounds === null) return;
    framed.current = true;
    const size = appViewport();
    const { cover } = useMapCover.getState();
    const [west, south, east, north] = uncoveredBounds(viewBounds, size, cover);
    if (points.every(([lng, lat]) => lng >= west && lng <= east && lat >= south && lat <= north)) return;
    const framing = framingFor(points, size.width, size.height, cover);
    if (framing) useMapStore.getState().requestCamera(framing);
  }, [points, viewBounds]);

  const setPoints = (next: typeof points): void => {
    setHover(null);
    navigate(profilePath(next), { replace: true });
  };

  let body: ReactNode;
  if (points.length < 2) {
    body = (
      <EmptyState
        icon={<Spline size={22} />}
        title={points.length === 0 ? "Draw a line on the map" : "Add one more point"}
      >
        {points.length === 0 ? (
          <>
            <p>
              A height profile is a slice through the ground along a line. Draw one across a bank or ditch to see its
              shape.
            </p>
            <p>
              Click or tap the map where the line starts, then again for each bend. Or move the map until the cross is
              on the spot and press "Add a point at the cross".
            </p>
          </>
        ) : (
          <p>Click or tap where the line goes next. Two points are enough.</p>
        )}
      </EmptyState>
    );
  } else if (profile.isError) {
    const { error } = profile;
    const refused = error instanceof ApiError && error.status === 400;
    const putOff = profileRefusal(error)?.words;
    // The server's words for a visitor come before its message, which is for a developer.
    const note = error instanceof ApiError ? error.note : null;
    // Another try won't find a supply that isn't set up, so none is offered, as on the map.
    const noSupply = error instanceof ApiError && isSupplyNotSetUp(error.code);
    body = (
      <EmptyState
        tone="error"
        icon={<Unplug size={22} />}
        title={refused ? "That line can't be profiled" : "The heights couldn't be loaded"}
        action={
          refused || noSupply ? undefined : (
            <Button variant="primary" onClick={() => void profile.refetch()}>
              Try again
            </Button>
          )
        }
      >
        <p>{putOff ? `${putOff} Try again in a moment.` : (note ?? error.message)}</p>
      </EmptyState>
    );
  } else if (!profile.data) {
    // Put off once, the profile waits the time the server named before it is asked for again.
    const putOff = profile.failureCount > 0 ? profileRefusal(profile.failureReason) : null;
    body = (
      <div role="status" className="fc-profile__loading">
        {putOff?.wait != null ? (
          <p className="fc-field__hint">
            {`${putOff.words === null ? "" : `${putOff.words} `}Asking again in ${waitText(putOff.wait)}.`}
          </p>
        ) : (
          <span className="fc-visually-hidden">Reading the heights along the line</span>
        )}
        <Skeleton height={180} />
      </div>
    );
  } else if (profile.data.samples.every((sample) => sample.elevation === null)) {
    body = (
      <EmptyState icon={<MountainSnow size={22} />} title="There's no height data along this line">
        <p>
          The one-metre LIDAR doesn't reach anywhere along it. Draw the line somewhere else, or turn on "Where there's
          one-metre LIDAR" in the layer panel to see where it does.
        </p>
      </EmptyState>
    );
  } else {
    body = (
      <>
        <ProfileChart samples={profile.data.samples} hover={hover} onHover={setHover} />
        <p className="fc-field__hint">
          Move along the chart, or along the line on the map, to read the height at each point. With the keyboard, focus
          the chart and use the arrow keys.
        </p>
        <Facts profile={profile.data} />
      </>
    );
  }

  return (
    <PanelFrame
      panelKey={PROFILE_PATH}
      title="Height profile"
      subtitle={
        points.length >= 2
          ? `${distanceText(profile.data?.length_m ?? length)}, ${points.length} points`
          : "Draw a line on the map"
      }
    >
      <div className="fc-profile">
        <div className="fc-profile__tools">
          <Button
            size="sm"
            icon={<Crosshair size={16} aria-hidden />}
            disabled={(maxPoints !== null && points.length >= maxPoints) || locateCross === null}
            onClick={() => {
              const point = locateCross?.();
              if (point) setPoints([...points, point]);
            }}
          >
            Add a point at the cross
          </Button>
          <Button
            size="sm"
            variant="ghost"
            icon={<Undo2 size={16} aria-hidden />}
            disabled={points.length === 0}
            onClick={() => setPoints(points.slice(0, -1))}
          >
            Remove the last point
          </Button>
          <Button
            size="sm"
            variant="ghost"
            icon={<Trash2 size={16} aria-hidden />}
            disabled={points.length === 0}
            onClick={() => setPoints([])}
          >
            Start again
          </Button>
        </div>
        {maxPoints !== null && points.length >= maxPoints ? (
          <p className="fc-field__hint" role="status">
            This line has the most points it can take, {maxPoints}. Remove the last point to move its end.
          </p>
        ) : null}
        {body}
        {profile.data ? (
          <div className="fc-profile__tools">
            <Button
              size="sm"
              variant="ghost"
              icon={<Link2 size={16} aria-hidden />}
              onClick={() => void copyWithToast(window.location.href, "Link to this profile copied")}
            >
              Copy a link to this profile
            </Button>
            <AddToInvestigation item={() => profileItem(points, maxSamples)} what="This height profile" />
          </div>
        ) : null}
      </div>
    </PanelFrame>
  );
}
