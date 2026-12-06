# Decision 0052 — An emailed link never says whether an account exists, keeps its token out of logs, and is limited in layers

**Status:** Proposed.

**Current architecture:** [Accounts and drafts, "Signing in with an emailed link"](../accounts.md#signing-in-with-an-emailed-link).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of sign-in by a link sent to any address someone types, facing strangers who could learn who has an account, read tokens from logs, or ask for links until an address's owner can't get one, we chose to send a link for any well-formed address without looking it up, to put the token in the link's fragment, and to limit links per mailbox for each caller, per mailbox for all callers and per caller, with a budget of its own for a browser that has signed in to the mailbox before, to keep the link private and its owner able to use it, accepting a set of limits that takes some explaining.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `POST /auth/email/start` in `api/auth.py` stores a SHA-256 of the token and enforces the three shared budgets and the known browser's, `email_link.rate_key` drops a `+tag`, and the interface reads the token from the fragment (`features/account/emailLink.ts`).

The emailed link was built on 2026-11-10 (commits `c92a60b` and `b2e7608`), storing only a token's hash, sending a link for any well-formed address, and carrying the token in the fragment. Its limits grew in steps:

- Hardening the same day (commit `559291d`) made "the per-address limit" ignore `+tags`.
- The security review of 2026-11-12 (commit `5617503`) made "the per-address link budget ... per caller as well".
- The fixes to that review the same day (commit `fa71fd9`) gave "a browser that signed in by link its own link budget" and counted "IPv6 callers by /48".

The contract gave the reasons, on line 311 at `d57a830`:

- "`POST /auth/email/start` stores a SHA-256 of a fresh token and emails the link for any well-formed address, without looking the address up, so the answer never says whether an account has it."
- "Three links an hour per mailbox for each caller, an IPv6 caller counted by its /48, twenty per mailbox from all callers together, counting `ann+tag@` as `ann@`, and ten per caller, so one stranger can't use up an address's budget and lock its owner out."
- "A browser that has signed in to the mailbox by link before asks from a budget of its own, ten an hour, outside the shared twenty, so strangers on many addresses can't lock it out either".
- "The token is in the link's fragment, so it stays out of server logs."

## Decision

1. A link was sent for any well-formed address without looking it up, so the answer never said whether an account had it. Only the token's SHA-256 was stored.
2. The token was in the link's fragment.
3. Links were limited to three an hour per mailbox for each caller, an IPv6 caller counted by its /48; twenty an hour per mailbox from all callers together; and ten an hour per caller. A mailbox was its address with any `+tag` removed.
4. A browser that had signed in to the mailbox by link before asked from a budget of its own, ten an hour, outside the shared twenty. It was known by a cookie holding a keyed hash of each of the last four mailboxes it had signed in to, kept a year.

## Alternatives considered

- **One budget per address for everyone**, five links an hour, beside ten an hour per caller, as first built in `b2e7608` (its contract line 232: "Five links an hour per address and ten per caller") — made per caller as well in `5617503`, because one stranger could use up an address's budget and lock its owner out.
- **A per-caller budget with no budget of the owner's own**, as built in `5617503` — given the known browser's budget in `fa71fd9`, because strangers on many addresses could still lock the owner out.
- **A per-mailbox count that tells `ann+tag@` from `ann@`**, as first built — changed in `559291d`. The reason is in `email_link.rate_key`'s docstring, which counts "the mailbox an address delivers to".

What else was weighed for the token's place in the link, and for the answer to an unknown address, wasn't written down.

## Consequences

- The answer to `start` is the same whether or not an account has the address.
- The token never reaches a server's access log, and the interface takes the fragment out of the address bar.
- A stranger can make the owner's mailbox receive links, up to the shared limit, but can't stop the owner's own browser getting one.

## Walk-back options

- **If the limits refuse real people** — the four limits are constants in `api/auth.py`.

## Links

- Decision 0053 — a link opened in another browser needs the address typed in full.
- Decision 0022 — signed-out drafts belong to the tab that made them.
