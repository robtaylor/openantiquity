# Decision 0051 — A provider sign-in keeps its flow in a signed cookie, and links accounts only by addresses it can trust

**Status:** Proposed.

**Current architecture:** [Accounts and drafts, "Signing in with a provider"](../accounts.md#signing-in-with-a-provider).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of sign-in through Google, Microsoft, Apple, OpenStreetMap and Facebook, facing a callback that could be replayed into another browser and provider addresses that not every provider vouches for, we chose to carry each flow's state in a signed cookie bound to the browser that started it, and to link a provider identity to an account by address only when the provider verified the address and it matches in nothing but ASCII case, to keep one person from being signed in to another's account, accepting that some people who could have been linked get a second account.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: the flow travels in the `openantiquity_oauth` cookie (`auth/flow.py`), Microsoft's address counts only with `xms_edov` (`auth/oauth.py`), and `auth/signin.py` compares a matched address in ASCII case alone.

Provider sign-in was built on 2026-11-10 (commit `c92a60b`): "The flow's state, nonce and PKCE verifier live in a signed, short-lived cookie bound to the starting browser", and sign-in "links by an address both sides verified". Hardening the same day (commit `559291d`) found that addresses matched through CITEXT could differ in more than ASCII case, "so U+0130 can't reach an ASCII account by link or by provider linking".

The contract gave the reasons, all on line 307 at `d57a830`:

- "A cookie rather than a server-side row binds the flow to the browser that started it, which stops a callback address being replayed into someone else's browser, and costs no write per click."
- "Only Google's and Apple's verified addresses count as verified, and Microsoft's only with the domain-owner flag (`xms_edov`), because a Microsoft directory can set any address."
- "Addresses are CITEXT, and Postgres `lower()` folds a few non-ASCII capitals to ASCII letters (`İ` to `i`), so an address the database matches counts as the same only when the two differ in nothing but ASCII case."

## Decision

1. The state, nonce and PKCE verifier of one provider sign-in travelled in an HMAC-signed, HttpOnly cookie that lasted ten minutes, scoped to that provider's callback path, and cleared by the callback. No row was written for a flow.
2. Only Google's and Apple's verified addresses counted as verified, and Microsoft's only with `xms_edov`. OpenStreetMap was asked for no address, and Facebook never said one was verified, so neither linked accounts.
3. An address went on an account only when it was verified and nobody else held it.
4. Two addresses the database matched counted as the same only when they differed in nothing but ASCII case. Otherwise a link answered `email_unavailable`, and a provider identity got an account of its own, without the address.

## Alternatives considered

- **The flow's state in a server-side row** — named and turned down in the contract's sentence: a cookie binds the flow to the browser that started it, and costs no write per click.
- **Microsoft's address taken as it comes** — never built: `xms_edov` was required from the first build (`c92a60b`). Its only source is the contract's clause on line 307, which turns it down because a Microsoft directory can set any address.
- **CITEXT's match taken as it comes**, as built in `c92a60b` — replaced in `559291d` because `lower()` folds a few non-ASCII capitals to ASCII letters.

## Consequences

- A callback address copied into another browser fails, because that browser has no flow cookie.
- A sign-in costs no database write until the callback.
- Someone who signs in with Facebook or OpenStreetMap, or with a Microsoft account whose domain owner didn't verify the address, gets an account of their own rather than joining one that holds the same address.

## Walk-back options

- **If a provider starts vouching for addresses** — add it to the providers whose verified address counts.

## Links

- Decision 0002 — accounts are required to save.
- Decision 0020 — sign-in providers' pictures are not shown.
