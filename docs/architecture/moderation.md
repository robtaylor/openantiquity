# Moderation

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

Moderation is how members report what breaks the rules and how moderators act on it: the report queue, hiding and showing again, a finding's level set by a moderator, roles and trusted status, bans, and the log that records every one of these. The backend's code is `services/moderation.py`, the routes in `api/moderation.py` and `api/reports.py`, the shapes in `schemas/moderation.py`, and what a moderator may do to one person in `services/actions.py` (`person_actions`). The interface's is `src/features/moderation/` and `src/features/reports/`. The tables' columns are in [Data model](data-model.md). How a hidden finding is looked up everywhere is in [API](api.md). The confidence ladder's use of reputation is in [Confidence](confidence.md), the photo queue's photos in [Evidence and discussion](evidence-and-discussion.md), and an admin's removal of an orphaned marking in [Findings](findings.md#removing-an-orphaned-marking). Only its author deletes something, and a moderator hides someone else's work instead ([Decision 0013](decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md)).

## Who moderates

Roles are `member`, `trusted`, `expert`, `moderator` and `admin` (`vocab.Role`). `MODERATOR_ROLES` is moderator and admin. `MEDIA_APPROVER_ROLES` is `TRUSTED_ROLES`: trusted, expert, moderator and admin.

| Role | What moderation opens |
|---|---|
| Member | Reporting, and nothing under `/mod` |
| Trusted member, archaeologist | Reporting, and the photo queue (`/mod/media`) |
| Moderator | Everything under `/mod` but the orphaned markings |
| Admin | Everything, the orphaned markings included |

Every route under `/mod` takes `Contributor`, so it needs someone signed in, not banned and through the welcome step, reads included (Decision 0013). Someone who hasn't finished the welcome step gets 403 `onboarding_required`, and a banned account 403 `banned`. Then `require_moderator` (`moderation.check_moderator`) answers anyone below moderator 403 `moderators_only`, `require_admin` (`moderation.check_admin`) answers anyone but an admin 403 `admins_only`, and the photo queue's `require_photo_approver` answers a member 403 `photo_approvers_only`. Every `/mod` route is sent private, since its answer depends on who asks.

Writes under `/mod` are limited to 600 an hour per moderator (`moderation`), photo decisions to 600 an hour (`media_decisions`), and reports to 30 an hour per member (`reports`).

## Routes

