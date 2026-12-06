import { ArrowRight, BadgeCheck, ExternalLink, Footprints, Plus, TrendingDown, TrendingUp } from "lucide-react";
import { type ReactNode, useState } from "react";
import type { Meta } from "../../../api/meta.js";
import { safeHref } from "../../../map/attribution.js";
import { Button } from "../../../ui/Button.js";
import { TierBadge } from "../../../ui/TierBadge.js";
import {
  formatDate,
  labelOf,
  lowerFirst,
  needsVerifying,
  outcomeWords,
  stanceWords,
  type ViewerPosition,
} from "../describe.js";
import { KindChooser, useOpener } from "../evidence/KindChooser.js";
import { useSignedInFirst } from "../feedback.js";
import { ShapeChangeEntry } from "../shapeChanges.js";
import type { Evidence, FindingDetail } from "../types.js";
import {
  causeWords,
  entryDay,
  followUpKinds,
  type LadderStep,
  ladderSteps,
  placeSteps,
  timelineEntries,
} from "./followUps.js";
import "./timeline.css";

/** What a follow-up found, in a few words: its outcome, whether a record is verified, or its stance. */
function foundWords(meta: Meta, item: Evidence): string {
  if (item.outcome) return outcomeWords(meta, item.outcome);
  if (needsVerifying(meta, item.kind)) {
    return item.verified_by ? `Verified by ${item.verified_by.display_name}` : "Not verified yet";
  }
  return stanceWords(meta, item.stance);
}

const STEP_ICONS = { up: TrendingUp, down: TrendingDown, to: ArrowRight } as const;

/** "It moved the finding up to", or on a step of its own "It moved up to", and the tier's badge. */
function Moved({ meta, step, onEntry }: { meta: Meta; step: LadderStep; onEntry: boolean }) {
  const Icon = STEP_ICONS[step.direction];
  const words = {
    up: onEntry ? "It moved the finding up to" : "It moved up to",
    down: onEntry ? "It took the finding back to" : "It went back to",
    to: onEntry ? "It moved the finding to" : "It moved to",
  }[step.direction];
  return (
    <p className={`fc-timeline__moved fc-timeline__moved--${step.direction}`}>
      <Icon size={15} aria-hidden />
      {words}
      <TierBadge size="sm" tier={{ id: step.to, label: labelOf(meta.vocab.tiers, step.to) }} />
    </p>
  );
}

/**
 * A step that isn't put on an entry: one a second look, a vote or a change
 * to the finding caused, or one whose item is desk evidence, or is hidden or
 * gone. Desk evidence still on the page is named. Any other step says why it
 * happened in `/meta`'s words, when the server says.
 */
function StepEntry({ meta, step, item }: { meta: Meta; step: LadderStep; item: Evidence | undefined }) {
  const why = item ? null : causeWords(meta, step);
  return (
    <li className="fc-timeline__entry">
      <span className="fc-timeline__dot fc-timeline__dot--step" aria-hidden="true" />
      <p className="fc-timeline__when">
        <time dateTime={step.at}>{formatDate(step.at)}</time>
      </p>
      <Moved meta={meta} step={step} onEntry={false} />
      {item ? (
        <p className="fc-timeline__who">
          This followed the {lowerFirst(labelOf(meta.vocab.evidence_kinds, item.kind))} added under Evidence.
        </p>
      ) : null}
      {why ? <p className="fc-timeline__who">{why}</p> : null}
    </li>
  );
}

function Entry({ meta, item, steps }: { meta: Meta; item: Evidence; steps: readonly LadderStep[] }) {
  const kind = labelOf(meta.vocab.evidence_kinds, item.kind);
  const named = item.title ?? item.reference;
  const verified = needsVerifying(meta, item.kind) && item.verified_by !== null;
  const link = safeHref(item.url);
  const day = formatDate(item.occurred_on ?? item.created_at);
  return (
    <li className="fc-timeline__entry">
      <span className="fc-timeline__dot" aria-hidden="true" />
      <p className="fc-timeline__when">
        {item.occurred_on ? (
          <time dateTime={item.occurred_on}>{formatDate(item.occurred_on)}</time>
        ) : (
          <>
            Added <time dateTime={item.created_at}>{formatDate(item.created_at)}</time>
          </>
        )}
      </p>
      <p className="fc-timeline__what">
        <strong>{kind}</strong>
        {named ? <span className="fc-timeline__named">{named}</span> : null}
      </p>
      <p className="fc-timeline__who">
        {item.organisation ? `By ${item.organisation}, logged by ` : "Logged by "}
        {item.contributor.display_name}
      </p>
      <p className={`fc-timeline__found fc-stance fc-stance--${item.stance}`}>
        {verified ? <BadgeCheck size={13} aria-hidden /> : null}
        {foundWords(meta, item)}
      </p>
      {item.note ? <p className="fc-timeline__note">{item.note}</p> : null}
      {link ? (
        <a className="fc-evidence__link" href={link} target="_blank" rel="noreferrer noopener">
          <ExternalLink size={14} aria-hidden />
          Open the link
          {/* Each entry's link is told apart in a list of links. */}
          <span className="fc-visually-hidden">
            {" "}
            for {kind}, {day} (opens in a new tab)
          </span>
        </a>
      ) : null}
      {item.redacted ? (
        <p className="fc-finding__hint">Its link and references are hidden, because you can't see the exact place.</p>
      ) : null}
      {steps.map((step) => (
        <Moved key={step.id} meta={meta} step={step} onEntry />
      ))}
    </li>
  );
}

