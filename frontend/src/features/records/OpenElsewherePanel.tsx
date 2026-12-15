import { useQuery } from "@tanstack/react-query";
import { Crosshair, ExternalLink, Globe, Unplug } from "lucide-react";
import { type ReactNode, useEffect } from "react";
import { useLocation, useNavigate, useSearchParams } from "react-router";
import { isTransient } from "../../api/client.js";
import type { LinkVerifiedTerm, Meta, Vocab } from "../../api/meta.js";
import { coordinateText } from "../../map/StatusBar.js";
import { safeHref } from "../../map/safeHref.js";
import { useMapStore } from "../../map/store.js";
import { Button } from "../../ui/Button.js";
import { EmptyState } from "../../ui/EmptyState.js";
import { Skeleton } from "../../ui/Skeleton.js";
import { useDebounced } from "../../ui/useDebounced.js";
import { useDocumentTitle } from "../placeholders.js";
import { PanelFrame } from "../shell/PanelFrame.js";
import { type ContextLink, fetchContextLinks, recordKeys } from "./api.js";
import { ELSEWHERE_PATH, elsewherePath } from "./paths.js";
import { useRecordSelection } from "./shape.js";
import "./records.css";

/** A term's place in `/meta`'s list, which is the order to show it in. One the list lacks goes last. */
function rankIn(terms: readonly { id: string }[], id: string): number {
  const index = terms.findIndex((term) => term.id === id);
  return index === -1 ? terms.length : index;
}

/** The area a viewer covers in `/meta`'s words, or the code as it is for an area it doesn't name yet. */
export function coverageLabel(vocab: Pick<Vocab, "link_coverages">, coverage: string): string {
  return vocab.link_coverages.find((term) => term.id === coverage)?.label ?? coverage;
}

/** How long the map must hold still before the links for its middle are asked for. */
const LINKS_SETTLE_MS = 500;

/** True for a link the research saw open at the right place, which needs no tag. */
function opened(link: Pick<ContextLink, "verified">): boolean {
  return link.verified === "yes";
}

/** The words for what the research found when it opened a link, or none for one `/meta` doesn't name. */
function verifiedTerm(vocab: Pick<Vocab, "link_verified">, link: Pick<ContextLink, "verified">) {
  return opened(link) ? undefined : vocab.link_verified.find((term) => term.id === link.verified);
}

/**
 * What each tag on the links means: one entry for each finding of the
 * research among them other than that the link opened, in `/meta`'s order.
 */
export function verifiedNotes(links: readonly ContextLink[], vocab: Pick<Vocab, "link_verified">): LinkVerifiedTerm[] {
  return vocab.link_verified.filter((term) => links.some((link) => !opened(link) && link.verified === term.id));
}

export interface LinkGroup {
  shows: string;
  label: string;
  /** What the viewers in the group show, in `/meta`'s words, or null for a kind it doesn't name. */
  description: string | null;
  links: ContextLink[];
}

/**
 * The links grouped by what each viewer shows, such as old maps or aerial
 * photographs, in `/meta`'s order and words, and within a group the most
 * local viewer first. A kind or an area `/meta` doesn't name yet goes last,
 * under its code. Links that aren't web addresses are dropped.
 */
export function groupLinks(
  links: readonly ContextLink[],
  vocab: Pick<Vocab, "link_shows" | "link_coverages">,
): LinkGroup[] {
  const groups = new Map<string, ContextLink[]>();
  for (const link of links) {
    if (!safeHref(link.url)) continue;
    const list = groups.get(link.shows) ?? [];
    list.push(link);
    groups.set(link.shows, list);
  }
  return [...groups.entries()]
    .sort(([a], [b]) => rankIn(vocab.link_shows, a) - rankIn(vocab.link_shows, b))
    .map(([shows, list]) => {
      const term = vocab.link_shows.find((known) => known.id === shows);
      return {
        shows,
        label: term?.label ?? shows,
        description: term?.description ?? null,
        links: [...list].sort(
          (a, b) => rankIn(vocab.link_coverages, a.coverage) - rankIn(vocab.link_coverages, b.coverage),
        ),
      };
    });
}

function readPoint(params: URLSearchParams): { lon: number; lat: number } | null {
  const lon = Number(params.get("lon"));
  const lat = Number(params.get("lat"));
  if (!params.has("lon") || !params.has("lat") || !Number.isFinite(lon) || !Number.isFinite(lat)) return null;
  if (Math.abs(lon) > 180 || Math.abs(lat) > 90) return null;
  return { lon: Number(lon.toFixed(5)), lat: Number(lat.toFixed(5)) };
}

function LinkItem({ link, vocab }: { link: ContextLink; vocab: Vocab }) {
  const href = safeHref(link.url);
  if (!href) return null;
  const tag = verifiedTerm(vocab, link);
  return (
    <li className="fc-elsewhere__link">
      <a href={href} target="_blank" rel="noopener noreferrer external">
        <ExternalLink size={16} aria-hidden />
        <span className="fc-elsewhere__name">{link.title}</span>
        <span className="fc-elsewhere__coverage">{coverageLabel(vocab, link.coverage)}</span>
        {tag ? <span className="fc-elsewhere__tag">{tag.label}</span> : null}
        <span className="fc-visually-hidden"> (opens in a new tab)</span>
      </a>
    </li>
  );
}