| Route | Who | Does |
|---|---|---|
| `POST /reports` | Any contributor | Report something. 201 `ReportCreated` |
| `GET /mod/reports?status=&reason=` | Moderators | Reports in one state, `open` by default, oldest first |
| `POST /mod/reports/{report_id}/resolve` | Moderators | Uphold or dismiss, with a note |
| `POST /mod/{kind}/{target_id}/hide`, `/unhide` | Moderators | Hide or show again, with a reason. `kind` is `findings`, `comments`, `evidence`, `mentions`, `media` or `investigations` |
| `PUT /mod/findings/{public_id}/sensitivity` | Moderators | Set a finding's level, lower as well as higher, with a reason. Answers `FindingDetail` |
| `GET /mod/users/eligible?limit=&cursor=` | Moderators | Members who could be made trusted. 20 a page by default, 50 at most |
| `GET /mod/users/{handle}` | Moderators | One person, banned and deleted accounts included, with `actions` |
| `PUT /mod/users/{handle}/role` | Moderators | Give a role, with a reason |
| `POST /mod/users/{handle}/ban`, `/unban` | Moderators | Ban or lift a ban, with a reason |
| `GET /mod/actions?target_kind=&target_id=` | Moderators | The log, newest first |
| `GET /mod/media`, `POST /mod/media/{media_id}/approve`, `/reject` | Photo approvers | The photo queue (`api/media.py`) |
| `GET /mod/markings/orphaned`, `GET /mod/findings/{public_id}/shapes`, `PUT /mod/findings/{public_id}/marking` | Admins | Orphaned markings, described in [Findings](findings.md#removing-an-orphaned-marking) |

A reason or a note is 1 to 1,000 characters (`ReasonIn`, `schemas.media.REASON_MAX`), a resolving note and a report's note at most 2,000 (`NOTE_MAX`), and a target's reference or a handle in a path at most 64 (`TARGET_REF_MAX`).

## Targets

A report, a hide and a log entry each name a target by kind and reference (`vocab.ReportTarget`): `finding`, `comment`, `evidence`, `mention`, `photo`, `user` or `investigation`. The API names a finding or an investigation by its public id, a person by handle, and anything else by its numeric id (`moderation.ref_of`). The tables store the target's own `id` whatever its kind.

`moderation.load_target` turns a reference into the row, and answers 404 `target_not_found` for anything the person asking may not see, so nobody can report, or learn of, something hidden from them. A finding goes through `findings.get_finding` and an investigation through `investigations.load`, the one lookup each has. A photo is seen by `media.may_fetch_media`, a comment or mention while it isn't deleted and isn't hidden from the viewer, evidence while it isn't deleted and either stands or the viewer is a moderator, and a person while the account isn't deleted. Anything on a hidden finding is not found for someone who can't see that finding.

Whoever posted a target is its owner (`moderation.owner_of`): a finding's finder, the person themselves, an investigation's owner, and the `user_id` of anything else.

The queue and the log describe each target as it is now (`moderation.summarise`, served as `TargetOut`): its kind, id and `ref`, `exists`, `hidden`, `removed`, the finding it belongs to with that finding's own `hidden`, its owner as `PublicUser`, its title, body, link and photo address, and when it was made. `ref` is null once the target no longer exists. `removed` means deleted by its author, a photo refused, or a person who deleted their account. A person's title is their public display name and their body is their bio. A 16 or 17 year old's provider name is shown to nobody, moderators included ([Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)).

## Reports

`POST /reports` takes `{target_kind, target_id, reason, note}` (`moderation.create_report`).

- `reason` is one of `vocab.REPORT_REASONS`, which the API's [`GET /meta`](api.md#the-meta-document) serves as `vocab.report_reasons` with each one's label, hint and `due_hours`.
- `note` is optional and read only by moderators.
- Something the reporter can't see is 404 `target_not_found`. Reporting one's own account is 422 `cannot_report_self`. The server doesn't refuse a report on one's own work.
- One open report per reporter and target: a second is 409 `already_reported`, held by the partial unique index `uq_reports_open_per_reporter`. Other people may report the same target.
- Within 24 hours (`REPORT_COOLING_OFF`) of that reporter's report on the same target being dismissed, another is 409 `recently_dismissed`.

The answer, `ReportCreated`, holds the report's id, target, reason and time, and nothing about what happens next. A reporter is told nothing more, and nothing a moderator writes reaches any one member (Decision 0009).

| Reason | Label | Due |
|---|---|---|
| `location_risk` | Puts a site at risk | |
| `illegal` | Illegal | |
| `intimate_image` | Intimate image | 48 hours |
| `privacy` | Reveals personal details | |
| `defamation` | Untrue about a person | 48 hours |
| `abuse` | Abusive | |
| `under_age` | Under 16 | |
| `spam` | Spam | |
| `misleading` | Deliberately false | |
| `other` | Something else | |

## The report queue

`GET /mod/reports` lists reports in one state, `open` unless `status` says `upheld` or `dismissed`, oldest first by id, optionally for one `reason` (`moderation.report_queue`). It leaves out every report the moderator made, and every report about them or anything they posted (`_involves`). Each `ReportOut` carries the reason, the note, the reporter, the target as it is now, `open_on_target`, `due_at`, and who resolved it and when. `open_on_target` counts the open reports on the same target, this one included. `due_at` is set while a report is open for a reason with `due_hours`, as the report's time plus those hours (`moderation.due_at`). A report on a person carries `person_actions`, what this moderator may do to them, exactly as `GET /mod/users/{handle}` gives `actions`, a deleted account's included. Any other report's is null.

`POST /mod/reports/{report_id}/resolve` takes `{outcome, note}`, where `outcome` is `upheld` or `dismissed` (`moderation.resolve_report`). It locks the report and refuses in this order: 404 `report_not_found`, 409 `report_already_resolved`, and 403 `own_report` for a report the moderator made or one about them or their work. It then resolves every open report on the same target with the same outcome, logs one `resolve_report` with the note and `data = {"outcome": …, "reports": [ids]}`, and answers `Resolved`: the report and how many were resolved. Resolving hides nothing. Hiding the target is its own action.

## Hiding

A moderator hides a finding, a comment, a piece of evidence, a mention, a photo or an investigation, and shows it again (`moderation.set_hidden`, `HIDEABLE`). A person is banned, never hidden. Each route takes `{reason}` and answers `Hidden`: `{target_kind, target_id, hidden, hidden_at}`.

- The target is found with `load_target`, as the moderator sees it, so 404 `target_not_found` when it isn't there.
- Something the moderator posted is 403 `own_content`.
- Hiding what is hidden is 409 `already_hidden`, and showing what isn't is 409 `not_hidden`.
- The change is made under the finding's row lock for anything on a finding, and under the investigation's for an investigation. A photo is hidden without a lock. It sets or clears `hidden_at`, recounts the finding's `comment_count` and `mention_count` for a comment or a mention, and reassesses the finding with no actor for evidence. It logs `hide` or `unhide` with the reason.

It takes effect for everyone on their next request. What it does to each kind of thing:

| Kind | Who still sees it | What else changes |
|---|---|---|
| Finding | Its finder and moderators. Everyone else gets 404 `finding_not_found`, and lists leave it out (`findings.may_see_hidden`; the lookup is in [API](api.md)) | |
| Comment | Its author and moderators. Everyone else reads it as removed, with no author and no body | Leaves `comment_count` |
| Evidence | Nobody on the finding's page, moderators included (`findings.standing_evidence_clause`). Only moderators find it by id | Stops counting at once, and the finding is reassessed. Leaves credits and exports. The log is the only way to show it again |
| Mention | Its adder and moderators, who see it marked `hidden` | Leaves `mention_count`, the finding's list, the recent feed, profiles, the feed and notifications for everyone else. While hidden it holds its address on the finding, even once its adder removes it, so neither a member nor the channel scan can add it again: 409 `mention_hidden` |
| Photo | Its uploader and moderators (`media.may_see_media`) | |
| Investigation | Its members and moderators (`investigations.may_read`) | Leaves the public list and the feeds. A private one is found by its owner alone, so a moderator can't open it to hide it |

An event a moderator's action causes, such as a tier change after evidence is hidden, has no actor, so no moderator is named in a feed.

A moderator takes down someone else's comment, evidence or mention only by hiding it. `DELETE /comments/{id}`, `DELETE /evidence/{id}` and `DELETE /mentions/{id}` are for the author alone, and refuse anyone else, moderators included, with 403 `comment_forbidden`, `evidence_forbidden` and `mention_forbidden` (Decision 0013).

Every read route says in `backend/tests/test_routes.py` how it leaves hidden things out (`hidden_test`) or why it holds nothing a moderator can hide (`nothing_hidden`). `tests/moderation/test_hidden_everywhere.py` hides each kind of thing in turn and reads every route that table sends to it as every kind of viewer.

## A finding's level

A moderator sets a finding's level, lower as well as higher, through `PUT /mod/findings/{public_id}/sensitivity` `{level, reason}` (`moderation.set_sensitivity`). A finding is `open` or `protected` ([Decision 0032](decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md)). The finding is locked, a moderator's own finding is 403 `own_content`, and a level they may not set is 403 `sensitivity_change_forbidden`. A change is logged as `change_sensitivity` with the reason and `data = {"from": …, "to": …}`. Setting the level it has already changes nothing and logs nothing. The answer is the finding's page as the moderator sees it. What each level sends each reader is in [Sensitivity](sensitivity.md).

The members' route, `PUT /findings/{public_id}/sensitivity`, only raises a level (`moderation.raise_sensitivity`). A moderator who asks it for a lower level gets 403 `lower_through_moderation`, so lowering always goes through `/mod` with a reason. A moderator who raises the level of someone else's finding there is logged as `change_sensitivity` with no reason. A finder raising their own isn't logged, whatever their role.

## Roles and trusted status

`PUT /mod/users/{handle}/role` `{role, reason}` gives someone a role (`moderation.change_role`). `check_role_change` refuses in this order:

1. Anyone changing their own role: 403 `role_change_forbidden`, "Nobody changes their own role."
2. Making or unmaking an admin: 403 `role_change_forbidden`. Admins are made outside the API.
3. Making or unmaking a moderator, by anyone but an admin: 403 `role_change_forbidden`. A moderator gives and takes away `member`, `trusted` and `expert` (`MODERATOR_MANAGED_ROLES`).
4. A banned account: 409 `user_banned`.
5. A member made trusted with fewer than fifty points: 409 `not_eligible`, with a message that gives the points they have, rounded down to a tenth, so nobody below fifty reads as having fifty. The fifty is `TRUSTED_AT = 50.0` in `services/reputation.py`.

A deleted account is 404 `user_not_found`. Giving the role someone has already changes nothing and logs nothing. Otherwise the role is set, `change_role` is logged with `data = {"from": …, "to": …}`, and the findings the person's role bears on are reassessed with no actor (`moderation.reassess_standing`): those they found and those with evidence they added or verified. Findings they only answered or voted on aren't reassessed ([Decision 0019](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)).

Points never make anyone trusted. `reputation.record_awards` reports the members who have just reached fifty points, and only logs it. A moderator decides, through the list of members who could be made trusted ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)). Trusted members, archaeologists, moderators and admins are `TRUSTED_ROLES`: they protect a finding someone else found, approve photos, download a protected finding's exact place, and their second looks count as an experienced review. The weights are in [Confidence](confidence.md) and the downloads in [Sensitivity](sensitivity.md).

