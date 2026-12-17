# Activity, notifications and live events

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

An event is a row in `activity` that says something happened to a finding or an investigation. Recording one also writes a notification for each of the finding's followers and announces the event on a PostgreSQL channel, which the live stream fans out to browsers. The backend's code is `services/activity.py` (recording), `services/feed.py` (what the feed and notifications may list), `services/events.py` (the live stream's hub), `api/activity.py`, `api/notifications.py`, `api/events.py` and `schemas/activity.py`. The interface's is `src/features/activity/` and `src/features/notifications/`. The tables are in [Data model](data-model.md), the route rules every list follows in [API](api.md), the follow button and the finding's timeline in [Evidence and discussion](evidence-and-discussion.md), and second looks in [Confidence](confidence.md).

## Recording an event

`activity.record(db, kind, actor, finding=None, investigation=None, data=None, *, quiet_for=None)` does three things in the caller's transaction, and the caller commits:

1. It inserts an `activity` row with the kind, the actor, the finding or investigation, `data` and `location`.
2. When there is a finding, it inserts a `notifications` row for every user in `follows` for that finding, copying the kind, actor, finding and `data`. The actor is left out, and so is `quiet_for`.
3. It runs `pg_notify('fieldclub_events', payload)`. PostgreSQL holds the notification until the transaction commits and drops it on a rollback, so a listener hears of an event only once it is true.

The payload is `{id, kind, finding, investigation, actor}`: the activity id, the kind, the finding's and investigation's public ids and the actor's handle, each null when absent (`activity.event_payload`). An assertion holds it to at most `MAX_PAYLOAD_BYTES = 7900`, below PostgreSQL's 8,000-byte limit on a `NOTIFY` payload. It carries no position and no text.

Nobody is notified of their own action. A second look's events have no actor, so the person who answered can't be left out as the actor, and `review.py` passes them as `quiet_for` instead ([Decision 0008](decisions/0008-second-looks-are-blind.md)). `record` asserts that `quiet_for` is given only when `actor` is None.

`activity.location` is the centre of the finding's 1 km grid square (`sensitivity.square_centre`), whatever the finding's level, and null for an event with no finding or a finding off both grids. It is never the exact position, because a finding open today may be protected tomorrow and the row wouldn't follow ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)). `activity.relocate(db, finding)` moves every row of the finding to its current square. `findings.update_finding` calls it when an edit moves the anchor, and `findings.apply_shape_change` when a change of shape does.

Three helpers write or clear notifications that don't come from an event:

- `notify_invitation(db, invited, owner, investigation)` writes one `investigation_invitation` notification to the invited person, naming the owner as actor and the investigation by id. It writes no `activity` row and sends nothing on the bus.
- `has_unread(db, to, kind, finding, actor=None)` says whether `to` already has an unread notification of that kind about that finding, so an offer or a replaced suggestion isn't sent twice while the first waits.
- `mark_read_about(db, to, kind, finding, actor=None)` marks those notifications read once the person has acted on them.

## Who follows a finding

Notifications go to the rows of `follows` for the finding. `findings.follow` inserts one and ignores a duplicate. A member follows a finding when they:

| Action | Where |
|---|---|
| Mark it | `findings.create_finding` |
| Add evidence or log a follow-up | `findings.add_evidence` |
| Vote on evidence, but not when taking a vote back | `findings.vote` |
| Verify an item | `findings.verify` |
| Comment | `findings.add_comment` |
| Add a mention by hand | `mentions._insert` |
| Answer a second look | `review._reassessed` |
| Take on the keeping of a marking | `keeping.take` |
| Suggest a change to its shape | `suggestions.suggest` |

`PUT /findings/{id}/follow` and `DELETE /findings/{id}/follow` follow and unfollow by hand. Both need a contributor and are limited to 300 an hour (`api/comments.py`). Following is the only thing that decides who hears of a finding's events: a follower is notified whatever their role, and the listing rules below decide what they may read.

## Activity kinds

`vocab.ActivityKind` has sixteen kinds. Eleven are events, written by `activity.record` as an `activity` row, with notifications to the finding's followers when there is a finding. Five are notifications to one person only, written straight to `notifications`, never to `activity` and never on the bus.

`data` is stored as written. A client sees it only through `ActivityDetails.from_data` (`schemas/activity.py`), which copies named keys by kind, so a key reaches a client only once that model names it.

### Events

| Kind | Recorded by | Actor | Notified | `details` sent |
|---|---|---|---|---|
| `finding_created` | `findings.create_finding` | The finder | Followers but the finder, so nobody at creation | None |
| `tier_changed` | `findings.reassess`, when the tier moves | Whoever's action moved it, or none (below) | Followers but the actor or `quiet_for` | `tier_from`, `tier_to`, and `evidence_id` when an item's adding, removal or verification caused it |
| `state_changed` | `findings.reassess`, when the state moves | As for `tier_changed` | As for `tier_changed` | `state_from`, `state_to`, `state_reason` |
| `observation_added` | `review.py`, when a second look is answered | None | Followers but the answerer (`quiet_for`) | None. `from_data` asserts the row has no data |
| `evidence_added` | `findings.add_evidence`, for a desk kind | The contributor | Followers but the contributor | `evidence_id`, `evidence_kind` |
| `followup_logged` | `findings.add_evidence`, for a field or official kind | The contributor | Followers but the contributor | `evidence_id`, `evidence_kind` |
| `comment_added` | `findings.add_comment` | The commenter | Followers but the commenter | `comment_id` |
| `mention_added` | `mentions._insert` | The member who added it, or none for one the channel scan found | Followers but the actor | `mention_id`. The row also stores the mention's `kind`, which isn't sent |
| `investigation_published` | `investigations._record_published`, when an investigation is made public or turned public | The owner or whoever changed it | Nobody: it has no finding | None |
| `shape_extended` | `findings.apply_shape_change`, for an extension or a reshape that leaves an open line at least `NEW_PART_LOOK_M` (200 m) longer | Whoever the change is credited to, which for an accepted suggestion is the suggester | Followers but the actor | None |
| `keeper_changed` | `keeping.take` | The new keeper | Followers but the new keeper | None |

When an investigation stops being public, `investigations._forget_published` deletes its `investigation_published` row.

An admin's removal of an orphaned marking passes `unannounced`, so it records no `shape_extended` and reassesses with no actor ([Findings](findings.md#removing-an-orphaned-marking)).

### Who a step or a change of state names

`findings.reassess(db, finding, actor, *, cause, state=None, quiet_for=None, evidence_id=None)` records `tier_changed` and `state_changed` with the actor and `evidence_id` its caller passes. A `tier_changed` row also keeps `cause`, a `vocab.StepCause`, in `data`. The feed and notifications don't serve it. A finding's page serves it as a `vocab.ShownStepCause`, through `vocab.shown_step_cause` ([Evidence and discussion](evidence-and-discussion.md#the-follow-up-timeline)). The callers decide:

| What happened | `cause` stored, and shown | Actor | `evidence_id` |
|---|---|---|---|
| Adding evidence (`add_evidence`) | `evidence` | The contributor | The item |
| Removing your own evidence (`delete_evidence`) | `evidence` | The contributor | The item |
| Verifying an item (`verify`) | `evidence` | The verifier | The item |
| A vote, or taking one back (`vote`) | `vote` | The voter | None |
| Marking the finding (`create_finding`) | `created` | The finder | None |
| A change of class (`update_finding`) | `edited` | The editor | None |
| A change of shape (`apply_shape_change`) | `edited`, as a change of class, so that no step tells someone who sees only the square that the finding has a shape | Whoever it is credited to, or none for an admin's removal | None |
| Withdrawing (`withdraw_finding`) | `withdrawn` | The finder | None |
| Answering or revealing a second look (`review.py`) | `second_look` | None, with the answerer as `quiet_for` | None |
| Taking back a second look (`review.delete_observation`) | `second_look_withdrawn`, shown as `counts_changed` | None, with the answerer as `quiet_for` | None |
| A moderator hiding evidence or showing it again (`moderation.set_hidden`) | `moderation`, shown as `counts_changed` | None | None |
| A moderator changing someone's role or standing (`moderation.reassess_standing`), see [Decision 0019](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md) | `moderation`, shown as `counts_changed` | None | None |

A vote's step names no item, because with the voter as its actor it would say who voted on which item and, from the step's direction, how, while an item gives its votes only as counts. A second look's step names no item and no actor, and `reassess` asserts that no `evidence_id` comes without an actor, that only `evidence` names an item, and that neither `second_look` nor `second_look_withdrawn` has an actor ([Decision 0008](decisions/0008-second-looks-are-blind.md)). A finding's page shows `second_look` only for a look given, which the `observation_added` event beside it says already. A look taken back records no event of its own, so the page shows it as `counts_changed`, "What counts towards it changed.", the cause it shares with a moderator hiding evidence or showing it again and with a change to someone's role or standing, a ban and its lifting included. The words are true whichever way the step went. A reader can't tell those apart, as before causes were served: a ban gives a step at the same instant to every finding the person added to, and a separate cause would mark those findings out and tell a ban from a deleted account. The stored row keeps the exact cause. The item named may since have been hidden or removed, and the step stays listed when it is.

### Notifications only

| Kind | Written by | To | Actor | Finding | `details` sent |
|---|---|---|---|---|---|
| `investigation_invitation` | `activity.notify_invitation`, from `investigations.put_member` on a new invitation | The invited person | The owner | None. `investigation` carries the investigation's public id | None |
| `keeping_offered` | `keeping.offer`, unless the person has an unread one about the finding | The person offered | None, so an admin's offer reads as a keeper's | Yes | None |
| `shape_suggested` | `suggestions.suggest`, unless the keeper has an unread one from the same suggester about the finding | The keeper | The suggester | Yes | None |
| `suggestion_decided` | `suggestions.accept` and `suggestions.decline` | The suggester | The keeper | Yes | `accepted` |
| `keeper_gone` | `keeping.forget_keeping`, when a deleted account kept markings | Each active admin but the person | None | None | `markings`, how many markings were left without a keeper |

`suggestions._notify` writes nothing to an inactive account or to the actor. None of these carries free text. An invitation names its investigation by id and never by title ([Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)).

Taking an offer, or saying "no thanks" to it, marks the `keeping_offered` notification read. A keeper's answer to a suggestion marks their `shape_suggested` notification from that suggester read, so the suggester's next one tells them again.

## What the feed and notifications list

`GET /activity` and `GET /notifications` both go through `feed._listed`, which keeps a row only while what it is about can still be seen by the viewer:

- Its kind is one this version names. A row of a kind a later version added is passed over ([Decision 0033](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)).
- Its finding, if it has one, isn't hidden from the viewer (`findings.not_hidden_clause`) and isn't withdrawn. A withdrawn finding's events leave both lists. So the `state_changed` to `withdrawn` that `withdraw_finding` writes to each follower is never listed or counted as unread, and every earlier notification about the finding leaves the list at the same moment.
- A `shape_extended` row is listed only to a viewer who sees the finding exactly: any signed-in member, and a signed-out visitor only on an open finding (`sensitivity.sees_exact_clause`).
- Its actor isn't banned. A deleted actor is shown as no one (`feed._shown_actor`).
- A `comment_added`, `evidence_added`, `followup_logged` or `mention_added` row is left out once the comment, evidence or mention named in `data` (`comment_id`, `evidence_id`, `mention_id`) is deleted or hidden from the viewer. A hidden comment or mention stays listed for moderators and its author. Hidden evidence, and evidence by a banned account, leaves the lists for everyone (`findings.standing_evidence_clause`). A `tier_changed` row isn't checked against its `evidence_id`.
- In the feed, an event on an investigation is listed only while the investigation is public and not hidden from the viewer. A hidden one stays listed for moderators and its owner (`feed.investigation_listed_clause`).
- In notifications, an invitation is listed while the person is still invited to the investigation or belongs to it. Once a moderator hides the investigation it leaves the list, except for an accepted member and for moderators (`feed._invitation_listed`).

Both lists are newest first by id, with the last id as the cursor.

### `GET /activity`

The feed is public. Its response is private and varies by cookie, because each item's finding carries its position as the viewer may see it.

| Parameter | Matches | Refused with |
|---|---|---|
| `bbox` | `activity.location`, the centre of the finding's square, by `ST_Intersects` | The API's box errors |
| `kind`, repeatable, at most 16 | Those kinds. Duplicates are ignored | 422 for a kind this version doesn't name |
| `finding` | One finding, by public id | 404 `finding_not_found`, also for a finding hidden from the viewer |
| `investigation` | One public investigation not hidden from the viewer | 404 `investigation_not_found` |
| `person` | The actor, by handle | 404 `user_not_found` for an unknown, deleted or banned account |
| `limit`, `cursor` | 50 by default, at most 200 | |

Filtering by box can tell nobody more than the square, which everyone may see, so a shrinking box can't narrow a protected finding down to its spot ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)). An event a second look caused has no actor, so it never matches `person`.

Each item is an `ActivityOut` with `id`, `kind`, `created_at`, `actor`, `finding`, `investigation` and `details`. `actor` is a `PublicUser`, or null. `finding` is an `ActivityFinding`: the public id, the title as the viewer may read it (`sensitivity.visible_text`), the class, the tier, the state and the location from `schemas.findings.location_out`. These are the finding's values now, not at the time of the event. `investigation` is the public id and the title, passed through the investigation's position guard for the viewer as its page does ([Investigations](investigations.md)). No response carries `activity.location`, a comment's text or an evidence link.

### A finding's steps for the timeline

The follow-up timeline doesn't read the feed. A finding's page lists its steps itself, from the same `tier_changed` rows, naming nobody (`steps` on `FindingDetail`, [Evidence and discussion](evidence-and-discussion.md#the-follow-up-timeline)). It leaves out a banned actor's rows while the ban lasts, by the condition the feed uses (`findings.actor_listed_clause`), so the page lists no step the feed leaves out. A step left out still breaks the chain of tiers: the next step's `tier_from` differs from the one before's `tier_to`, or the finding's tier from the last step's `tier_to`. A deleted actor's rows stay, so a break marks a banned actor's step, as the feed's `tier_from` and `tier_to` have always shown. A withdrawn finding's page still lists its steps, where the feed lists none.

### `GET /notifications` and `POST /notifications/read`

Both need a session and nothing more: a signed-in person who hasn't finished joining has notifications too. Every query is limited to the caller's own rows.

`GET /notifications` answers a `NotificationPageOut`: the page of `NotificationOut` items and `unread_count`, the number of the person's listed notifications still unread. An item has `id`, `kind`, `created_at`, `read`, `actor`, `finding`, `investigation` and `details`. `finding` is an `ActivityFinding`, and `investigation` is a public id, set only for an invitation. `limit` and `cursor` are as for the feed.

`POST /notifications/read` takes `{"ids": [...]}`, 1 to 200 ids (`MAX_MARK_IDS`), or `{"all": true}`, optionally with `up_to`, the newest id the person has seen, so one that arrived meanwhile stays unread. Anything else is 422: both or neither of `ids` and `all`, `up_to` without `all`, or an id outside 1 to 2^63−1. Ids that aren't the caller's are skipped without a word. The answer is `{marked, unread_count}`. It is limited to 600 an hour.

## The live stream

`GET /events/stream` sends server-sent events. It is one of three `async` endpoints, with the two terrain tile routes in `api/tiles.py`; every other endpoint is a plain `def` ([Decision 0048](decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md), [API](api.md)). It asks for no database session, because one would stay open as long as the stream.

On the wire:

- `: connected` with `retry: 3000` first (`RETRY_MS`).
- `event: activity`, with `id:` the activity id and `data:` a `StreamEvent`, `{id, kind, finding, investigation, actor}`. A client refetches through the API to show anything.
- `event: resync`: events may have been missed, so refetch what is on screen.
- `event: dropped` or `event: closed`, which end the stream. Each signal carries `{}`, because a browser ignores an event with no data.
- `: ping` every `FIELDCLUB_EVENTS_HEARTBEAT_S` seconds.

`bbox` and `finding` narrow the events. A box matches the centre of the finding's square, and the square never leaves the server. A stream ends after `FIELDCLUB_EVENTS_MAX_STREAM_S`.

### The hub

Each process has one `EventHub` (`events.get_hub`), made on the first stream and tied to that event loop. Its listener starts with the first subscriber. It holds a psycopg `AsyncConnection` that runs `LISTEN fieldclub_events`. Each client is a `Subscription`, an async generator waiting on its own bounded `asyncio.Queue`, so a client costs a coroutine and holds no worker thread and no database connection.

For each payload, when any client is connected, the hub parses it (`Announcement.parse`, which refuses any keys but the five) and asks once, in a worker thread with a session of its own, whether a signed-out visitor's feed lists the event and which square it is in (`feed.public_event`, `lookup_public`). So the stream announces only what the public feed lists: nothing on a hidden or withdrawn finding, a non-public investigation or by a banned account, and `shape_extended` only on an open finding. An event that can't be checked is logged and skipped, never announced unchecked. The event then goes to every client whose filter matches.

A client whose queue is full, `FIELDCLUB_EVENTS_QUEUE_SIZE` events behind, is dropped: its queue is emptied and given `dropped`, and it is sent nothing more. It keeps its place under the caps until its response ends (`unsubscribe`), because a client that stopped reading may still hold the connection.

The listener reconnects after any failure, waiting 0.25, 1, 2, 5 and then 10 seconds after failures in a row (`RETRY_DELAYS_S`), and sends `resync` to every client once back, because events sent meanwhile are lost. It runs `SELECT 1` every 15 s (`IDLE_CHECK_S`) whatever arrives, and at once when a client subscribes, and gives the connection up when no answer comes within 10 s (`CHECK_TIMEOUT_S`). Making the connection and running its `LISTEN` each have the same 10 s limit, so a reconnect can't hang on a peer that accepts it and never answers. TCP keepalives and a 30 s user timeout (`db.KEEPALIVES`), which every connection asks for, watch the connection in between, so one that went silent while Fly had the machine suspended is replaced within seconds of the first visitor after the resume. Should the listener stop all the same, the next subscriber starts it again.

`events.stop_hub()` ends every stream with `closed`. `fieldclub-api` calls it before uvicorn waits for open responses, and the app's lifespan calls it on shutdown, so shutdown doesn't wait for streams (`main.py`).

### The bus needs a direct connection

`LISTEN` hears nothing through a transaction pooler, so `config.database_address` turns Fly's pooled host `pgbouncer.<cluster>.flympg.net` into its direct one, `direct.<cluster>.flympg.net`, and gives every address the `postgresql+psycopg` driver. It finds the host with SQLAlchemy's own URL pattern, so a password holding a raw `/`, or an address with options and no database name, is rewritten too. It applies to `FIELDCLUB_DATABASE_URL` and, on a Fly machine only, to `DATABASE_URL`, which is read when the first is unset. The hub connects with `events.conninfo()`, the engine's address as a libpq string. The settings are in [Layout and conventions](layout-and-conventions.md).

### Limits on streams

| Limit | Value | Setting or constant | Refused with |
|---|---|---|---|
| Events a client may fall behind | 64, 1 to 10,000 | `FIELDCLUB_EVENTS_QUEUE_SIZE` | `dropped` |
| Streams from one address | 8 by default, 6 in production, and never more than a quarter of the process's cap | `FIELDCLUB_EVENTS_MAX_PER_ADDRESS` | 429 `too_many_streams` |
| Streams in one process | 1,000 by default, 26 in production | `FIELDCLUB_EVENTS_MAX_STREAMS` | 429 `too_many_streams` |
| Streams opened from one address | 240 an hour | `event_stream_opens` limiter | 429 `rate_limited` |
| Seconds between pings | 15 | `FIELDCLUB_EVENTS_HEARTBEAT_S` | |
| Longest stream | 1,800 s by default, 540 s in production | `FIELDCLUB_EVENTS_MAX_STREAM_S` | |

Settings refuse to load when the per-address cap is more than a quarter of the process's (`Settings._check_consistency`). Production's values are in `fly.toml`, and the previews have the same in `infra/fly/preview.toml`: 26 streams leave four of a machine's 30 requests (the service's `hard_limit`) for tiles and JSON, and 540 s is inside the 600 s a spike held one stream open through Fly's proxy.

## The activity feed in the interface

The feed is the panel at `/activity` (`ActivityPanel.tsx`). It asks `GET /activity` for 30 items at a time (`ACTIVITY_PAGE_SIZE`), newest first, with "Show more" (`useActivityFeed.ts`). A page is used for 30 seconds before it is asked for again, live events aside (`FEED_STALE_MS`).

The filters are "Where" and "What", kept in a zustand store outside the panel (`useFeedFilters`), so the layer panel can open over the feed without losing them. "In the map's view" sends the box the map's markers ask for: `snapBbox` widens the view by half a grid square, because the server matches each event by the centre of its finding's square, and the box is taken 300 ms after the map holds still. "What" offers the kinds in groups, as `vocab.activity_groups` in the API's [`GET /meta`](api.md#the-meta-document) names them (`vocab.ACTIVITY_GROUPS`, which `vocab._check_complete` holds to every kind the feed lists in exactly one group):

| Group | Kinds |
|---|---|
| Findings marked, drawn further or handed on | `finding_created`, `shape_extended`, `keeper_changed` |
| Steps and states | `tier_changed`, `state_changed` |
| Second looks | `observation_added` |
| Evidence and visits | `evidence_added`, `followup_logged` |
| Comments | `comment_added` |
| Mentions | `mention_added` |
| Investigations | `investigation_published` |

`activityGroups` in `kinds.ts` reads them from the loaded `/meta`. It leaves out a kind this build doesn't know, and a group left with none, so a choice always asks for what it says. A server older than the field names no groups, and the filter then offers "Where" only. `kinds.ts` also lists the kinds the feed shows (`FEED_KINDS`) and the five notification-only kinds (`NOTIFICATION_ONLY`), typed over every `ActivityKind`, so a new kind in the generated schema doesn't build until this build says whether the feed lists it. The filter bar also links to "Recent mentions", which belongs to the Activity mode.

`describe.ts` turns an item into a sentence from what the server sent and nothing more. An event with no actor, which is every event a second look caused ([Decision 0008](decisions/0008-second-looks-are-blind.md)), every event by a deleted account and anything the system did, names nobody and never guesses. Steps, states, explanations and evidence kinds take their words from `/meta`. `EventRow.tsx` draws the sentence, an icon for the kind and the time in words (`time.ts`). Each row opens its finding, marked on the map as Explore marks it, or its investigation, or for `keeper_gone` the admins' list of markings without a keeper. A finding whose place the viewer may not see is given by its square.

A line under the filters says what the live stream means for the feed: that new activity shows as it happens, that it is checked every minute or so, or that the reader is offline.

## Notifications in the interface

Notifications live in `src/features/notifications/`. Nothing is asked for, and no count is shown, unless someone is signed in.

The first page of `GET /notifications`, 20 at a time (`NOTIFICATIONS_PAGE_SIZE`), carries the unread count. It sits on the Account item of the mode rail, and on a phone on "More" and on the Account item under it (`NotificationCount.tsx`). It is drawn small for sight, as "99+" beyond 99, and said in words in the link's name (`unreadWords`). While the blind second-look queue is open, the count isn't shown and isn't asked for, because notifications carry findings' titles and steps (`useUnreadCount`, [Decision 0008](decisions/0008-second-looks-are-blind.md)). When the count goes up, one hidden polite live region in the shell (`NotificationAnnouncer.tsx`) says the new count. It says nothing for the count the page loads with, nor when the count goes down.

The list is the first section of the account page (`NotificationsSection.tsx`), drawn with the feed's `EventRow`. An unread notification is marked read once 60% of its row has been on screen (`useSeen.ts`, an `IntersectionObserver`). Rows seen within 800 ms of each other go in one `POST /notifications/read`, in chunks of at most 200 ids. A row keeps its "New" mark for as long as the page stays open. "Mark all as read" sends `{all: true, up_to}` with the newest id shown. Both show at once and are put back with a toast if the server refuses (`useMarkRead`, `readState.ts`).

The list is asked for again every ten minutes while the page is in view (`NOTIFICATIONS_REFRESH_MS`), because an invitation to an investigation has no event behind it.

## Live events in the interface

`LiveEvents.tsx`, mounted once by the shell, holds the app's one `EventSource` on `GET /events/stream`, through `liveStream.ts`. It asks for every event, with no box or finding, because a notification can be about any finding the person follows anywhere. The stream is open only while the page is visible and the browser online, and closed as soon as either stops.

An event is a hint, never data to show. `liveRefetch.ts` invalidates the queries it could have changed, and only those on screen ask again. Each target waits a short while so a burst is one request:

| Target | Asked for | Wait |
|---|---|---|
| The finding's page | When the event names a finding | 250 ms |
| The feed | Every event | 1 s |
| Notifications | When someone is signed in and the event's actor isn't them | 2 s |
| The map and the Explore list | `finding_created`, `tier_changed`, `state_changed`, `shape_extended` | 5 s |

The feed and notifications ask only for their first page again when the reader has paged further, and put what is new in front of what is already shown (`withNewestPage`), so reading far back doesn't multiply the requests. A tier change caused anywhere shows on an open finding's page within the 250 ms wait. The page's badge is keyed on the tier and state (`FindingHead.tsx`), so a new step or state swaps it in with the `fc-badge-in` animation (`finding.css`). Reduced motion turns every animation off (`ui/base.css`), and the badge then swaps without moving. `onLiveEvent` lets another feature hear each event for queries of its own. An open investigations list or page (`investigations/useLiveInvestigations.ts`) asks the lists, and that investigation, again on `investigation_published`.

`resync` refetches every query on screen except `/meta`, the session and the blind queue (`resyncs`).

When the stream stops, `LiveStream` does this:

- After `dropped` or `closed` it reopens the stream after 3 to 6 seconds (`REOPEN_AFTER_END_MS`).
- When the stream ends or breaks, the browser reconnects by itself once (`SELF_RETRIES`). If that fails too, because the server is down or a proxy drops the connection, the stream is closed and treated as a refusal, since a browser would otherwise retry every three seconds for ever.
- After a refusal before it starts, which a browser never retries, it tries again after a growing wait: five seconds, doubling, up to five minutes, each spread by a fifth either way (`retryDelay`). Meanwhile it asks `GET /activity?limit=1` every minute (`POLL_MS`), and refetches what is on screen when the newest id has moved on.
- Any reopening after events may have gone by unheard, and a return from hidden or offline, refetches what is on screen.

An `activity` event whose kind this build doesn't know, or whose fields aren't strings or null, is ignored (`parseStreamEvent`). A browser with no `EventSource` gets the status `unsupported`, and `LiveStream.start` returns without polling (`liveStream.ts`). The feed then says it is checked every minute or so, but nothing asks again until the reader does: `useActivityFeed` has no refetch interval.

## Tests

The backend's tests are in `backend/tests/activity/`: the feed and its filters (`test_feed.py`), notifications and who is told (`test_notifications.py`), the hub and the stream under a real uvicorn server (`test_events.py`), what a step names (`test_tier_evidence.py`), blindness across every list (`test_blind.py`), exact positions in every response (`test_leaks.py`), kinds a newer version stored (`test_newer_vocabulary.py`) and the plans over 100,000 rows (`test_performance.py`). The interface's unit tests sit beside the code in both feature folders. `frontend/e2e/activity.spec.ts` covers the feed, notifications and live changes in fixture mode. Fixture-mode tests stand in for `EventSource` themselves (`e2e/support/events.ts`, `src/test/fakeEventSource.ts`), and the default stubs answer the stream with one that says nothing and asks the browser to wait an hour. How suites run is in [Testing](testing.md).

## Constraints

- The event payload must stay under 7,900 bytes. It holds ids and a kind, and anything added to it reaches every connected browser unchecked by viewer.
- The stream announces only what a signed-out visitor's feed lists. A member hears no live event for a `shape_extended` on a protected finding, and sees it only when the feed is next asked for.
- Events sent while the listener is reconnecting are lost. Clients get `resync` and refetch.
- The hub's connection must reach PostgreSQL directly. Through a transaction pooler `LISTEN` hears nothing.
- `activity.location` is a square's centre, so a box filter is only as fine as 1 km.
- An `ActivityFinding` carries the finding's values at the time of reading. A row can't say what a finding's title or class was when the event happened.
- A finding's page lists at most 100 steps, the newest (`findings.LADDER_STEPS_SHOWN`).
- A follower is written a notification when a finding is withdrawn, and never sees it: notifications on withdrawn findings aren't listed.
- Notifications are written when the event is recorded, to the followers at that moment. Following a finding later brings none of its earlier events.
- Activity kinds have no words in `/meta`. The interface writes them in `kinds.ts` and `describe.ts`.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Recording events, notifications to followers, the bus payload, `relocate` | `backend/src/fieldclub/services/activity.py` |
| What the feed and notifications list, marking read | `backend/src/fieldclub/services/feed.py` |
| The hub, its listener and the stream's caps | `backend/src/fieldclub/services/events.py` |
| The routes | `backend/src/fieldclub/api/activity.py`, `api/notifications.py`, `api/events.py` |
| Response shapes and `details` | `backend/src/fieldclub/schemas/activity.py` |
| The direct database address | `backend/src/fieldclub/config.py` (`database_address`) |
| The feed panel, sentences and kinds | `frontend/src/features/activity/` |
| The live stream and refetching | `frontend/src/features/activity/LiveEvents.tsx`, `liveStream.ts`, `liveRefetch.ts` |
| Notifications, the count and the announcer | `frontend/src/features/notifications/` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Telling followers of a withdrawal | `withdraw_finding` writes a `state_changed` notification to each follower, but notifications on a withdrawn finding are never listed, so nobody sees it | [Interface leftovers](../plans/interface-leftovers.md) |
| Checking for news without `EventSource` | The feed says it is checked every minute or so, but nothing polls when the browser has no `EventSource` | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0001 — Plain synchronous endpoints](decisions/archive/0001-synchronous-endpoints.md), superseded by Decision 0048
- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0008 — Second looks are blind](decisions/0008-second-looks-are-blind.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0019 — Answers and votes keep the weight they were given with](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)
- [Decision 0033 — A version passes over stored values a later one added](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), points 16, 22 and 25
- [Decision 0048 — Endpoints stay synchronous, with the terrain tiles async and two outbound clients beside the shared one](decisions/0048-endpoints-stay-synchronous-with-the-terrain-tiles-async-and-two-outbound-clients-beside-the-shared-one.md), point 2
