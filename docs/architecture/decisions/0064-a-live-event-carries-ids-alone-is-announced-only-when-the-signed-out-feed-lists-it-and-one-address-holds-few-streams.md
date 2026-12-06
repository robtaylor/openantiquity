# Decision 0064 — A live event carries ids alone, is announced only when the signed-out feed lists it, and one address holds few streams

**Status:** Proposed.

**Current architecture:** [Activity, notifications and live events, "The live stream"](../activity.md#the-live-stream).

<!--
Status words and their meaning: see README.md § Status legend.

This record is immutable once accepted. Only the Status line and the
Current architecture link change. When the code moves, edit the area doc.
When the decision changes, write a new record and archive this one:
  uv run docs/scripts/doctool.py archive docs/architecture/decisions/NNNN-<name>.md

Write the body in past tense, as the state at decision time. While this is
Proposed, open the Context with one line on what the code does today.
-->

**TL;DR.** In the context of one server-sent event stream that every open page listens to, signed out included, facing events about findings some readers see only as a square and a process with a fixed number of streams, we chose to send each client ids alone and have it refetch through the API, to announce only events a signed-out visitor's feed lists and skip any the hub can't check, and to cap the streams one address may hold at 8, never more than a quarter of the process's, to keep the stream from leaking what the API guards and from being taken by a few addresses, accepting a refetch for every event a page cares about.

## Context

This record was drafted on 2026-12-05 from the build contract, after the choice was built. The code does what it describes: `services/events.py` sends `{id, kind, finding, investigation, actor}`, checks each event against `feed.public_event` in a worker thread and skips one it can't check, and `FIELDCLUB_EVENTS_MAX_PER_ADDRESS` is 8 by default and refused above a quarter of `FIELDCLUB_EVENTS_MAX_STREAMS`.

Decision 0001, point 4, made the stream the one `async` endpoint and said only that it existed.

The stream was built on 2026-11-10 (commit `3718ede`): "The hub announces only events the public feed lists, checked once per event in a worker thread. Clients get ids and a kind and refetch through the API." Streams were "capped per address and per process", with 4 an address by default. The same day, commit `8e4b2fd` made "an event the hub can't check" skipped, and raised the cap per address from 4 to 50, "because a browser refused with 429 never retries and many people share one address." The security review of 2026-11-12 (commit `5617503`) set it to 8, with "One address may hold at most a quarter of a process's event streams."

The contract gave the reasons, on line 460 at `d57a830`: "The square never leaves the server: a client receives `{id, kind, finding, investigation, actor}` and refetches through the API", "An event the hub can't check is skipped, never announced unchecked", and "One address may hold `FIELDCLUB_EVENTS_MAX_PER_ADDRESS` streams, 8 unless set and never more than a quarter of `FIELDCLUB_EVENTS_MAX_STREAMS`, so a few addresses can't take a process's every stream". Line 580 added, for the interface: "An event is a hint, never data to show".

## Decision

1. A client received the activity's id, its kind, and the public ids of the finding, investigation and actor. No position and nothing about an answer. It refetched what it showed through the API.
2. The hub announced only events a signed-out visitor's feed listed, checked once per event. An event it couldn't check was skipped, never announced unchecked.
3. The interface treated an event as a hint and never showed its contents.
4. One address could hold 8 streams unless set, and never more than a quarter of the process's limit.

## Alternatives considered

- **A cap of 4 streams an address**, as first built in `3718ede` — raised to 50 in `8e4b2fd`, because a browser refused with 429 never retries and many people share one address.
- **A cap of 50 streams an address**, as set in `8e4b2fd` — lowered to 8, and to a quarter of the process's streams at most, in `5617503`, so that a few addresses can't take every stream.

The alternatives weighed against sending ids alone, and against announcing only what the signed-out feed lists, were not written down.

## Consequences

- The stream says no more than the signed-out feed, whoever listens. Everything else comes through routes that apply each viewer's rules.
- Each event that touches what a page shows costs that page a request.
- An event the hub can't check is lost, and pages catch up at their next refetch.
- The interface reopens a stream refused with 429 after a delay, or polls, since a browser won't retry it.

## Walk-back options

- **If refetching costs too much** — send more in an event only for what is the same for every reader.

## Links

- Decision 0001 — the stream is the one `async` endpoint.
- Decision 0005 — sensitive findings are generalised by viewer.
- Decision 0008 — a second look's events have no actor.