### Who could be made trusted

`GET /mod/users/eligible` lists accounts whose role is `member`, with fifty points or more, that aren't banned or deleted, in the order they joined (`moderation.eligible_members`). Each `Eligible` holds:

- `user`, the member as `ModUser`;
- `sources`, the points they earned from each finding, most first, each with the finding, the points, the reasons and `others`: everyone else who marked, answered, added evidence to, voted on or verified it;
- `associates`, those other people counted across all the findings, most often first.

Second looks stay blind for moderators ([Decision 0008](decisions/0008-second-looks-are-blind.md)). The people who answered a finding, and the points earned by answering it, are tied to that finding only when the moderator reading the list found or answered it. Otherwise answer points are added up in one source with no finding and the reason `second_looks` (`SECOND_LOOKS`), and those answerers are left out of `others`.

## One person

`GET /mod/users/{handle}` shows one person to a moderator, a banned or deleted account included (`moderation.get_person`). `ModPerson` holds the handle, display name, role, reputation, age band, when they joined, `banned`, `banned_at`, `deleted` and `actions`. It never holds an email address or a sign-in identity. The name follows `PublicUser`'s rules.

`actions` is `{allowed, reason, message}` for each of `ban`, `unban` and every role under `roles` (`PersonActionOut`), a finding page's shape with a message added. `services.actions.person_actions` works each one out by running the route's own checks in the route's order, so `reason` is the code the route would answer. `message` is the route's own message, except for a deleted account and for `current_role`, below, whose messages are written for the moderator looking at the person. Both are null when the action is allowed:

