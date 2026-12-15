# Evidence and discussion

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

This area is what gathers on a finding's page: what the viewer may do there (`actions`), evidence and the votes on it, comments, following, mentions with their link previews, photos, the follow-up timeline, and downloads. The backend's code is `api/evidence.py`, `api/comments.py`, `api/mentions.py`, `api/media.py`, the page and export routes in `api/findings.py`, `services/actions.py`, the evidence, comment and follow parts of `services/findings.py`, `services/mentions.py`, `services/unfurl.py`, `safe_fetch.py`, `services/media.py`, `storage.py` and `services/exports.py`. The interface's is `frontend/src/features/finding/`, `features/mentions/` and `features/photos/`. Neighbours: the ladder, next steps and second looks are [Confidence](confidence.md); a finding's shape, the byline, keeping and suggestions are [Findings](findings.md); what each reader is sent about where a finding is, downloads' positions included, is [Location sensitivity](sensitivity.md); hiding, reports and roles are [Moderation](moderation.md); the events and notifications these actions record are [Activity](activity.md).

## A finding's page

`GET /findings/{public_id}` answers `FindingDetail`, built by `services/findings.finding_view` for one viewer and shaped by `FindingDetail.from_view` in `schemas/findings.py`. It is marked private and varies by cookie, as every response in `api/findings.py` is. Beside the finding's own fields it carries:

