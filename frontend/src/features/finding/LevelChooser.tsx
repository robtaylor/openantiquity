import type { Meta } from "../../api/meta.js";
import { ChipGroup } from "../../ui/Chip.js";
import type { Sensitivity } from "../findings/types.js";
import { levelDownloads, levelLabel, levelNow, sensitivityLevel } from "./describe.js";

/**
 * The part every dialog that changes a finding's level shares: the level it
 * has now and who sees it, the levels it may move to, and who would see the
 * one chosen, all in `/meta`'s words.
 */
export function LevelChooser({
  meta,
  now,
  choices,
  chosen,
  onChoose,
}: {
  meta: Meta;
  now: Sensitivity;
  choices: readonly Sensitivity[];
  chosen: Sensitivity | null;
  onChoose: (level: Sensitivity) => void;
}) {
  return (
    <>
      <p>{levelNow(meta, now)}</p>
      <ChipGroup
        label="New level"
        value={chosen}
        onChange={(value) => onChoose(value as Sensitivity)}
        options={choices.map((id) => ({ id, label: levelLabel(meta, id) }))}
      />
      {chosen ? <p>{sensitivityLevel(meta, chosen)?.who_sees}</p> : null}
      {chosen && levelDownloads(meta, chosen) ? <p>{levelDownloads(meta, chosen)}</p> : null}
    </>
  );
}