| Action | Checks | Reasons |
|---|---|---|
| `ban` | Account present, `check_may_ban`, not banned | `user_not_found`, `ban_forbidden`, `already_banned` |
| `unban` | Account present, `check_may_ban`, banned | `user_not_found`, `ban_forbidden`, `not_banned` |
| `roles.<role>` | Account present, `check_role_change`, not the role they have | `user_not_found`, `role_change_forbidden`, `user_banned`, `not_eligible`, `current_role` |

`current_role` is the one reason no route raises, and its message is "This is the role they have now." The writes find a person with `moderation.get_user`, which leaves deleted accounts out, so a deleted account is `user_not_found` everywhere. Its message in `actions` is "Their account is deleted, so nothing can be changed.", where the routes say there is nobody with that handle.

## Bans

`POST /mod/users/{handle}/ban` `{reason}` bans someone, and `POST /mod/users/{handle}/unban` `{reason}` lifts it (`moderation.ban`, `moderation.unban`). `check_may_ban` refuses with 403 `ban_forbidden` anyone acting on themselves, anyone acting on an admin, and anyone but an admin acting on a moderator. A ban on someone banned is 409 `already_banned`, and lifting one from someone who isn't is 409 `not_banned`. Each answers `Ban`: the person as `ModUser` and `sessions_ended`, which is 0 for lifting a ban. Each is logged, a ban with `data = {"sessions": n}`.

