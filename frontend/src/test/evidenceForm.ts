import { screen, waitFor, within } from "@testing-library/react";
import type { UserEvent } from "@testing-library/user-event";
import { expect } from "vitest";

/**
 * Presses `button`, which opens an evidence form on a finding's page, and
 * returns the form called `name` once its heading has focus. The page gives
 * the heading focus a frame after the form opens (`useReveal` in
 * `FindingPanel.tsx`). jsdom's frames come from a timer whose phase an
 * earlier frame set, so a test that types at once can have its keys sent to
 * the heading on one machine and to the field on another. Wait for this
 * before typing in the form.
 */
export async function openEvidenceForm(user: UserEvent, button: HTMLElement, name: string) {
  await user.click(button);
  await waitFor(() => expect(screen.getByRole("heading", { name })).toHaveFocus());
  return within(screen.getByRole("form", { name }));
}
