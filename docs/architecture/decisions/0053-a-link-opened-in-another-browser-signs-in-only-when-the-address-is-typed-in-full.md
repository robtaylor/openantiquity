# Decision 0053 — A link opened in another browser signs in only when the address is typed in full

**Status:** Proposed.

**Current architecture:** [Accounts and drafts, "Following a link"](../accounts.md#following-a-link).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of an emailed sign-in link that can be forwarded, facing someone who asks for a link to their own address and sends it to a victim, whose browser would then be signed in to the sender's account, we chose to sign in at once only in the browser that asked for the link and elsewhere to ask for the address typed in full, never filled in, to stop login cross-site request forgery, accepting one more step for a person who opens their own link on another device.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `POST /auth/email/verify` signs in at once only when the `openantiquity_email_link` cookie comes back, and otherwise answers `confirmation_required` and wants the typed address, refusing another with `email_mismatch` (`auth/email_link.py`).

Hardening on 2026-11-10 (commit `559291d`) bound a link to the browser that asked for it by a cookie. Elsewhere, verify answered `confirmation_required` "with the masked address and spends nothing until posted with confirm (login CSRF)".

The security review of 2026-11-12 found that this wasn't enough. Its backend fix (commit `5617503`) made a link opened in another browser need the address typed, `email_mismatch` otherwise, and its interface fix (commit `a32624a`) had the link's page ask the person to type the address and show no mask. The contract gave the reason (line 311 at `d57a830`): "A masked address alone can't stop someone sending their own link to a victim and signing the victim in to the sender's account, because anyone can choose an address that masks the same as the victim's. The victim types their own, which isn't the sender's. The link page must ask for the address and never fill it in."

Decision 0022 had already kept a browser from taking over signed-out drafts after a sign-in by a link it didn't ask for. This record covers the sign-in itself.

## Decision

1. A link signed in at once only in the browser that asked for it, known by a cookie whose value's hash was stored on the link.
2. In any other browser, verify spent nothing and answered `confirmation_required`. It signed in only when posted again with the address the person typed, which had to be the one the link was sent to.
3. The link's page asked for the address and never filled it in.

## Alternatives considered

- **A confirmation that shows the masked address**, as built in `559291d` — replaced in `5617503` and `a32624a`, because anyone can choose an address that masks the same as the victim's.

## Consequences

- A victim sent someone else's link types their own address, which isn't the sender's, and isn't signed in.
- Someone who asks for a link on a laptop and opens it on a phone types their address once more.
- The answer says whether this browser asked for the link, and the interface saves no signed-out drafts without asking when it didn't.

## Walk-back options

- **If people find the typed address a burden** — it is needed only when the link is opened in another browser. Shortening that case would bring the forgery back.

## Links

- Decision 0052 — the emailed link's limits and the token in the fragment.
- Decision 0022 — signed-out drafts belong to the tab that made them.
- Decision 0024 — drafts taken over at sign-in wait to be sent.