A ban:

- ends every session the person has at once (`auth.sessions.revoke_all_sessions`), so their next request is signed out, and signing in again is refused with 403 `banned` (`auth.signin.check_can_sign_in`). A session of a banned account that still exists is treated as signed out, or 403 `banned` where a route needs a user (`auth/deps.py`). Sign-in is in [Accounts](accounts.md);
- stops their evidence and their verifications counting while it lasts, and takes their evidence off finding pages and out of exports (`findings.standing_evidence_clause`). Evidence they verified doesn't name them while the ban lasts (`findings._standing_verifier`);
- leaves their second looks and votes counting as they were given (Decision 0019);
- stops their square surveys counting in coverage and in choosing the next square (`squares.counted_clause`);
- takes their events and notifications out of every list, because the feed drops rows whose actor is banned (`services.feed`), and the live stream never announces them. A finding's page leaves out the steps they caused, by the same condition (`findings.actor_listed_clause`). A ban doesn't close a stream they hold open: the stream takes no user and carries only what the public feed lists until it ends. The feed and the stream are in [Activity](activity.md);
- leaves any investigation invitation waiting for them in place. They can't accept it while banned, since accepting needs them signed in and they can't sign in. Invitations are in [Investigations](investigations.md);
- makes their profile answer `user_not_found` (`people.get_person`), described in [Accounts](accounts.md);
- clears every offer of a marking's keeping made to them (`findings.clear_offers_to`). Lifting the ban clears every standing offer on what they keep (`findings.clear_offers_kept_by`). Both are in [Findings](findings.md#keeping-and-suggestions);
- reassesses, with no actor, every finding they found or added evidence to or verified, and lifting the ban does it again.

Their findings, comments, mentions and investigations stay. A moderator hides any that need it. Points already paid stay paid.

## The log

Every action above, and every photo approved or refused, writes one `moderation_actions` row: who, the action, the target's kind and id, when, the reason and `data` (`moderation.log_action`). Rows are never changed. `log_action` also writes the actor's handle, the action, the target and `data` to the host's log, so `data` never holds a shape or free text.

| Action | Target | Reason | `data` |
|---|---|---|---|
| `hide`, `unhide` | The thing | Given | |
| `resolve_report` | The report's target | The note | `outcome`, `reports` |
| `change_role` | The person | Given | `from`, `to` |
| `ban` | The person | Given | `sessions` |
| `unban` | The person | Given | |
| `change_sensitivity` | The finding | Given, or none through the members' route | `from`, `to` |
| `approve_photo` | The photo | None. Logged the first time only | |
| `reject_photo` | The photo | Given | |
| `remove_marking` | The finding | Given | `from_revision`, `to_revision` |

`GET /mod/actions` lists the log newest first, each `Action` with its actor, the target as it is now (`TargetOut`), the reason and `data` (`moderation.list_actions`). `target_kind` with `target_id` narrows it to one target, named as the API names it. `target_id` without `target_kind` is 400 `target_kind_required`, and a reference that names nothing gives an empty page. A row whose action or kind of target this version has no name for is left out in the query, so a page is still full ([Decision 0033](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)).

The log can't be skipped. The routes members use refuse a moderator what only a moderator could do to someone else's work, as the hiding and level sections say, and `tests/moderation/test_the_log_cannot_be_skipped.py` holds every route that changes something to that.

## The photo queue

`GET /mod/media` lists photos waiting for approval, oldest first, leaving out the approver's own and those of banned uploaders (`media.approval_queue`). `POST /mod/media/{media_id}/approve` and `POST /mod/media/{media_id}/reject` `{reason}` decide one, through `moderation.approve_photo` and `moderation.reject_photo`, which log them. A refused photo's file is deleted once the refusal has committed. Photos themselves are in [Evidence and discussion](evidence-and-discussion.md).