/**
 * `/elsewhere?lon=&lat=`: the same spot in other people's viewers, which we
 * can't show inside OpenAntiquity, each opening in a new tab. Without a spot in
 * the address it uses the middle of the map.
 */
export function OpenElsewherePanel({ meta }: { meta: Meta }) {
  const [params] = useSearchParams();
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const camera = useMapStore((state) => state.camera);
  const { vocab } = meta;
  useDocumentTitle("Open elsewhere");

  const given = readPoint(params);
  const wanted = given ?? { lon: Number(camera.lng.toFixed(5)), lat: Number(camera.lat.toFixed(5)) };
  const wantedZoom = Math.min(20, Math.max(1, Math.round(camera.zoom)));
  // The middle of the map follows a drag, so it is asked about once the map has stopped.
  const settled = useDebounced(`${wanted.lon},${wanted.lat},${wantedZoom}`, LINKS_SETTLE_MS);
  const [lon, lat, zoom] = settled.split(",").map(Number) as [number, number, number];
  const point = { lon, lat };
  const query = useQuery({
    queryKey: recordKeys.links(lon, lat, zoom),
    queryFn: ({ signal }) => fetchContextLinks(lon, lat, zoom, signal),
    staleTime: 60 * 60_000,
    retry: (failures, error) => failures < 1 && isTransient(error),
  });

  // The spot is ringed on the map while the panel is open.
  const ringed = given ? `${given.lon},${given.lat}` : null;
  useEffect(() => {
    if (ringed === null) return;
    const coordinates = ringed.split(",").map(Number) as [number, number];
    useRecordSelection.getState().setShape({
      type: "FeatureCollection",
      features: [{ type: "Feature", geometry: { type: "Point", coordinates }, properties: {} }],
    });
    return () => useRecordSelection.getState().setShape(null);
  }, [ringed]);

  const groups = query.data ? groupLinks(query.data.items, vocab) : [];
  const notes = verifiedNotes(
    groups.flatMap((group) => group.links),
    vocab,
  );
  let body: ReactNode;
  if (query.isError) {
    body = (
      <EmptyState
        tone="error"
        icon={<Unplug size={22} />}
        title="The links couldn't be loaded"
        action={
          <Button variant="primary" onClick={() => void query.refetch()}>
            Try again
          </Button>
        }
      >
        <p>{query.error.message}</p>
      </EmptyState>
    );
  } else if (!query.data) {
    body = (
      <div role="status">
        <span className="fc-visually-hidden">Loading the links</span>
        <Skeleton lines={5} />
      </div>
    );
  } else if (groups.length === 0) {
    body = (
      <EmptyState icon={<Globe size={22} />} title="No other viewers cover this spot">
        <p>Try somewhere in the UK. Most of the viewers we link to cover one nation.</p>
      </EmptyState>
    );
  } else {
    body = groups.map((group) => (
      <section key={group.shows} className="fc-elsewhere__group" aria-labelledby={`elsewhere-${group.shows}`}>
        <h3 className="fc-record__heading" id={`elsewhere-${group.shows}`}>
          {group.label}
        </h3>
        {group.description ? <p className="fc-field__hint">{group.description}</p> : null}
        <ul className="fc-elsewhere__links">
          {group.links.map((link) => (
            <LinkItem key={link.key} link={link} vocab={vocab} />
          ))}
        </ul>
      </section>
    ));
  }

  return (
    <PanelFrame panelKey={pathname || ELSEWHERE_PATH} title="Open elsewhere" subtitle="This spot in other viewers">
      <div className="fc-elsewhere">
        <div className="fc-elsewhere__where">
          <p>{given ? "The spot you chose" : "The middle of the map"}</p>
          <p className="fc-mono">{query.data?.grid_ref ?? coordinateText(point.lon, point.lat)}</p>
          {given ? (
            <Button
              size="sm"
              variant="ghost"
              icon={<Crosshair size={16} aria-hidden />}
              onClick={() => navigate(elsewherePath(camera.lng, camera.lat), { replace: true })}
            >
              Use the middle of the map instead
            </Button>
          ) : (
            <p className="fc-field__hint">Right-click the map to choose another spot.</p>
          )}
        </div>
        <p className="fc-field__hint">Each opens in a new tab, on the publisher's own site.</p>
        {body}
        {notes.length > 0 ? (
          <ul className="fc-elsewhere__notes" aria-label="What the tags mean">
            {notes.map((note) => (
              <li key={note.id}>
                <span className="fc-elsewhere__tag">{note.label}</span> {note.description}
              </li>
            ))}
          </ul>
        ) : null}
      </div>
    </PanelFrame>
  );
}
