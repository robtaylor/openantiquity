# Decision 0055 — Deleting an account keeps what was contributed, credited to a former member

**Status:** Proposed.

**Current architecture:** [Accounts and drafts, "Deleting an account"](../accounts.md#deleting-an-account).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of contributions published under an open licence that other people's work builds on, facing a member who asks to delete their account, we chose to remove what identifies the person and keep their contributions credited to "former member", to keep the refused photos' rows so the same image stays refused, and to delete files only after the deletion commits, to honour the request without breaking the shared record, accepting that what a person contributed outlives their account.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `accounts.delete_account` removes the address, the provider identities, the sessions and unused sign-in links, the bio, settings and picture, the follows and notifications, the person's private investigations and their memberships and invitations elsewhere, and the rows of their photos, keeping a refused or hidden photo's row. A shared investigation they own passes to its longest-standing editor (`investigations.forget_account`). Findings, second looks, evidence, votes, comments, mentions, square surveys and the items they added to others' investigations stay, credited to "Former member". `delete_account` returns the storage keys of the photo files, and its caller deletes them with `media.delete_files` after the commit.

Decision 0004, point 5, kept contributions under an open licence that permits commercial reuse.

The contract's first version, on 2026-11-10 (commit `8c85b74`), said: "`DELETE /auth/me` removes the email, identities and sessions and marks the user deleted. Their contributions stay, credited to "former member", because they were published under an open licence and other people's work builds on them."

On 2026-11-11, commit `3347836` found that "Deleting an account deleted every photo row, and those rows are what refuse the same image again." It kept refused and hidden rows without their files, and deleted files only after the deletion committed, "so a failure leaves orphaned files rather than rows without one." The contract held all three reasons on line 329 at `d57a830`.

## Decision

1. Deleting an account removed what was personal: the address, the provider identities, the sessions and unused sign-in links, the bio, settings and picture, the follows and notifications, the person's private investigations and their memberships and invitations elsewhere, and the file of every photo they uploaded. A shared investigation they owned passed to an editor. The account was marked deleted.
2. Their contributions stayed, credited to "former member": findings, second looks, evidence, votes, comments, mentions, square surveys and the items they had added to investigations that stayed. So did reports they made or that were about them, and the moderation log.
3. A photo's row went with its file, except a refused or hidden photo's, whose row stayed so that the same image stayed refused to everyone. Nobody could download it.
4. Files were deleted only after the deletion committed.

## Alternatives considered

- **Every photo row deleted with the account**, as first built — changed in `3347836`, because those rows are what refuse the same image again.

The alternatives weighed for keeping the contributions themselves were not written down.

## Consequences

- A finding, and the answers and evidence that moved it up the ladder, stay as they were after any one person leaves.
- A person who deletes their account can't take their contributions with them. Their name goes, and what they wrote stays.
- A failed deletion can leave files with no row, which take space and are served to nobody.
- A refused image can't come back through a new account.

## Walk-back options

- **If a person must be able to remove what they wrote** — moderators can hide items one by one, which deletion leaves in place.

## Links

- Decision 0004 — contributions are under an open licence.
- Decision 0040 — an admin takes back an orphaned marking's shape.