## Orphaned markings

Admins alone list the markings whose keeper's account is deleted or banned, and take one back to an earlier shape or remove its shape, logged as `remove_marking` ([Decision 0040](decisions/0040-an-admin-takes-back-an-orphaned-marking-s-shape-and-never-deletes-the-finding.md)). The routes, their refusals and the interface are in [Findings](findings.md#removing-an-orphaned-marking).

## The report button

`reports/ReportButton.tsx` is "Report". It is rendered through `ReportSlot` (`features/finding/Slots.tsx`) on a finding's head, each comment, each piece of evidence and an evidence item's photo ("Report photo"), and directly on each mention card, an investigation's page and a person's page. It names its target as the API does (`reports/api.ts`). It isn't offered on the viewer's own work or on themselves, judged by comparing the owner's handle with the viewer's.

- A signed-out person, or one who hasn't finished the welcome step, is asked to first (`useSignedInFirst`, on `useRequireAccount`).
- The dialog lists `/meta`'s `vocab.report_reasons` with each hint beside it, and takes an optional note of up to 2,000 characters that only moderators read. Sending without a reason says "Choose what's wrong first."
- Once sent, it says what happens next (`afterReport` in `reports/words.ts`): a moderator looks, within the reason's `due_hours` where it has them, the reporter won't hear back, and whoever posted it, or the person reported, isn't told who reported it.
- A refusal is said in the dialog in plain words for `already_reported`, `recently_dismissed`, `cannot_report_self`, `target_not_found` and `rate_limited`, and in the server's words otherwise (`reportProblem`). The dialog keeps the reason and the note.

## Moderation in the interface

### The panel and its tabs

`/mod/:section?` is `ModerationPanel.tsx`. The account page links to it only for the roles that may use it (`ModerationLink.tsx`): "Moderation", or "Photos waiting for approval" for someone who gets the photo queue alone. A moderator also gets "Moderate" on someone else's person page, which opens the lookup for that person (`people/ProfilePanel.tsx`).

`sectionsFor(role)` decides the tabs, each a path:

| Tab | Path | Who |
|---|---|---|
| Reports | `/mod` | Moderators and admins |
| Photos | `/mod/photos` | Photo approvers |
| Members | `/mod/members` | Moderators and admins |
| No keeper | `/mod/markings` | Admins |
| Log | `/mod/log` | Moderators and admins |

A tab someone may not open, typed as an address, takes them to their first one. A signed-out person is asked to sign in ("Sign in to moderate"). Anyone whose role opens nothing is told the part is for moderators and pointed at the Report button. Someone who hasn't finished the welcome step is shown "Finish joining first" (`FinishJoiningFirst.tsx`), since every `/mod` route needs it (Decision 0013). A 403 `onboarding_required` from any request opens the welcome sheet (`account/session.ts`), and a 401 ends the session, which the panel then answers with "Sign in to moderate".

Every moderation action asks for a reason in `ReasonDialog.tsx`, which won't go ahead with none and caps it at 1,000 characters. The dialog closes at once. Hiding, showing again, resolving, a level and "Make trusted" show their effect straight away and are put back with a toast if the server refuses. The lookup's actions wait for the server instead. All query keys are under `["moderation"]` (`keys.ts`), and the session drops them when the person changes.

### The report queue

`ReportQueue.tsx` asks `GET /mod/reports?status=open` once for each reason `/meta` gives `due_hours`, up to 50 each, and pages the rest 20 at a time. `queueOrder` (`describe.ts`) puts the reports with a deadline first, soonest due first and marked "Due by …" or "Overdue since …", then the rest oldest first, each report once.

Each card shows the reason in `/meta`'s words, who reported it and when, how many open reports the target has, the reporter's note, and `TargetSummary.tsx`: what was reported and on which finding, who posted it and their role, its title, words, link and photo, whether it is hidden, removed or gone, and "See it in place". A link that isn't a web address is shown and never followed.