export interface FollowUpTimelineProps {
  meta: Meta;
  finding: FindingDetail;
  position: ViewerPosition;
  /** Open the evidence form for this kind, which is how an entry is added. */
  onAdd: (kindId: string) => void;
}

/**
 * What happened on the ground and on record, in date order: site visits,
 * surveys, digs, a new Historic Environment Record entry or a scheduling,
 * each with its date, who did it, what it found and a link, and the step it
 * moved the finding to when it did. Every other step on the ladder is listed
 * by its date, with no item. The entries are the finding's own
 * evidence, so adding one opens that kind's evidence form, which reminds the
 * person of the rules before a visit is logged. Changes to the finding's
 * shape are listed among them by their day, after a follow-up of the same day.
 */
export function FollowUpTimeline({ meta, finding, position, onAdd }: FollowUpTimelineProps) {
  const signedInFirst = useSignedInFirst();
  const [choosing, setChoosing] = useState(false);
  const opener = useOpener("fc-timeline-add");
  const entries = timelineEntries(meta, finding.evidence);
  // A server older than `steps`, during a rolling deploy, sends none (Decision 0033).
  const steps = ladderSteps(meta, finding.steps ?? []);
  const { onEntries, alone } = placeSteps(steps, new Set(entries.map((item) => item.id)));
  const kinds = followUpKinds(meta);
  const changes = finding.location.shape.changes.map((change, index) => ({ change, index }));
  // Each list is oldest first. Merged by day, a follow-up goes before a change of the same day, and both before a step.
  const items: Array<{ key: string; day: string; node: ReactNode }> = [
    ...entries.map((item) => ({
      key: `evidence-${item.id}`,
      day: entryDay(item),
      node: <Entry key={`evidence-${item.id}`} meta={meta} item={item} steps={onEntries.get(item.id) ?? []} />,
    })),
    ...changes.map(({ change, index }) => ({
      key: `shape-${index}`,
      day: change.on,
      node: <ShapeChangeEntry key={`shape-${index}`} change={change} />,
    })),
    ...alone.map((step) => ({
      key: `step-${step.id}`,
      day: step.at.slice(0, 10),
      node: (
        <StepEntry
          key={`step-${step.id}`}
          meta={meta}
          step={step}
          item={finding.evidence.find((item) => item.id === step.evidenceId)}
        />
      ),
    })),
  ];
  const ordered = items
    .map((item, order) => ({ ...item, order }))
    .sort((a, b) => a.day.localeCompare(b.day) || a.order - b.order);

  return (
    <section className="fc-finding__section" aria-labelledby="fc-timeline-title" id="fc-timeline">
      <h3 id="fc-timeline-title">Timeline</h3>
      <p className="fc-finding__hint">
        What has happened at the site and on record since it was spotted, and each step it took on the ladder, in date
        order. A visit, a survey or a record here is also evidence.
      </p>
      {ordered.length === 0 ? (
        <p className="fc-muted fc-timeline__empty">
          <Footprints size={15} aria-hidden /> Nothing yet. A site visit, a survey, a dig or a new heritage record goes
          here, with its date.
        </p>
      ) : (
        <ol className="fc-timeline" aria-label="What happened, oldest first">
          {ordered.map((item) => item.node)}
        </ol>
      )}
      {position.mayAddEvidence ? (
        choosing ? (
          <KindChooser
            heading="What happened?"
            kinds={kinds}
            idPrefix="fc-timeline-kind"
            onChoose={(kindId) => {
              setChoosing(false);
              void signedInFirst().then((ready) => {
                if (ready) onAdd(kindId);
              });
            }}
            onCancel={() => {
              setChoosing(false);
              opener.giveBack();
            }}
          />
        ) : (
          <Button id={opener.id} icon={<Plus size={16} aria-hidden />} onClick={() => setChoosing(true)}>
            Add to the timeline
          </Button>
        )
      ) : null}
    </section>
  );
}
