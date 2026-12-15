import { useEffect, useRef, useState } from "react";
import { reasonOf } from "../finding/feedback.js";
import type { Refused } from "./useInvestigation.js";

/**
 * How a notebook dialog saves: it stays open until the server answers,
 * closes when the save succeeds, and on a refusal keeps what was typed and
 * shows the server's reason through `refused`. While the save is out
 * `saving` is true and a second press sends nothing. The notebook's own
 * toast still says it failed, as the evidence form's does.
 *
 * Each notebook dialog is mounted only while it is open, so a dialog closed
 * while its save was out (Cancel, Escape, the backdrop) is gone when the
 * answer comes. The answer then closes nothing and sets nothing: the dialog
 * the person opened since is another one, and closing it would lose what
 * they typed there.
 */
export function useDialogSave(onClose: () => void, refused: Refused) {
  const [saving, setSaving] = useState(false);
  const out = useRef(false);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);

  async function save(send: (refused: Refused) => Promise<unknown>): Promise<void> {
    if (out.current) return;
    out.current = true;
    setSaving(true);
    let saved: unknown = null;
    try {
      saved = await send(refused);
    } catch (error) {
      // Not a refusal from the server but a fault on the way: say it, and let the button work again.
      if (mounted.current) refused(reasonOf(error));
    } finally {
      out.current = false;
    }
    if (!mounted.current) return;
    // Closing takes the dialog away, so only a failure has state to put back.
    if (saved === null) setSaving(false);
    else onClose();
  }

  return { saving, save };
}