Uphold and Dismiss open a dialog that asks for a note for the log and says how many other open reports it resolves too. Upholding offers "Hide it as well", ticked, where the target can be hidden, still exists, isn't hidden and wasn't posted by the moderator. The hide is sent before the resolve. Resolving takes every card on that target out of the list. A live target that can be hidden has Hide or Show again on its card. A reported person's card has "Look up" (`LookUpLink`, `lookUpPath` in `paths.ts`), which opens the members tab's lookup, and no Ban button of its own.

### Members

`Members.tsx` has two parts.

"Could be trusted" lists `GET /mod/users/eligible`, 20 at a time. Each card shows the member's points and when they joined, where the points came from in words (`pointSourceWords`), with "Second looks, counted together" for the source with no finding, who else was on each finding, and who else was on those findings and on how many. It offers "Make trusted", which asks for a reason, and "Look up". It has no Ban button of its own.

"Find a member" looks a handle up through `GET /mod/users/{handle}`, kept in the address as `?handle=`. The card shows the role, whether the person is banned and since when or that the account is deleted, their points and when they joined, and links the name to the person's page only when they are neither banned nor deleted. `personOffer` (`personActions.ts`) reads `actions`: it offers "Change role" with exactly the roles allowed, and Ban or "Lift the ban" (`BanButton.tsx`) where allowed. It says why each other thing isn't allowed in the refusal's `message`, grouping the things that share one, and says nothing for `current_role`, `already_banned` and `not_banned`. A refusal with no message reads "OpenAntiquity doesn't allow this just now." A role change or a ban is sent, and then the person is asked for again whether the server made the change or refused it. Until that answer is in, the card says "Saving…" and offers nothing. A refusal also says why in a toast. A lookup refused with `user_not_found`, `moderators_only`, `banned` or `onboarding_required` says so in a state of its own.

### The log

`ActionLog.tsx` lists `GET /mod/actions` 20 at a time, each entry as a sentence (`actionSentence` in `describe.ts`), with its reason, when, and the target's summary under "What it was about". What each action did, what it was done to and how a resolved report ended are `/meta`'s `moderation_actions`, `moderation_targets` and `report_outcomes` (`vocab.MODERATION_ACTIONS`, `REPORT_TARGETS` and `REPORT_OUTCOMES`), read by `verbOf` and `targetWords` in `describe.ts`. A target is named three ways, for a heading ("Comment"), a sentence ("a comment") and a button ("this comment"), and the report button and `HideButton` use the third and the second. A server older than these gives no verb, and the entry says "acted on" with no detail, and it names a target by its own id, spelt out ("the comment", "this user"), with a noun of its own for "Hide this comment". A level is named in `/meta`'s words, and a level `/meta` doesn't list by its code. A `hide` entry whose target still exists and is still hidden offers "Show again", which is the only way back for hidden evidence.

### On a finding's page

A moderator gets Hide on other people's comments and evidence (`HideButton.tsx`, in `finding/Discussion.tsx` and `finding/evidence/EvidenceItem.tsx`), never Remove. Its dialog says what hiding that kind of thing does (`HIDING`).

`FindingModeration.tsx` adds a Moderation section to a finding's page when the finding's `actions` allow `hide` or `show`, which is to a moderator on someone else's finding. It offers "Hide it" when `hide` is allowed and "Show it again" when `show` is, and says the finding is hidden then. "Change its level" offers the next level down when `lower_level` is allowed and the next level up when `raise_level` is, in the order of `/meta`'s `sensitivity_levels`, and sends `PUT /mod/findings/{public_id}/sensitivity`. `raise_level` is the finder's route's flag, and a moderator may raise any finding's level, so on someone else's finding it says what the moderators' route does too. After hiding or showing, the finding is asked for again.

### What the interface decides for itself

These rules and words are held by the interface, because no route gives them:

- The number 50 is written as "fifty" by hand in the trusted role's hint in `vocab.ROLES` (served as `vocab.roles`) and in the note above a member's own points, "At fifty, a moderator can make you a trusted member" (`people/ProfilePanel.tsx`). A backend test fails if `TRUSTED_AT` stops being 50. The "Could be trusted" list gets the number from `/meta`'s `limits.moderation.trusted_at_points` (`Members.tsx`), and says "enough points" when a server doesn't give it.
- Which parts of moderation a role opens: `isModerator`, `isAdmin` and `mayApprovePhotos` in `access.ts`. `isAdmin` decides only whether "No keeper" is offered. What an admin may do to one marking is the finding's `actions.hand_on` and `actions.remove_marking`.
- When `HideButton` shows itself on a comment or an evidence item: to a moderator through the welcome step who didn't post the thing. Neither carries `actions` for hiding.
- When upholding offers to hide the target (`mayHide` in `ReportQueue.tsx`).