| Field | Holds |
|---|---|
| `assessment` | Tier, state and its reason, score, next tier, `next_steps`, and `tallies` only when `answers_visible` ([Confidence](confidence.md)) |
| `evidence` | Every standing item, oldest first, unpaged (`evidence_for`) |
| `credits` | Who did what. People who answered are left out unless the viewer may see answers ([Decision 0010](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)) |
| `answers_visible`, `my_observation` | For the second look ([Confidence](confidence.md)) |
| `following` | Whether this viewer follows the finding |
| `keeper`, `keeping` | [Findings](findings.md#keeping-and-suggestions) |
| `actions` | What this viewer may do, below |
| `steps` | The newest 100 steps on the ladder, oldest first, each `{id, at, tier_from, tier_to, cause, evidence_id}` (`LadderStepOut`), read from the finding's `tier_changed` events by `findings.ladder_steps`. A step names nobody. `cause` is one of the `step_causes` in the API's [`GET /meta`](api.md#the-meta-document), mapped from the stored cause by `vocab.shown_step_cause`, or null for a step recorded before causes were and for a cause this version doesn't know. A change of class and a change of shape share the cause `edited`, so no step says a protected finding has a shape. A second look taken back, a moderator hiding evidence or showing it again, and a change to someone's role or standing, a ban and its lifting included, share `counts_changed`, so no step says which ([Activity](activity.md#who-a-step-or-a-change-of-state-names)). Every viewer, moderators included, is served the same causes. A banned actor's steps are left out while the ban lasts, as the feed leaves out their rows. A step recorded before causes were that names an item has `cause` `evidence`. A step with a tier this version doesn't know is left out |

Comments, mentions and other people's answers aren't in it. Each has its own route.

### `actions`

`services/actions.finding_actions` answers, for one viewer, whether they may answer, add evidence, comment, edit, withdraw, raise the level, lower it, verify, hand the marking on, take up an offer of it, take back an orphaned marking's shape, suggest a change to the shape, decide suggestions, and, for a moderator, hide the finding or show it again. Each is `{allowed, reason}` (`ActionOut`). It works each one out by running the check functions its route runs, in the same order, and catching the error a refusal raises, so `reason` is the code the route would refuse with. `evidence_actions` does the same for each evidence item's own `vote` and `verify`.

| Action | Route | Checks |
|---|---|---|
| `answer` | `PUT /findings/{id}/observation` | `review.check_may_answer`, then no answer given yet |
| `add_evidence` | `POST /findings/{id}/evidence` | `findings.check_may_add_evidence`: not withdrawn, sees the exact place |
| `comment` | `POST /findings/{id}/comments` | Any contributor |
| `edit` | `PATCH /findings/{id}` | `findings.check_keeper` |
| `withdraw` | `POST /findings/{id}/withdraw` | `findings.check_may_withdraw`, the finder's alone |
| `raise_level` | `PUT /findings/{id}/sensitivity` to the next level up | `sensitivity.may_change_sensitivity` |
| `lower_level` | `PUT /mod/findings/{id}/sensitivity` to the next level down | `moderation.check_moderator`, then `check_may_set_sensitivity` |
| `verify` | `POST /evidence/{id}/verify` | `findings.check_may_verify`, then some item whose own `verify` is allowed |
| `hand_on`, `take_keeping`, `remove_marking`, `suggest`, `decide_suggestions` | The keeping, marking and suggestion routes | [Findings](findings.md#keeping-and-suggestions) |
| `hide`, `show` | `POST /mod/findings/{id}/hide` and `/unhide` | `moderation.check_moderator`, then not the moderator's own (`own_content`), then `already_hidden` or `not_hidden`. Only a moderator learns from them whether the finding is hidden ([Moderation](moderation.md)) |

Every route first takes `Contributor`. A signed-out or banned viewer gets `unauthorised` for every action, someone who hasn't finished the welcome step `onboarding_required`, and someone in an age band below the minimum age setting `below_minimum_age` (`onboarding.check_contributor`). A few reasons are no route's error, because there is nothing to do: `already_answered`, `answer_withdrawn` (the viewer took their answer back), `highest_level`, `lowest_level` and `nothing_to_verify`. Whether someone may answer turns on their own answer alone, never on anyone else's. `person_actions` in the same file is moderation's, for `GET /mod/users/{handle}`.

`tests/findings/test_actions.py` holds every flag to its route for each kind of viewer, level and state.

### The page in the interface

The page is `FindingPanel.tsx`, at `/f/:id`. Its query keys are in `finding/keys.ts`, all under `findingKeys.detail(id)`, so a save anywhere that invalidates findings refreshes the page and all its parts. The finding is asked for again when the person comes back to the tab (`useFinding.ts`). A finding the server answers 404 for says the link may be mistyped or a moderator may have hidden it.

From the top, the page shows the head, an offer of the keeping to this viewer, "What would move it up", what was added since the last second look, suggested changes, the second look, suggested records when nothing is linked yet, evidence, answers, "Who helped", mentions, the timeline, the discussion, the finder's tools, share and download, and moderation's tools.

- **The head** (`FindingHead.tsx`) shows the tier as a badge with the report button beside it, the meter, the ladder's steps named beneath it with this finding's marked, a live region for a change of step or state, the state and its reason when the finding isn't open, the byline ([Findings](findings.md#keeping-and-suggestions-in-the-interface)), the class, the class others agree on once answers are visible and it differs, the period, the nearest place `GET /geo/point` names for the position the viewer is shown, and the grid reference. The distance to the place is given only for an exact position. A square is written spaced like a grid reference, "SU 10 69" (`whereRef` in `findings/square.ts`). Someone sent the square sees it with the level's `square_sentence`, and "Sign in" when they are signed out and the level's `exact_for` names `member`. Anyone else gets "See it as the finder did", which applies the finding's `view_state` (`seeAsFinderDid` in `mapView.ts`).
- **A change of step or state**, from any cause, is said in the head's live region in `/meta`'s words (`changeMessage` in `describe.ts`).
- **The map.** Opening the page selects the finding on the map, as a ring or as its square, and moves the map to it once per visit (`useFindingOnMap`). For an exact place it doesn't move when the point is on the uncovered part of the map at zoom 14 or closer (`inView`), or when part of its line or area is there and the map is at zoom 14 or closer or the shape is at least 80 px across (`partInView`). A square always moves the map. Otherwise it goes to zoom 16 or closer for an exact place, and 13.5 for a square (`goToFinding`).
- **Who helped** (`Credits` in `People.tsx`) gives one line per person with everything they did, in `/meta`'s `credit_kinds` words (`creditWords` in `describe.ts`). A stance and an outcome are said in `stances` and `outcomes` (`stanceWords`, `outcomeWords`) on an evidence item, in the timeline and in the form's choices. Against a server older than these, each is said by its code, spelt out.

### What the viewer may do, in the interface

`positionOf` in `describe.ts` turns `actions` into what the page offers. The client reads no role. `offered` treats `unauthorised` and `onboarding_required` as "once they sign in": the page offers the action, and pressing it asks for sign-in or the welcome step first (`useSignedInFirst` in `feedback.ts`). Answering and adding evidence are offered only on a finding that isn't withdrawn and that the server sent exactly, with `location.obscured` false. Editing, withdrawing, raising, lowering and verifying follow `allowed` alone. The finder's own words, such as "Your finding" and why there are no vote buttons, come from comparing handles.

`Tools.tsx` holds the finder's and keeper's controls: Edit, "Change the shape", "Hand it on", "Protect it", "Lower its protection" and Withdraw, each offered exactly as `actions` allows, under the level's `who_sees` sentence (`levelNow`). Lowering goes through `PUT /mod/findings/{public_id}/sensitivity` with a reason for the moderation log. When the server refuses an edit with `position_in_text`, the edit dialog says so beside each field it names, in words from `positionInText.ts`, and the first field named takes focus. Any other refusal is said under the form. The levels and their words are [Location sensitivity](sensitivity.md), and editing a finding is [Findings](findings.md). The same file gives everyone "Share and download": "Copy link", "Add to an investigation" on a finding that isn't withdrawn, and GeoJSON and CSV downloads.

`ReportSlot` in `Slots.tsx` places the report button beside the tier badge, on each comment and evidence item, and on a photo. A mention's card has its own (`MentionCard.tsx`). Nobody is offered it on their own work.

## What would move it up

`NextSteps.tsx` renders the assessment's `next_steps` in the server's words, under `To reach <next tier>:`. The steps and which are blind are [Confidence](confidence.md). The client restates no threshold of the ladder.

Each step gets the buttons `stepActions` in `describe.ts` works out for this viewer:

- A step `/meta`'s `vocab.next_steps` says a second look meets (`isAnswerStep`) offers "Give a second look" to someone who may answer, and "Copy a link to ask others" to the finder.
- Any other step offers "See it" or "See them" for the evidence it is waiting on (`pending_evidence`) to anyone but the finder, and, where evidence may be added, a form for each evidence kind the step's rule names. A step that names its missing strands offers only their kinds.
- A step the page's `/meta` doesn't name is one a deploy added after the page was opened. `useStepsMeta` in `FindingPanel.tsx` takes the step's rule from the page's newer copy of `/meta`, which [API](api.md#reading-meta) describes, and adds it to the page's own copy with `withLaterSteps` in `describe.ts`. When the newer copy doesn't name the step either, it asks for `/meta` once more. The whole of a finding's page reads the copy with those rules added, so the buttons come from that rule and the evidence kinds the page already knows. While that ask is out, a link from help wanted that names a step waits, for ten seconds at most, before it opens what the step offers. Until a copy names the step, and when none does, it is shown by its prompt, with no button.

A withdrawn finding says nothing more is asked for, a ruled-out one that nothing would move it up unless new evidence counts against the explanation, and one with no steps that nothing is waiting. Someone sent the square is told only people who see the exact place can help.

### The step link

`stepLink.ts` makes `/f/:id?step=<code>&strand=<strand>`, which help wanted links to. Once the finding and the session are known, the page finds the step among its own next steps, picks the button it would offer this viewer, preferring the strand's evidence form when a strand is named and never the share button, presses it once, and takes `step` and `strand` out of the address. A step met since the link was made opens nothing.

## Evidence

### Routes

| Route | Answer | Rate limit an hour | Refused with |
|---|---|---|---|
| `POST /findings/{public_id}/evidence` `EvidenceIn` | 201 `FindingDetail` | 120 (`evidence`) | 404 `finding_not_found`, 409 `finding_withdrawn`, 403 `location_hidden`, 422 `invalid_evidence`, 422 `position_in_text` on `body.url` |
| `DELETE /evidence/{evidence_id}` | 204 | 120 (`evidence`) | 404 `evidence_not_found`, 403 `evidence_forbidden` |
| `PUT /evidence/{evidence_id}/vote` `{value}` | `{evidence_id, value}` | 600 (`evidence_votes`) | 404 `evidence_not_found`, 409 `finding_withdrawn`, 403 `location_hidden`, 403 `vote_not_allowed` |
| `POST /evidence/{evidence_id}/verify` | `FindingDetail` | 120 (`evidence_verify`) | 404 `evidence_not_found`, 409 `finding_withdrawn`, 403 `verify_not_allowed`, 403 `location_hidden`, 422 `not_official` |

Each runs under the finding's row lock and reassesses the finding ([Confidence](confidence.md)). Adding, voting +1 or −1 and verifying make the person follow the finding.

### Adding

Evidence comes only from someone who sees the finding's exact position, on a finding that isn't withdrawn (`check_may_add_evidence`). `check_evidence_fields` refuses what a kind lacks or can't carry, with a message that says which, as `invalid_evidence`:

- Only a record link has a `relation`, and it must have one. A record link has no title. It points at a stored record by `record_id`, or at a record we don't store by `reference` and `url`, with an optional `source_key` ([Decision 0007](decisions/0007-the-record-index-stores-only-what-licences-allow.md)). An HER entry or a designation needs `record_id` or `reference`.
- Only the field kinds have an `outcome`: a site visit, ground photo, survey or excavation. A site visit, survey or excavation needs `occurred_on` and `outcome`. No date may be in the future.
- Only a LIDAR view has `view`, and it must.
- Only an aerial photo, historic map, ground photo or site visit carries `media_id`, which must name a photo the person uploaded. A ground photo needs one. An aerial photo needs a photo or a `url`.
- A historic map, document or publication needs a title, a link or a reference.

Evidence that points at a stored record also keeps the record's identifier, address and source, so it stays a working reference when an ingest deletes the record. A `url` that writes down a position is refused on a finding that isn't open (`check_text_for_level`). Adding a field or official kind records the activity `followup_logged`, and any other kind `evidence_added`, each with the item's id and kind. Field limits are in `EvidenceIn`: title and organisation 240 characters, note 5,000, url 2,000, reference 200.

### Votes, verification and removal

- **A vote** is +1 to endorse, −1 to dispute and 0 to take it back. The contributor and the finder may not vote on an item (`vote_not_allowed`). A vote stores the voter's role at the time ([Decision 0019](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)). A vote keeps counting through its voter's ban (Decision 0019). A step a vote causes names no item.
- **Verification** is a check by an archaeologist, a moderator or an admin (`VERIFIER_ROLES` in `services/confidence.py`) of an HER entry, a designation or a publication (`OFFICIAL_KINDS`), never by the finder or the item's contributor. Verifying an item again leaves its first verifier.
- **Removal** is the contributor's alone, and keeps the row marked deleted. `delete_evidence` doesn't check the finding's state, so removal is allowed on a withdrawn finding too. It reassesses the finding. A moderator hides someone else's item instead, with a reason in the moderation log ([Decision 0013](decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md)).

Standing evidence is what isn't deleted, hidden or by a banned account (`standing_evidence_clause`). Only standing evidence is shown, counted and downloaded. A banned person's comes back when the ban is lifted. A hidden item, or one by a banned account, is `evidence_not_found` to everyone but moderators. A removed one is `evidence_not_found` to everyone.

### An item as served

`EvidenceOut` gives each item its kind, stance, title, note, link, record, relation, photo, view, date, organisation, outcome, contributor, when it was added, its verifier unless banned, `vote_total`, `endorsements`, `disputes`, `standing`, `independent`, the viewer's own `my_vote`, and its `actions`. `vote_total` is the weighted sum of the votes the engine counts. `endorsements` and `disputes` say how many people voted each way, leaving out the contributor's and the finder's votes (`confidence.counted_votes`). A banned voter's vote still counts. For a viewer who doesn't see the exact position, `url`, `record_id`, `source_key`, `reference`, `media_id` and `view` are null, positions in the free text are hidden, and `redacted` is true ([Location sensitivity](sensitivity.md)). `media_id` is also null for a photo the viewer may not see (`may_see_media`).

### Evidence in the interface

`evidence/EvidenceSection.tsx` groups the items by kind in `/meta`'s order, with a kind this build doesn't know last. Each item (`EvidenceItem.tsx`) shows its title or reference, a stored record's name, type, source and summary, the date, organisation and outcome, a link through `safeHref`, its photo, its stance and relation, its note, who added it and when, the votes in words ("Endorsed by 2 people and disputed by 1."), whether it stands, and verification for the kinds `/meta`'s step rules verify (`needsVerifying`). Someone sent the square is told its link and references are hidden.

- **Voting.** Vote buttons follow the item's own `actions.vote`. Where it is refused, there are none, and on evidence the person added, or on evidence about their own finding, a line says others endorse or dispute it. The viewer's vote shows at once. The counts wait for the server, because the total is weighted.
- **Verify** follows the item's `actions.verify`, on an item not yet verified.
- **Adding.** "Add evidence" opens `KindChooser.tsx`, which lists each kind with what it is beside it, from `/meta`, opens in sight with focus on its heading, and closes on Cancel or Escape with focus back on the button. Each kind has its own form (`EvidenceForm.tsx`). What each asks for is in `evidenceForms.ts`, checked before sending. It follows `check_evidence_fields` but asks for more in places. The aerial-photo form demands a link and offers no upload, where the server takes a photo or a link. Only the ground-photo form uploads, though the server also takes a photo for a historic map or a site visit. An HER entry or a designation needs its reference typed and has no stance, where the server also takes a stored `record_id`. Before a site visit, survey or dig is logged, the form shows the nation's field-visit rules from `/meta`'s `notices.field_visit`, and for a 16 or 17 year old `notices.field_visit_16_17`. A ground photo is uploaded as soon as it is chosen ([Photos](#photos)), and the form waits for the upload before it sends. Linking a heritage record (`RecordLinkForm.tsx`) offers the server's suggestions with source and distance, a search of the record index, and a record from a source whose `access` isn't `bulk` by identifier and address alone.
- **At once, and taken back.** A new item shows as a stand-in at once. A refusal reopens the form as it was with the server's reason, beside the link field for `position_in_text`, and a toast. Votes and removal show at once and are put back with a toast when refused. Verify waits for the server.

The page's tests are `FindingPanel.test.tsx`, `describe.test.ts` and `evidenceForms.test.ts`. The backend's are `tests/findings/test_evidence.py` and `test_actions.py`.

## Comments and following

| Route | Answer | Rate limit an hour | Refused with |
|---|---|---|---|
| `GET /findings/{public_id}/comments` | `Page[CommentOut]`, oldest first | | 404 `finding_not_found` |
| `POST /findings/{public_id}/comments` `{body, parent_id}` | 201 `CommentOut` | 60 (`comments`) | 404 `finding_not_found`, 404 `comment_not_found` for a parent on another finding |
| `DELETE /comments/{comment_id}` | 204 | 60 (`comments`) | 404 `comment_not_found`, 403 `comment_forbidden` |
| `PUT /findings/{public_id}/follow` | `{following: true}` | 300 (`follows`) | 404 `finding_not_found` |
| `DELETE /findings/{public_id}/follow` | `{following: false}` | 300 (`follows`) | 404 `finding_not_found` |

Commenting is open to every contributor, whether or not they see the exact place, and on a withdrawn finding too. A body is 1 to 5,000 characters. A comment raises `comment_count`, makes its author follow the finding, and records `comment_added`. Removing one is its author's alone and keeps its place as a placeholder, so replies keep their thread. A moderator hides someone else's instead. A hidden or removed comment is served with no author or body and `deleted: true`, except that its author and moderators still get a hidden one, with `hidden: true`. Positions in a comment are hidden from a reader who doesn't see the finding exactly.

Following twice is harmless. Anyone who contributes to a finding follows it: evidence, a vote, a verification, a comment or a mention. What following brings is [Activity](activity.md).

`Discussion.tsx` lists the comments with their replies, "Show later comments" for the next page, "Reply" and "Remove" on the person's own, and Follow or Unfollow. A comment, a removal and a follow show at once and are put back with a toast when refused. A comment a moderator hid is shown to its author and to moderators with a line saying so.

## Mentions

A mention says where a finding was talked about: a video, article, podcast, paper, broadcast or social post. A mention isn't evidence: nothing in `services/mentions.py` touches the confidence engine, and a mention never moves a tier, state or score.

| Route | Answer | Rate limit an hour | Refused with |
|---|---|---|---|
| `POST /mentions/preview` `{url}` | `MentionPreview` | 20 per contributor (`mention-previews`) | 422 `invalid_address` |
| `GET /findings/{public_id}/mentions` | `Page[MentionOut]`, newest first | | 404 `finding_not_found` |
| `POST /findings/{public_id}/mentions` `{url, kind, start_seconds, note}` | 201 `MentionOut` | 30 per contributor (`mentions`) | 404 `finding_not_found`, 409 `finding_withdrawn`, 422 `invalid_address`, 422 `position_in_text` on `body.url`, 409 `mention_exists` with `mention_id`, 409 `mention_hidden` |
| `DELETE /mentions/{mention_id}` | 204 | 30 per contributor (`mentions`) | 404 `mention_not_found`, 403 `mention_forbidden` |
| `GET /mentions/recent` | `Page[RecentMention]`, newest first | | |

Both rate limits are taken after the contributor check, so a refused 401 or 403 spends nothing. The preview and the add end the request's transaction before fetching. The add then reads the finding again and checks once more that it is open and visible, and checks the level again against the address.

### Canonical addresses

`unfurl.canonical` reduces every address to one form, or refuses it with `invalid_address`:

- Every way of writing a YouTube link, from any of its hosts, becomes `https://www.youtube.com/watch?v=<id>`, with the start time in `start_seconds`. A YouTube attribution or oEmbed wrapper is unwrapped.
- A Vimeo link becomes `https://vimeo.com/<id>`, keeping an unlisted video's hash.
- A DOI in any form becomes its lower-case `https://doi.org/` address, without query, fragment or trailing slash.
- Anything else keeps its path and query, with a lower-case host, no fragment, no tracking parameters, the query sorted and unreserved characters unescaped.
- An address over 2,000 characters, with a user name or password, with a scheme other than http or https, or holding a format character such as a bidi override or a zero-width character, is refused.

The address also gives the kind it looks like: a video for YouTube and Vimeo, a paper for a DOI, a podcast, broadcast or social post for hosts known to be one, and an article otherwise. The member may choose another. A start time beyond 12 hours (`MAX_START_SECONDS`) is refused.

A finding holds at most one mention per `match_key`: the canonical address less `http` or `https`, a leading `www.` and a trailing slash. For a YouTube or Vimeo video or a DOI it is the canonical address itself. A partial unique index enforces it over mentions that aren't removed, or are hidden (`MENTION_HOLDS_ADDRESS`).

### Previews

`unfurl.unfurl` fetches the title, author, thumbnail and date without keys: YouTube's and Vimeo's oEmbed, doi.org content negotiation for CSL JSON, and a page's Open Graph tags or its `<title>`. Text from a fetch loses control and format characters, has its whitespace collapsed and is cut to 300 characters for a title and 200 for an author. A thumbnail is kept only on https from YouTube's and Vimeo's image hosts. A page's own image is never kept.

Results are cached in the process by canonical address, 512 at most: a success or a refusal for an hour, a failure for five minutes. Fetches the cache can't answer spend one budget for the process, 600 an hour (`mention-fetches-all`). When it is used up the address is left unfetched as a failure, and that isn't cached. A preview says `ok`, `refused` or `failed`, and a mention whose fetch failed or was refused is saved with its address alone. Anything that breaks the reader is a failed fetch, never an error.

### The safe fetch

Every fetch of an address a member or a feed chose goes through `safe_fetch.fetch`:

- http and https only, on ports 80 and 443, with no user name or password.
- The host is resolved once, in a pool of four workers given up on after 5 seconds. Names such as `localhost` and `*.internal` are refused without asking DNS. The fetch is refused if any address resolved isn't global, or is multicast, a cloud metadata address, or carries a refused IPv4 address inside IPv6. An IPv4 address written as one number, in octal or in hex is refused.
- The connection goes to the checked address, with the name as `Host` and the TLS server name, and `Connection: close`.
- Redirects are followed by hand, each through the same checks: 3 by default, 4 for a DOI.
- The content type must be one the caller asked for. Only gzip is accepted, and the body is capped after decompression: 256 KB for JSON, 512 KB for CSL and HTML, where HTML is cut at the cap and kept.
- Each connect and read has 5 seconds, and the whole fetch a 10 second deadline that bounds every socket operation, headers included.
- A page is read in the charset its server names only when that is in `TEXT_CHARSETS`, and as UTF-8 otherwise.
- The client has eight connections of its own, and sends `Settings.outbound_user_agent` as its `User-Agent`: `FIELDCLUB_USER_AGENT` when set, and otherwise `OpenAntiquity/<version>` with `FIELDCLUB_CONTACT` when that is set ([Layout and conventions](layout-and-conventions.md)).

A refusal raises `FetchRefusedError`, and anything else that goes wrong `FetchFailedError`.

### Counts, events and who sees one

Adding a mention raises `mention_count`, makes its adder follow the finding, and records `mention_added`, which tells the finding's followers except whoever added it. The channel scan in `jobs/channels.py` adds mentions with no adder and `auto_detected` set, telling every follower, and adds none to a hidden or withdrawn finding ([Ingest](ingest.md)).

Only the person who added a mention removes it. The row stays marked deleted, leaves every list and the count, and blocks nothing, so anyone may add that address again. A moderator hides someone else's through `/mod/mentions/{id}/hide` ([Moderation](moderation.md)). A hidden mention leaves the count and the lists for everyone but moderators and its adder, and holds its address on the finding while it stays hidden, even once its adder removes it, so neither a member nor the scan can add it again (`mention_hidden`).

`MentionOut` hides positions in the title, author and note from a reader who doesn't see the finding exactly. That reader gets a video's or DOI's address rebuilt from its identifier, unless the identifier itself looks like a position, and no address for anything else (`sensitivity.visible_url`). The thumbnail goes only with an address. `GET /mentions/recent` lists mentions on findings the viewer may list, leaving out withdrawn findings, with each finding's position from `location_out` as the viewer may see it.

### Mentions in the interface

`features/mentions/` keeps its query keys in `keys.ts`: a finding's mentions under `findingKeys.detail(id)`, so whatever refreshes the page refreshes them, and the recent feed under `["mentions", "recent"]`. Both lists take 20 a page and are asked for once more after a failure that may pass, and not after a refusal.

- **The list** (`MentionsSection.tsx`, `MentionCard.tsx`) shows each mention with its title linked in a new tab without a referrer, a YouTube or Vimeo video at its start time (`mentionHref` in `describe.ts`, which links only http and https), its kind in `/meta`'s words, its author, date and start, its note, and who added it or that the channel scan found it. A picture is shown only from https, without a referrer, and a pictogram for the kind stands in for none or one that fails to load. A mention whose `canonical_url` is null shows its title with a line saying its address goes only to people who see the exact place.
- **Adding** (`AddMention.tsx`) is offered on a finding that isn't withdrawn where comments are allowed, after sign-in. It looks the address up with `POST /mentions/preview` and shows what was found, then offers the kind, the start time and a note. A preview that was refused or failed, or a lookup that failed for any reason but the address, still lets it be saved by its address alone, and says so. Changing the address after a lookup drops the kind and start time it found. A new mention shows at once and is taken back with a toast, the form kept, when refused, and a new try takes the last failure's toast away. Once saved it takes focus and a status line says it was added. `invalid_address`, `mention_exists`, `mention_hidden` and `position_in_text` are said beside the address (`mentionFailure`).
- **Removing** is offered to the adder, matched by handle, on a button named for the mention. Focus then goes to the next mention, the one before, or "Add a mention".
- **Recent mentions** (`RecentMentionsPanel.tsx`) is `/mentions`, in the Activity mode. Each mention shows its finding as the viewer may see it: an obscured one by its square, selected on the map as that square. The activity feed links to it as "Recent mentions", and a finding's mentions as "Recent mentions everywhere".

The backend's tests are in `tests/mentions/`, with `test_safe_fetch.py`, `test_unfurl.py`, `test_canonical.py` and `test_fetch_costs.py` replaying recorded fixtures from `tests/mentions/data/`. The interface's are beside the components.

## Photos

### Uploading

`POST /media` takes the image itself as the request body, not a form, at most 15 MB (`MAX_UPLOAD_BYTES`). A `Content-Length` over that is refused unread with 413 `image_too_large`, and the body is counted as it streams (`upload_body`). Uploads are limited to 30 an hour (`media_upload`). `services/media.clean_image` is the only way a person's bytes reach storage:

- Pillow must read it as a JPEG, PNG or WebP still image, fully decoded. An animation is `unsupported_image` (415), and anything else, SVG and HEIC included, `not_an_image` (422) or `unsupported_image`.
- At most 50 million pixels (`MAX_PIXELS`). A picture over 4,096 by 4,096 needs at least 0.005 bytes of file a pixel, one byte for every 200 (`MIN_BYTES_PER_PIXEL`). Either is `image_too_many_pixels` (413).
- A multi-picture JPEG is read as its first picture. A JPEG is decoded at a half, a quarter or an eighth of its size where that leaves at least 3,072 pixels across (`JPEG_DRAFT_SIDE`).
- One upload is decoded at a time in the process (`DECODE_SLOTS`). One that waits more than 30 seconds is `uploads_busy` (503).
- The pixels are scaled to at most 4,096 pixels on the longer side, turned the way the EXIF orientation says, copied into a new image and saved as a JPEG at quality 85, or a PNG when it has transparency. No EXIF, GPS, XMP, ICC profile or text survives ([Decision 0005](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)).
- An upload whose cleaned bytes match a refused or hidden photo by SHA-256 is `media_blocked`.

The file is stored under a random 128-bit key in the `media` namespace. No response contains the key. The answer, `MediaOut`, gives the id, `url`, type, size and whether it is approved, refused or hidden. `url` is `/api/v1/media/{id}`.

### Who sees a photo

`may_see_media` decides lists. A refused photo is seen by nobody, a hidden one by moderators and its uploader. Before approval a photo goes only to its uploader and to `MEDIA_APPROVER_ROLES`: trusted members, archaeologists, moderators and admins ([Decision 0009](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)). `GET /media/{id}` adds, through `may_fetch_media`: the uploader's account isn't deleted, and for anyone but the uploader and moderators, the uploader isn't banned and every finding the photo is attached to is one the viewer sees exactly, with neither the evidence nor the finding hidden. Anything refused is the same 404, `media_not_found`, as an id never used.

A photo is served as `image/jpeg` or `image/png` with `X-Content-Type-Options: nosniff`, `Content-Security-Policy: default-src 'none'; sandbox`, `Cross-Origin-Resource-Policy: same-origin` and an inline disposition named `openantiquity-photo-<id>`. It is always sent `private, no-cache`, varying by cookie, approved or not.

### Approval

`GET /mod/media` lists photos waiting for approval to `MEDIA_APPROVER_ROLES`, oldest first, leaving out the approver's own and banned uploaders', each with its uploader and the public ids of the findings it is on that aren't hidden. `POST /mod/media/{id}/approve` and `.../reject` `{reason}` decide one, 600 an hour (`media_decisions`), and nobody decides on their own upload. Both are logged ([Moderation](moderation.md)). Refusing deletes the file once the refusal has committed. An approved photo is hidden, not refused. Deleting an account deletes its photos and files, keeping the rows of refused and hidden ones to block the image (`forget_account`).

### Storage

`storage.py` gives every namespace one `Storage`: files under `var/<namespace>/` locally, written atomically, or objects in a bucket with the S3 interface when `FIELDCLUB_STORAGE_BACKEND` is `s3`, under `FIELDCLUB_S3_PREFIX` and in `FIELDCLUB_S3_BUCKET` or the bucket `FIELDCLUB_S3_NAMESPACE_BUCKETS` names for the namespace. Keys are relative paths of plain segments, at most 512 characters (`check_key`). The tile caches use it too ([Terrain](terrain.md)). Hosting is [infra/README.md](../../infra/README.md).

### Photos in the interface

`photos/PhotoUpload.tsx` checks the type and size first (`photoProblem`), then sends the file to `POST /media` at once through `apiUpload` in `api/client.ts`, which uses `XMLHttpRequest` to report progress. It shows how far the upload has got and a Stop button, then the photo with the sentence that it waits for approval and who sees it meanwhile (`waiting.ts`). A refusal is said by its code (`uploadWords.ts`), and "Try again" is offered for `uploads_busy`, `rate_limited`, a dropped connection and a server error. File names are isolated with `<bdi>`.

A photo is shown only from the address the API gives: `MediaOut.url`, a report's `photo_url`, or `/media/{id}` for evidence, which carries only the id (`photoAddress`). When a ground photo item has no id, or the image doesn't load, a placeholder says it can't be shown, without guessing why. The uploader's own waiting photos are remembered in memory for the page (`useWaitingPhotos`), and forgotten when the person changes, so their evidence can say it is still waiting. The approval queue, `PhotoQueue.tsx` in moderation's panel, shows each photo with its uploader, size and findings, with Approve, or Refuse with a reason.

The backend's tests are `tests/media/` and `tests/test_storage.py`.

## The follow-up timeline

`finding/timeline/FollowUpTimeline.tsx` is a second view of the finding's evidence and its steps on the ladder, not a store of its own.

- **Entries** are the evidence items whose kind `/meta` gives a `follow_up` of `field` or `official`: the kinds the server logs as `followup_logged` (`services/meta.follow_up`). They are in date order by `occurred_on`, or the day they were added when they have none (`timelineEntries`). Each shows its date, kind, title or reference, who did it and who logged it, its outcome, verification or stance, its note, and its link through `safeHref`, named for its kind and date.
- **Changes to the shape** are listed among them by their day ([Findings](findings.md#second-looks-and-the-ground-they-cover)).
- **Steps on the ladder** are the finding's own `steps` (`ladderSteps` in `followUps.ts`), so the timeline asks for nothing more. A step whose `evidence_id` names an entry is shown on that entry, up or down. Every other step is an entry of its own by its date: one that names no item, because a second look, a vote, a change of class or shape, moderation, creation or withdrawal caused it, and one whose item isn't an entry, because it is desk evidence or was hidden or deleted. A step whose item is desk evidence still on the page says which kind it was. Any other says why it happened in `/meta`'s `step_causes` words (`causeWords`), or nothing when its cause is null or has no words there. A step this build can't place on the ladder says "moved to".

On one day a follow-up comes before a change of shape, and both before a step. "Add to the timeline" is offered where evidence may be added. It opens `KindChooser.tsx` with the follow-up kinds, then the evidence section's own form for the one chosen, so a visit gets the field-visit rules first.

Every date on the page is written by `formatDate` in `describe.ts`, as the day in Britain. The rule for dates across the interface is [The interface](interface.md)'s.

## Downloads

| Route | Answer | Rate limit an hour |
|---|---|---|
| `GET /findings/{public_id}/export?format=geojson\|csv` | One finding, named `openantiquity-finding-<id>.<format>` | 60, shared (`findings_export`) |
| `GET /findings/export?format=…&limit=&cursor=` and the list filters | Up to 5,000 findings (`MAX_EXPORT`), 1,000 by default, with the next cursor in `X-Next-Cursor` | 60, shared (`findings_export`) |

`services/exports.export_rows` makes one row per finding with the columns a Historic Environment Record imports: `name`, `grid_reference`, `easting`, `northing`, `grid`, `monument_type`, `period`, `description`, `evidence_summary`, `compiler`, `date`, `licence`, `openantiquity_id`, `url`, `tier`, `position_precision_m`, `shape_kind` and `shape_length_m`. `evidence_summary` counts the standing items by kind, with their titles. `monument_type` is the class's FISH term, and `position_precision_m` is 10, or 1,000 for a square. CSV cells a spreadsheet would run as formulas are escaped with a leading `'`. GeoJSON gives the point as the geometry, the columns as properties with `obscured`, and an exact shape as `outline`. Which position and shape a download carries, and the free text in it, is [Location sensitivity](sensitivity.md). `tests/findings/test_lists_and_exports.py` covers both formats.

## Constraints

- Evidence, votes and answers need the exact place. Comments don't.
- A finding's page carries all its standing evidence, unpaged.
- A finding's page lists at most 100 steps on the ladder, the newest.
- A mention's preview is cached in one process, so another machine fetches the address again. The fetch budget of 600 an hour is for each process.
- One photo is decoded at a time in each process. A photo over 15 MB or 50 million pixels is refused. Any format but JPEG, PNG and WebP, HEIC included, is refused.
- A download holds at most 5,000 findings.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| What the viewer may do | `backend/src/fieldclub/services/actions.py`, `frontend/src/features/finding/describe.ts` |
| The page | `backend/src/fieldclub/services/findings.py` (`finding_view`), `schemas/findings.py`, `frontend/src/features/finding/FindingPanel.tsx`, `FindingHead.tsx`, `mapView.ts` |
| Next steps and the step link | `frontend/src/features/finding/NextSteps.tsx`, `stepLink.ts` |
| Evidence, votes and verification | `backend/src/fieldclub/api/evidence.py`, `services/findings.py`, `frontend/src/features/finding/evidence/`, `evidenceForms.ts` |
| Comments and following | `backend/src/fieldclub/api/comments.py`, `frontend/src/features/finding/Discussion.tsx` |
| Mentions, previews and the safe fetch | `backend/src/fieldclub/api/mentions.py`, `services/mentions.py`, `services/unfurl.py`, `safe_fetch.py`, `frontend/src/features/mentions/` |
| Photos and storage | `backend/src/fieldclub/api/media.py`, `services/media.py`, `storage.py`, `frontend/src/features/photos/` |
| The follow-up timeline and the steps on the ladder | `backend/src/fieldclub/services/findings.py` (`ladder_steps`), `frontend/src/features/finding/timeline/` |
| Downloads | `backend/src/fieldclub/services/exports.py`, the export routes in `api/findings.py`, `frontend/src/features/finding/Tools.tsx` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| Words for a record link's relations | `RELATION_WORDS` in `RecordLinkForm.tsx` is the interface's own, and no route gives it | [Interface leftovers](../plans/interface-leftovers.md) |
| What each evidence form asks for | `evidenceForms.ts` asks for more than `check_evidence_fields` requires, and `/meta` doesn't describe the fields | [Interface leftovers](../plans/interface-leftovers.md) |
| An aerial photo's upload | The aerial-photo form demands a link and offers no upload, though the server takes either | [Interface leftovers](../plans/interface-leftovers.md) |
| Removing evidence on a withdrawn finding | `delete_evidence` allows it and the interface offers Remove, while adding, voting and verifying are refused there | [Interface leftovers](../plans/interface-leftovers.md) |

## Decisions behind this

- [Decision 0005 — Sensitive findings are generalised by viewer](decisions/0005-sensitive-findings-are-generalised-by-viewer.md)
- [Decision 0007 — The record index stores only what licences allow](decisions/0007-the-record-index-stores-only-what-licences-allow.md)
- [Decision 0009 — Contributors are 16 or over and there is no private messaging](decisions/0009-contributors-are-16-or-over-and-there-is-no-private-messaging.md)
- [Decision 0010 — People who answered are named only to those who may see answers](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)
- [Decision 0013 — Moderators hide what others posted and every moderation route needs the welcome step](decisions/0013-moderators-hide-what-others-posted-and-every-moderation-route-needs-the-welcome-step.md)
- [Decision 0019 — Answers and votes keep the weight they were given with](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)
- [Decision 0057 — Every photo is drawn again into a new file, one at a time in a process](decisions/0057-every-photo-is-drawn-again-into-a-new-file-one-at-a-time-in-a-process.md) (Proposed)
- [Decision 0058 — A finding seen only as its square isn't placed more closely through its records, its title or a distance](decisions/0058-a-finding-seen-only-as-its-square-isn-t-placed-more-closely-through-its-records-its-title-or-a-distance.md) (Proposed)
- [Decision 0060 — A mention keeps a thumbnail only from YouTube's and Vimeo's image hosts](decisions/0060-a-mention-keeps-a-thumbnail-only-from-youtube-s-and-vimeo-s-image-hosts.md) (Proposed)
- [Decision 0062 — A fetch of an address a member chose uses a client of its own and holds no database connection](decisions/0062-a-fetch-of-an-address-a-member-chose-uses-a-client-of-its-own-and-holds-no-database-connection.md) (Proposed)
