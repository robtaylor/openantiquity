# Decision 0048 — The service binds 0.0.0.0, so only requests through Fly's proxy reach it

**Status:** Proposed.

**Current architecture:** [The API, "The caller's address"](../api.md#the-callers-address).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of a service on Fly that takes the caller's address from the `Fly-Client-IP` header and believes it from any sender, facing Fly's private network, which reaches a machine without passing the proxy that sets the header, we chose to bind the service to `0.0.0.0` and treat the bind address as a security control, to keep every request on the path where the header can't be forged, accepting that the guard is a setting in the image, held by a test rather than by the code that reads the header.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `infra/Dockerfile` sets `FIELDCLUB_HOST=0.0.0.0`, and with `FIELDCLUB_CLIENT_IP_HEADER` set the address is read from that header alone.

Rate limits, bans and the hashed address kept with a session use the caller's address. Decision 0018, point 5, took it from `Fly-Client-IP`, after a public echo test on 2026-11-11 showed that Fly's proxy set the header to the visitor's address and overwrote a forged one.

The service believed the header from any sender. Fly's private network is IPv6 and reaches a machine without passing the proxy. The review of the move to Fly on 2026-11-12 wrote the reason into the contract (commit `a2e14a9`; line 248 at `d57a830`): "The header is believed from any sender, so it is safe only because every request comes through the proxy: the service binds `0.0.0.0`, and Fly's private network, which is IPv6 and bypasses the proxy, reaches only a service bound to the machine's private address. Binding `::` or `fly-local-6pn` would let another machine in the organisation choose its own address."

## Decision

1. The service bound `0.0.0.0`, set as `FIELDCLUB_HOST` in the image.
2. The bind address counted as a security control. It was not to be changed to `::`, `fly-local-6pn` or any address on the private network while the header was believed from any sender.

## Alternatives considered

- **Binding `::` or `fly-local-6pn`** — rejected, as the contract's sentence says, because a machine elsewhere in the organisation could then reach the service directly and send any `Fly-Client-IP` it liked.

## Consequences

- Only Fly's proxy reaches the service, so the header holds the address the proxy saw.
- Other apps in the organisation can't reach the web app over the private network.
- The guard is a setting in the image. `tests/infra/test_fly_config.py` fails if the image stops binding `0.0.0.0` or `fly.toml` sets another address, but the code that reads the header doesn't check where a request came from.

## Walk-back options

- **If something on the private network must reach the web app** — have the app believe the header only from the proxy's addresses first, then change the bind address.

## Links

- Decision 0018 — hosting on Fly, and the address taken from `Fly-Client-IP`.
- [`spikes/hosting-on-fly-io.md`](spikes/hosting-on-fly-io.md) — the echo test.