## Tests

The backend's tests are in `backend/tests/moderation/`: who may call each route (`test_permissions.py`), reports, hiding, the walk over every read route (`test_hidden_everywhere.py`), levels and the log, roles and bans, one person's `actions` held to what the routes do (`test_person.py`), what the moderators' and admins' routes give of a position (`test_leaks.py`), orphaned markings, and the log's two guards. The interface's are beside the code (`ModerationPanel.test.tsx`, `Markings.test.tsx`, `describe.test.ts`, `TargetSummary.test.tsx`, `reports/ReportButton.test.tsx`), and `frontend/e2e-full/moderation.spec.ts` reports a comment, hides it from the queue and checks it is gone for a third account, and approves a photo. How the suites run is in [Testing](testing.md).

## Constraints

- Nobody moderates their own work: a moderator can't hide, show again or set the level of what they posted, or resolve a report they made or one about them or their work.
- Hiding never deletes. Only an author deletes, and a hidden comment, piece of evidence or mention its author removed can't be shown again: 404 `target_not_found`.
- A private investigation can't be hidden, because a moderator can't open it.
- Admins are made and unmade outside the API, and can't be banned through it.
- A ban leaves second looks and votes counting.
- Points paid before a ban stay paid. There are no penalties.
- The reporter is never told the outcome, and no moderator's words reach any one member.
- Log rows are never changed or removed through the API.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| Reports, the queue, hiding, levels, roles, bans, the eligible list and the log | `backend/src/fieldclub/services/moderation.py` |
| The routes | `backend/src/fieldclub/api/moderation.py`, `api/reports.py`, `api/media.py` (photo queue) |
| What a moderator may do to one person | `backend/src/fieldclub/services/actions.py` (`person_actions`) |
| The report button | `frontend/src/features/reports/` |
| The moderation panel, its tabs, the lookup, the log, and the finding page's controls | `frontend/src/features/moderation/` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Banning from a report or the eligible list | A reported person's card and each "Could be trusted" card link to the lookup, and carry no Ban button of their own. The report queue's answer carries `person_actions` for each reported person, and the interface doesn't read it: where a ban is given waits on the owner. The eligible list carries no `actions` | [Interface leftovers](../plans/interface-leftovers.md) |
| Hiding a comment or an evidence item | `HideButton.tsx` decides by a rule of its own when to show, because a comment's and an evidence item's `actions` don't say whether hiding is allowed | [Interface leftovers](../plans/interface-leftovers.md) |
| Roles and words from the server | Two things are still the interface's own. The note above a member's own points says "At fifty, a moderator can make you a trusted member", with the number written into the sentence (`people/ProfilePanel.tsx`) where `/meta`'s `limits.moderation.trusted_at_points` gives it. And which parts of moderation a role opens is decided in `access.ts`, with no route giving it | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0008 — Second looks are blind](decisions/0008-second-looks-are-blind.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0013 — Moderators hide what others posted, and every moderation route needs the welcome step](decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md)
- [Decision 0019 — Answers and votes keep the weight they were given with](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)
- [Decision 0032 — Findings are open or protected, and the restricted level is dropped](decisions/0032-findings-are-open-or-protected-and-the-restricted-level-is-dropped.md)
- [Decision 0033 — A version passes over stored values a later one added](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)
- [Decision 0040 — An admin takes back an orphaned marking's shape and never deletes the finding](decisions/0040-an-admin-takes-back-an-orphaned-marking-s-shape-and-never-deletes-the-finding.md)
- [Decision 0047 — The build contract's choices that no other record explains are kept as one record, a point for each](decisions/0047-the-build-contract-s-choices-that-no-other-record-explains-are-kept-as-one-record-a-point-for-each.md), point 36 (Proposed)
