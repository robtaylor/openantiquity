import { useQueryClient } from "@tanstack/react-query";
import { Eye, EyeOff, Shield } from "lucide-react";
import { useState } from "react";
import type { Meta } from "../../api/meta.js";
import { Button } from "../../ui/Button.js";
import { toastFailure } from "../finding/feedback.js";
import { LevelChooser } from "../finding/LevelChooser.js";
import { useApplyFinding, useOptimisticFinding } from "../finding/useFinding.js";
import { findingKeys } from "../findings/keys.js";
import { type FindingDetail, isSensitivity, type Sensitivity } from "../findings/types.js";
import { setHidden, setLevel } from "./api.js";
import { HIDING } from "./HideButton.js";
import { ReasonDialog } from "./ReasonDialog.js";

const REFUSED = { allowed: false, reason: null } as const;

/**
 * The levels a moderator may move the finding to: the next one down and the
 * next one up, each as the finding's `actions` allow, in `/meta`'s order.
 */
function levelChoices(meta: Meta, finding: FindingDetail): Sensitivity[] {
  const order = meta.vocab.sensitivity_levels.map((level) => level.id);
  const at = order.indexOf(finding.sensitivity);
  const { lower_level: lower, raise_level: raise } = finding.actions;
  return [lower.allowed ? order[at - 1] : undefined, raise.allowed ? order[at + 1] : undefined].filter(isSensitivity);
}

/**
 * A moderator's controls on someone else's finding: hide it or show it
 * again, and set its level, each with a reason for the log. The finding's
 * `actions` say which: `hide` and `show`, of which one is allowed to a
 * moderator and so says whether it is hidden, and `lower_level` and
 * `raise_level`. Anyone else, a moderator on their own finding included,
 * is refused both `hide` and `show`, and gets nothing.
 */
export function FindingModeration({ meta, finding }: { meta: Meta; finding: FindingDetail }) {
  const applyFinding = useApplyFinding();
  const optimistic = useOptimisticFinding(finding.public_id);
  const client = useQueryClient();
  // A server older than `hide` and `show`, during a rolling deploy, sends neither (Decision 0033).
  // Without them nothing here can be offered for certain, so the section waits for the new server.
  const hideAction = finding.actions.hide ?? REFUSED;
  const showAction = finding.actions.show ?? REFUSED;
  // Shown at once, ahead of the finding being asked for again.
  const [shown, setShown] = useState<boolean | null>(null);
  const hidden = shown ?? showAction.allowed;
  const [dialog, setDialog] = useState<"hide" | "level" | null>(null);
  const choices = levelChoices(meta, finding);
  const [level, setChosen] = useState<Sensitivity | null>(null);
  if (!hideAction.allowed && !showAction.allowed) return null;

  async function hide(reason: string): Promise<void> {
    const next = !hidden;
    setShown(next);
    try {
      await setHidden("finding", finding.public_id, next, reason);
      await client.invalidateQueries({ queryKey: findingKeys.detail(finding.public_id) });
      setShown(null);
      for (const queryKey of [
        ["findings", "bbox"],
        ["findings", "list"],
      ])
        void client.invalidateQueries({ queryKey });
    } catch (error) {
      setShown(null);
      toastFailure(next ? "The finding couldn't be hidden." : "The finding couldn't be shown again.", error);
    }
  }

  async function changeLevel(to: Sensitivity, reason: string): Promise<void> {
    const undo = optimistic((current) => ({ ...current, sensitivity: to }));
    try {
      applyFinding(await setLevel(finding.public_id, to, reason));
    } catch (error) {
      undo();
      toastFailure("Its level couldn't be changed.", error);
    }
  }

  return (
    <section className="fc-finding__section" aria-labelledby="fc-moderation-title">
      <h3 id="fc-moderation-title">Moderation</h3>
      <p className="fc-finding__hint">
        Only moderators see this. Each change goes in the moderation log with your reason.
        {hidden ? " This finding is hidden: only its finder and moderators can find it." : ""}
      </p>
      <div className="fc-finding__tools">
        <Button
          size="sm"
          icon={hidden ? <Eye size={15} aria-hidden /> : <EyeOff size={15} aria-hidden />}
          onClick={() => setDialog("hide")}
        >
          {hidden ? "Show it again" : "Hide it"}
        </Button>
        {choices.length > 0 ? (
          <Button
            size="sm"
            icon={<Shield size={15} aria-hidden />}
            onClick={() => {
              setChosen(null);
              setDialog("level");
            }}
          >
            Change its level
          </Button>
        ) : null}
      </div>
      {dialog === "hide" ? (
        <ReasonDialog
          title={hidden ? "Show this finding again?" : "Hide this finding?"}
          confirmLabel={hidden ? "Show it again" : "Hide it"}
          danger={!hidden}
          onConfirm={(reason) => void hide(reason)}
          onClose={() => setDialog(null)}
        >
          <p>{hidden ? "Everyone who could find it before will find it again." : HIDING.finding}</p>
        </ReasonDialog>
      ) : null}
      {dialog === "level" ? (
        <ReasonDialog
          title="Change its level"
          confirmLabel="Change it"
          ready={level !== null}
          onConfirm={(reason) => {
            if (level) void changeLevel(level, reason);
          }}
          onClose={() => setDialog(null)}
        >
          <LevelChooser meta={meta} now={finding.sensitivity} choices={choices} chosen={level} onChoose={setChosen} />
        </ReasonDialog>
      ) : null}
    </section>
  );
}
