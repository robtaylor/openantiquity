# Confidence and second looks

*Reference: the current design as it stands in the code. The why lives in the decision records linked from each section; the not-yet-built work is under [Implementation status](#implementation-status). Present tense means "true today". If a claim here is stale, the code moved and this doc didn't.*

The confidence ladder says how far a finding has been checked: a tier, a state, a 0 to 100 score and the next steps that would move it up ([Decision 0003](decisions/0003-confidence-ladder.md)). Second looks are the blind answers to "can you see a feature there?" that feed it ([Decision 0008](decisions/0008-second-looks-are-blind.md)), given on a finding's page or in the queue at `/review`, and help wanted at `/help` offers every other open step as a task. The backend's code is `services/confidence.py` (the engine), `services/reputation.py` (points), `services/review.py` (answers, the queue and the tasks), `api/observations.py` and `api/review.py`, with the vocabularies in `vocab.py` and the ladder's numbers served by `services/meta.py`. The interface's is `src/features/review/`, `src/features/help/`, `src/features/finding/secondLook/` and the ladder section of `src/features/guide/`. Evidence, votes and the rest of a finding's page are in [Evidence and discussion](evidence-and-discussion.md), the ground a second look covers in [Findings](findings.md#second-looks-and-the-ground-they-cover), roles, bans and the trusted list in [Moderation](moderation.md), and the `/meta` document as a whole in [API](api.md).

## The engine

`services/confidence.py` exposes one pure function, `assess(inputs, thresholds=THRESHOLDS) -> Assessment`. It reads nothing from the database and imports nothing from FastAPI or SQLAlchemy. Its inputs are a `FindingInputs`: the finder's id and role, the finder's feature class, the stored state, every `ObservationInput`, every `EvidenceInput` with its `VoteInput`s, and `added_since_looked_m`. The caller passes every observation and every evidence item, the finder's and deleted ones included, and the engine decides what counts. Stored strings are turned into their enums on the way in, so a bad value fails loudly. Inputs that break an assumption raise `InvalidInputsError` (`invalid_confidence_inputs`): two observations by one person, a vote that isn't +1 or −1, two votes by one person on one item, a repeated evidence id, a verifier given without the verifier's role or a role without a verifier, or a negative added length.

Every number the rules use is a field of the frozen `Thresholds` dataclass, and `THRESHOLDS` is the one instance. Its `__post_init__` asserts that `seen_ratio`, `class_agreement` and the two disputed ratios lie between 0 and 1, that the disputed band isn't empty, that `ruled_out_ratio` is at or below it, and that the three counts are at least 1. Role weights are in `vocab.ROLES`.

| Field | Value | Used by |
|---|---|---|
| `seen_weight`, `seen_observers`, `seen_ratio` | 2.0, 2, 2/3 | Seen |
| `corroborating_strands`, `class_agreement`, `class_support`, `class_people` | 2, 2/3, 2.0, 2 | Corroborated |
| `check_weight`, `check_margin` | 2.0, 2.0 | Clearing a check |
| `probable_seen_without_reviewer` | 7.0 | Probable without a reviewer ([Decision 0008](decisions/0008-second-looks-are-blind.md)) |
| `endorsement_weight`, `known_weight` | 1.0, 2.0 | Endorsement, `known` |
| `disputed_weight`, `disputed_ratio_low`, `disputed_ratio_high` | 2.0, 0.33, 2/3 | `disputed` |
| `ruled_out_unseen`, `ruled_out_ratio`, `ruled_out_explanation` | 3.0, 0.33, 3.0 | `ruled_out` |

Comparisons allow for rounding with `_EPS = 1e-9`. Every two-thirds figure is exactly `2 / 3`.

## Weights

A person's weight is set by their role (`vocab.ROLES`, read through `role_weight`):

| Role | Label | Weight |
|---|---|---|
| `member` | Member | 1.0 |
| `trusted` | Trusted member | 1.5 |
| `expert` | Archaeologist | 3.0 |
| `moderator` | Moderator | 1.5 |
| `admin` | Admin | 1.5 |

Moderators and admins weigh as trusted members. `TRUSTED_ROLES` is trusted, expert, moderator and admin, and `REVIEWER_ROLES`, whose yes counts as an experienced review for Probable, is the same set. `VERIFIER_ROLES`, who may verify an official item, is expert, moderator and admin. Every contributor is a signed-in account, so there is no weight for anonymous input.

What weight each input carries depends on what it is ([Decision 0019](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)). `findings.gather_inputs` builds the inputs:

- **An answer** is weighed by `observations.role_at_answer`, the role its giver had when they gave it. **A vote** is weighed by `evidence_votes.role_at_vote`, set when it is cast or changed. Both keep counting through a ban.
- **The finder's feature class** and **each evidence item** are weighed by the person's role today. Evidence that is deleted, hidden by a moderator, or added by a banned account is passed to the engine as deleted (`findings.standing_evidence_clause`), so a banned person's evidence stops counting while the ban lasts. A banned verifier's verification stops counting too.
- **The finder's own answer** is ignored for everything. Their class counts once, through the finding's feature class.

## Quantities

The engine works out these from the inputs, leaving out the finder's own answer and every deleted item:

- **Seeing it.** Only a "yes" with no explanation counts as seeing it. `seen` is the summed weight of those answers, `observers` the number of them, and `unseen` the summed weight of "no" answers. "Not sure" counts towards neither. `seen_ratio = seen / (seen + unseen)` when that is positive, otherwise none. `reviewers` are the people who saw it with a role in `REVIEWER_ROLES`.
- **Explanations.** Each answer that gives an explanation (`modern`, `natural`, `artefact`) adds its weight to that explanation, whatever its `visible`. A "yes" with an explanation counts only this way.
- **Class support.** Weight per feature class, summed over the finder's class and the class of each answer that counts as seeing it. `unknown` is ignored. `class_agreement` is the top class's share of the total. The leader is the top class when there is no tie. It becomes `community_class` when agreement is at least 2/3 and total support at least 2.0.
- **Checks.** `not_modern`, `not_natural` and `not_artefact` each pair with an explanation (`vocab.CHECK_EXPLANATIONS`). A check is cleared when the weight of answers that count as seeing it and assert it is at least 2.0 and more than twice the weight given to the matching explanation.
- **Votes.** Votes by an item's own contributor and by the finder are ignored (`counted_votes`). An item's `vote_total` is the sum of weight × value of the rest. It's **standing** when that total isn't negative. It's **endorsed** when the +1 votes weigh at least 1.0 (`endorsement_weight`). A finding's page gives each item its total and how many people endorsed and disputed it, counted the same way, banned voters included.
- **Independence.** An item is independent when someone other than the finder added it, or when it is endorsed.
- **Direction.** A field item points the way its `outcome` says: `supports`, `contradicts`, or `inconclusive`, which is neutral. Without an outcome, and for every other kind, its `stance` decides.
- **Strands.** Each evidence kind belongs to one strand (`vocab.EVIDENCE_KINDS`, `strand_for`):

  | Strand | Kinds | Group |
  |---|---|---|
  | `lidar` | `lidar_view` | desk |
  | `aerial` | `aerial` | desk |
  | `historic_map` | `historic_map` | desk |
  | `records` | `record_link` with relation `related` or `part_of` | desk |
  | `literature` | `document` | desk |
  | `ground` | `photo`, `field_visit` | field |
  | `survey` | `geophysics`, `excavation` | field |
  | `official` | `her_record`, `designation`, `publication` | official |

  A `record_link` with relation `same_as` has no strand: it says the finding is the record. `DESK_STRANDS` are the first five. A strand is **supporting** when it has a standing, independent item pointing `supports`, and **contradicting** likewise with `contradicts`, counted over every strand.
- **On the ground.** Only standing, independent field items count. `ground_supports` is true when one has outcome `supports`, and `ground_contradicts` when one has outcome `contradicts`.
- **Known.** A standing `same_as` record link whose contributor's weight plus its endorsement weight reaches 2.0 (`known_weight`) matches a record.

## Tiers

A tier is the highest whose own rule is met (`assess`, `vocab.TIERS`). The desk tiers build on each other. The top two don't need them.

| Tier | Label | Base score | Requires |
|---|---|---|---|
| `spotted` | Spotted | 10 | Nothing. Every finding starts here |
| `seen` | Seen by others | 30 | `seen >= 2.0`, `observers >= 2` and `seen_ratio >= 2/3` |
| `corroborated` | Corroborated | 50 | Seen, two supporting desk strands, and a `community_class` named by at least two people |
| `probable` | Probable | 70 | Corroborated, all three checks cleared, and a yes from a reviewer or `seen >= 7.0` |
| `ground_checked` | Checked on the ground | 85 | A standing field item with outcome `supports` that is endorsed, or that someone other than the finder with a role in `TRUSTED_ROLES` added |
| `confirmed` | On record | 100 | A standing official item pointing `supports`, verified by someone in `VERIFIER_ROLES` who is neither the finder nor its contributor |

`Assessment.satisfied` holds every tier whose own rule is met, so a finding on record can also be Seen. Reputation pays from it.

## States

A finding's state is separate from its tier (`vocab.STATES`).

| State | Label | When |
|---|---|---|
| `open` | Open | Nothing below holds |
| `known` | Matches a known record | A record link matches a record (see Quantities) |
| `disputed` | Disputed | `seen` and `unseen` both at least 2.0 with `0.33 < seen_ratio < 2/3`; or at least one contradicting strand and no fewer contradicting than supporting strands; or `ground_supports` and `ground_contradicts` together |
| `ruled_out` | Explained | A ruled-out rule holds and the tier is below `ground_checked` |
| `withdrawn` | Withdrawn | The finder withdrew it |

The ruled-out rules, each with its `state_reason` (`_ruled_out_reason`):

1. `ground_check`: `ground_contradicts` without `ground_supports`.
2. The explanation itself (`modern`, `natural` or `artefact`): one explanation weighs at least 3.0 and more than `seen`. When several do, the heaviest.
3. `not_visible`: `unseen >= 3.0` and `seen_ratio <= 0.33`.

When several hold, the reason is the first in that order.

A finding is `known` from one record link whose contributor's weight plus its endorsement weight reaches 2.0, and the link needn't be independent of the finder (`_evidence_status`, `matches_record`). The finder's own votes don't count towards it, but an archaeologist finder weighs 3.0, so their own `same_as` link makes their finding `known` with nobody else's input, and pays them the `known_record` point. A member, trusted, moderator or admin finder can't do this alone.

Precedence is withdrawn, ruled out, disputed, known, open. A ruled-out rule that holds at `ground_checked` or above makes the finding `disputed`, with that rule's reason. `withdrawn` is the one state the engine is told, through `FindingInputs.state`. Every other state passed in is worked out afresh. A known finding that is later disputed shows as disputed, and `Assessment.known` still says it matches.

## Score and next steps

`score` is the 0 to 100 number for the meter, stored as `findings.confidence`. It is the tier's base plus the gap to the next tier's base times the share of the next tier's requirements met, rounded down. The requirements are: for Seen, the weight, the observer count and the ratio; for Corroborated, each of the two strands and the class agreement; for Probable, each check and the review; for the top two, their one item each. At On record the score is 100. A ruled-out finding scores 0, and a withdrawn one its tier's base.

`next_steps` lists the unmet requirements of the next tier, each a `NextStep` with a `code`, an English `prompt` and the numbers a person needs. A ruled-out or withdrawn finding has none (`CLOSED_STATES`). A finding on record has no tier step, but can still be asked for `look_at_new_part`.

| Code | Offered when the next tier is | Fields |
|---|---|---|
| `need_observers` | Seen. One step for all three requirements | `people`: the fewest extra members of weight 1.0 that meet them |
| `need_strand` | Corroborated | `strands_needed`, `missing_strands` (desk strands not yet supporting), `pending_evidence` (desk items that would count once endorsed) |
| `need_class_agreement` | Corroborated | `people` |
| `need_check` | Probable, one per uncleared check | `people`, `check` |
| `need_trusted_review` | Probable | `people: 1`, `weight_needed` (7.0 − `seen`) |
| `need_ground` | Checked on the ground | `people: 1`, `pending_evidence` |
| `need_official` | On record | `people: 1`, `pending_evidence` |
| `look_at_new_part` | Any, after the others | `people: 1`. Added when `added_since_looked_m` is over `NEW_PART_LOOK_M` (200 m) and the state isn't closed. It is no tier's requirement and moves neither tier nor score ([Findings](findings.md#second-looks-and-the-ground-they-cover)) |

The prompt changes when evidence is waiting: "A site report that supports it needs someone else to endorse it", or "An archaeologist or a moderator needs to verify the official record linked to it".

`STEP_RULES` says what meets each step. A `StepRule` has `met_by` (`second_look` or `evidence`) and, for evidence, the kinds that count, the relations a `record_link` needs, the outcome or stance the item must point, whether it needs an endorsement (`not_needed`, `if_added_by_finder`, `unless_added_by_trusted_other`) and whether it needs a verification. `StepRule.counts` says whether one item meets the step. `SECOND_LOOK_CODES` are `need_observers`, `need_class_agreement`, `need_check`, `need_trusted_review` and `look_at_new_part`, and `findings.ANSWER_CODES` is that set. `/meta` serves the rules as `vocab.next_steps`, each with the label and description from `vocab.NEXT_STEPS` ("Second looks", "Another kind of evidence", "Look on the ground" and so on).

## Storing an assessment

`findings.reassess` runs the engine after every change to a finding's answers, evidence, votes or verifications, after a change of shape, on withdrawal, and when a moderator changes the standing of someone the finding's own rules bear on. It holds the finding's row lock. It writes `tier`, `state`, `state_reason`, `confidence`, `community_class`, `assessment` (the JSON of `Assessment.to_json()`), `open_steps` (the step codes), `answers_to_next`, `observation_count`, `evidence_count` and, when the tier moved, `tier_changed_at` ([Data model](data-model.md)). When the tier changes it records `tier_changed` with `from`, `to` and the `cause` its caller names, and `evidence_id` when an item's adding, removal or verification caused it. When the state changes it records `state_changed` with `from`, `to` and `reason` ([Activity](activity.md)). Then it writes the reputation awards.

`answers_to_next` is how many more members' answers would move the finding up, for the queue's order. It is set only when there is at least one open step besides `look_at_new_part` and every such step is met by a second look. It is the largest number any one step needs, with a trusted review counting as `ceil(weight_needed)` members, capped at 32767 (`ANSWERS_TO_NEXT_MAX`). Otherwise it is null.

The stored JSON carries `version: 1` (`ASSESSMENT_VERSION`). `load_assessment` reads it back and returns None for the empty default or another version. A stored step whose code this version has no name for is left out ([Decision 0033](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)), and a class it has no name for reads as `unknown`, except in `class_support`, where it is left out ([Decision 0035](decisions/0035-a-version-reads-a-stored-class-it-has-no-name-for-as-not-sure.md)). `Assessment.credits` lists who did what for the page, one `Credit` per person and kind: `spotted`, `saw_it`, `could_not_see`, `unsure`, `explained`, `added_evidence`, `endorsed`, `verified`.

## Reputation

`reputation.awards(old, new)` is pure and compares the stored assessment with the new one. `record_awards` writes each award as a `reputation_events` row and adds it to `users.reputation`. The table is unique on user, finding and reason, and an award already held is skipped, so each is paid once however often a finding drops and climbs back. There are no penalties.

| Award | Points | Paid to | Reason |
|---|---|---|---|
| The finding newly meets Seen, Corroborated, Probable, Checked on the ground, On record | 2, 5, 10, 20, 30 | The finder | `tier_<tier>` |
| The finding newly meets Corroborated, for each answer that counts as seeing it | 1 | That answerer | `observation_corroborated` |
| The finding becomes ruled out, for each answer that says "no" or gives an explanation | 1 | That answerer | `observation_ruled_out` |
| An item stands and two people other than its contributor and the finder endorse it | 1 | Its contributor | `evidence_endorsed_<id>` |
| The finding newly matches a known record | 1 | The finder | `known_record` |

A finding earns the points of every tier whose rule it newly meets, not only the one it lands on. While it is ruled out it earns no tier or known-record points, and earns them if it comes back. Nothing at all is awarded on a withdrawn finding.

An active, unbanned member who reaches 50 points (`TRUSTED_AT`) becomes eligible for trusted. `record_awards` logs it, and moderators list such members at `GET /mod/users/eligible`. Promotion is a moderator's decision, never automatic ([Moderation](moderation.md)). A profile shows everyone else the total without the points from answers (`reputation.ANSWER_REASONS`, `people.public_reputation`, [Decision 0010](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)). The trusted list keeps its own copy of those reasons (`moderation.ANSWER_REASONS`), built from the same two constants, so a new answer reason has to be added there too. The full total and the itemised list at `GET /users/{handle}/points` are for the person alone, and anyone else is 403 `points_are_private` ([Accounts](accounts.md)).

## The ladder's numbers in /meta and the guide

`/meta` gives the ladder's numbers in its `ladder` block, built by `meta.build_ladder` from `THRESHOLDS` and the role weights, never copied: `weights` (`member`, `trusted`, `expert`), `seen`, `corroborated`, `probable`, `evidence`, `disputed` and `ruled_out`. `vocab.tiers` gives each tier's label, description and `base_score`, and `vocab.states`, `vocab.checks`, `vocab.explanations` and `vocab.next_steps` the rest.

The guide's section "How a finding climbs" (`features/guide/GuidePanel.tsx`, `ladder.ts`) writes each rule in words with the numbers from `/meta`, and names every step and state by its `/meta` label. It holds no threshold. The sentences around the numbers are the interface's own, in `TIER_WORDS` and `STATE_WORDS`. A step or state with no entry there shows its `/meta` description alone, as Spotted and On record do. `shareWords` writes a share as "2 in 3" when it is a fraction with a denominator up to 10, and as a percentage otherwise. `shareRangeWords` writes the two ends of the disputed band alike, so with `/meta`'s 0.33 they read "33%" and "67%". The weights sentence names members, trusted members and archaeologists, because `ladder.weights` has no field for moderators and admins.

## Second looks

A second look is an `observations` row: one per person per finding, never the finder's, from someone who sees the finding's exact position (`services/review.py`, [Decision 0008](decisions/0008-second-looks-are-blind.md)). It says `visible` (`yes`, `unsure` or `no`), and optionally a feature class, a period, an explanation, the three checks and a note. A check can't be asserted with its matching explanation, which is 422.

### Routes

| Route | What it does |
|---|---|
| `PUT /findings/{public_id}/observation` | Give an answer, restore one taken back, or change its note. Replies `Reveal`, or `AnswerHeld` with `detail_follows` |
| `POST /findings/{public_id}/observation/reveal` | Add the detail to an answer given with `detail_follows`, or nothing to skip it. Replies `Reveal` |
| `DELETE /findings/{public_id}/observation` | Take the answer back. 204 |
| `GET /findings/{public_id}/observations` | Everyone's standing answers, oldest first, paged. 403 `answer_first` to anyone who may not see answers |

The first three take `Contributor`: signed in, not banned and through the welcome step. They share a limit of 600 requests an hour (`ANSWER_LIMIT`). Each reply is private.

`review.check_may_answer` refuses an answer on a withdrawn finding (409 `finding_withdrawn`), from the finder (403 `own_finding`), from the marking's keeper (422 `own_marking`) and from someone who doesn't see the exact position (403 `location_hidden`, `findings.require_exact`). Every active signed-in account sees the exact position, so through the routes `location_hidden` can't arise. The check is there for a service caller that skips them. An answer that names a `shape_revision` other than the finding's is 409 `shape_changed`, with nothing stored. Each answer stores `role_at_answer` and the `shape_revision` it was given on.

### An answer is final

An answer can't change once given ([Decision 0008](decisions/0008-second-looks-are-blind.md)). `PUT` with anything but the note different from the stored answer is 409 `answer_final`. `DELETE` sets `withdrawn_at`, which stops the answer counting, and the row stays. The same answer given again restores it, and a different one is `answer_final`. Taking back an answer that isn't there, or reveal on one taken back, is 404 `observation_not_found`.

### Two steps

An answer can come in two steps, so the detail is asked for after it ([docs/UI.md](../UI.md)).

1. `PUT .../observation` with `detail_follows: true` carries `visible` alone. Anything else with it is 422. The answer is stored and counts at once, and the reply is `{revealed: false, observation}`. The observation keeps the finding's tier and state from before it (`tier_at_answer`, `state_at_answer`).
2. `POST .../observation/reveal` adds the class, period, explanation, checks and note, or nothing, once. It sets `revealed_at`, and its reply is the reveal. The detail counts exactly as detail sent with the answer.

Asked again after the reveal, the reveal route gives the same reveal while the detail sent matches what is stored, changes the note if one is sent, and answers `answer_final` otherwise. A `PUT` of the whole answer on one still waiting adds its detail the same way, and a `PUT` with `detail_follows` and the same `visible` leaves it waiting. A reveal that carries any detail or a note is refused wherever the `PUT` would be. One that carries nothing is allowed wherever the `PUT` would be refused: on a finding withdrawn since the answer, for someone who has since become its keeper, and for someone who no longer sees the exact position. The answers owed to the reviewer are never stranded. A request with the answer and its detail and without `detail_follows` reveals at once.

The reveal (`Reveal`) carries the observation, the finding's full page as the reviewer now sees it, and a `comparison`: the finder's class, the community class, whether the reviewer's class matches the finder's (null when they named none), and everyone else's answers counted as `yes`, `unsure` and `no`. `tier_before` and `state_before` are from before the first step, so the reveal shows the move the answer made, and `moved_up` says whether the tier rose. Answering follows the finding for the reviewer.

### Who may see answers

"May see answers" means being the finder, or having an answer whose `revealed_at` is set, even if it was taken back later (`findings.answers_visible`). A banned or deleted viewer may not. Until the reveal, a reviewer is someone who hasn't seen the answers on every route, and a finding's page gives them `my_observation` with `revealed: false`, so they can finish from there.

To anyone else, a finding's page gives the title, claim, tier, state and score, and:

- `assessment.tallies` is null. Tallies hold the answer count, `seen`, `unseen`, `observers`, the ratio, class support, agreement, the community class, explanations and checks.
- The next steps that second looks meet come without `people`, `weight_needed` or a number in the prompt ("More people need to say whether they can see it.", `review.blind_step`). Other steps come as they are.
- The credits leave out every answer credit, so the people who answered get neither a name nor a count ([Decision 0010](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)). Credits for evidence, endorsements and verification stay.
- Suggested records weigh a record's fit with the community class only for those who may see answers, so neither `type_fit` nor the order gives the class away (`records.suggest_for_finding`, [Records](records.md)).

`observation_added` is recorded with no actor and no data. A tier or state change that an answer or its withdrawal causes is recorded with no actor, and its data is only the `from` and `to` steps, with the `reason` for a state and, for a tier, the `cause` `second_look` or, for a look taken back, `second_look_withdrawn`, never an `evidence_id`. A finding's page shows a look taken back only as `counts_changed` ([Activity](activity.md#who-a-step-or-a-change-of-state-names)). The person who answered isn't notified of any of them (`quiet_for` in `activity.record`). A profile counts and lists the findings a person took a second look at only to that person. Everyone else gets `counts.second_looks` as null and an empty `kind=second_look` list (`services/people.py`, [Accounts](accounts.md)).

### Changes of standing

A change of someone's role, a ban and its lifting reassess only the findings their present role still bears on: their own, and those with evidence they added or verified (`moderation.standing_findings`). The events carry no actor. Answers and votes keep the weight they were given with, so nothing moves through them, and the ban and unban replies say nothing about findings reassessed ([Decision 0019](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)).

### Known limits

These are accepted:

- A finder's feature class is weighed by the finder's role today, so changing a finder's role can move class agreement on their findings. That says how unnamed people classed the feature in aggregate, never who said what.
- A review card carries the finding's `public_id`, because the answer is sent to it. A reviewer who opens the finding's page first sees the claim there, as Decision 0008 allows.
- The tier, the score and the queue's order follow from other people's answers and reach people who haven't answered. None carries a name, but someone who watches a page can tell that an unnamed answer moved the score.
- The feed, notifications and the event stream announce each `observation_added` as it happens, so they say that someone answered and when, not who.
- An answer given in two steps counts at the first, so before choosing the detail the reviewer can see the tier, score and next steps move with it, as any visitor can.
- The queue and the help-wanted lists page by an offset held in the cursor, because their order changes as people answer, so a card can move between pages or appear twice.

## The second look on a finding's page

`secondLook/SecondLook.tsx` offers the second look to anyone the finding's `actions.answer` allows, or would once they sign in. It goes in two steps (Decision 0008, point 8).

- **The answer.** Three buttons (`AnswerButtons.tsx`). One press sends the answer at once, alone, as `PUT .../observation` with `detail_follows` (`giveAnswer` in `finding/api.ts`). The detail step shows "Sending your answer…" at once, then "Your answer is in, and it counts.", and goes back with a toast if the server refuses it. The page takes the held answer as its own `my_observation` and leaves the tier and score as they were until the reveal shows the move (`onHeld` in `FindingPanel.tsx`).
- **The detail.** `DetailStep.tsx` and `AnswerDetail.tsx` ask what they think it is, whether each ordinary explanation could account for it, and a note. The class question starts with nothing chosen, and its empty choice is "Don't know", so it never reads like the answer "Not sure". Saying yes to one explanation clears yes from the others (`withCheck` in `answer.ts`). One button, "See how it compares" or "Add this and see how it compares", sends the detail, or nothing, as `POST .../observation/reveal`.
- **The reveal.** `RevealSummary.tsx` appears in a live region that is on the page, empty, before the answer, so it is read out. The section scrolls to its heading, which takes focus in place of the button that went. When another tab had already revealed the answer with other detail, the server refuses this detail, so the reveal is asked for again with none and a toast says the detail added here wasn't kept (`revealAsAsked` in `finding/api.ts`, which the queue uses too).
- **Afterwards.** `GivenAnswer.tsx` shows the answer, lets the note change, and takes the answer back or counts it again. One taken back before its reveal is counted again still waiting for its detail. Someone who leaves between the steps finds the detail offered again, because the page has `my_observation` with `revealed: false`.
- **Other people's answers.** `People.tsx` asks for `GET .../observations` only when `answers_visible` is set, so nothing about them reaches the page early.
- **On a phone.** While the detail is asked, a fully open sheet comes down to half-way and the map pans if it must so the place is above the sheet (`useAnswerInSight.ts`).
- **A changed shape.** When the answer is refused with `shape_changed`, the page says the finder changed the shape while the person looked, so the answer wasn't counted, and asks for the finding again.

Signed out, an answer is an `observation` draft (`secondLook/answerDrafts.ts`). The press keeps the answer as a draft and offers the detail. "Sign in to see how it compares" adds the detail to the draft, asks for the reveal and opens the sign-in sheet. After sign-in the drafts machinery sends them in order: the answer alone, then, if the person asked for the comparison, the detail with the reveal. A draft taken over at sign-in waits for the person to send it ("Send it and see how it compares"), and until then "Change my answer" discards it ([Accounts](accounts.md)). A draft from an earlier build, whose answer and detail went in one request, is read as one that asked for the reveal. A draft begun on a shape that has since changed is removed. What saving a draft revealed is shown only by a page for that finding opened before the save, once, and the page then asks for the finding again. An answer sent at once, signed in, discards any draft answer to the same finding that failed to save.

## The second-look queue

### On the server

`GET /review/next` gives findings waiting for a second look from this viewer, as `Page[ReviewCard]`. `limit` defaults to 10 and is at most 50. `lon` and `lat`, given together or not at all (400 `invalid_point` otherwise), prefer nearby findings. A card carries `public_id`, `place` (`lon`, `lat`, `grid_ref`), `view_state`, the finder's view, and `shape_revision`. It has no title, class, description, tier or anyone's answers. While the finding asks for a look at a line's new part, the place and zoom frame that part (`review.new_part_view`).

The queue (`review.review_queue`) holds findings the viewer sees exactly, not hidden, in state `open`, `known` or `disputed`, not the viewer's own, not kept by the viewer and not yet answered by them. A signed-out visitor gets only findings at the open level, the only ones exact for them ([Location sensitivity](sensitivity.md)). Without a point the order is `answers_to_next`, with null counted as 32767 so it comes last, then oldest first. With one, findings within 25 km (`NEARBY_M`) come first, then by `answers_to_next`, then by distance. Nothing about the finder's claim enters the order. Pages are by offset.

### In the interface

Second look, at `/review`, lives in `features/review/`. It is blind (Decision 0008).

- **The cards.** The panel asks `GET /review/next` for ten cards at a time (`CARDS_PER_PAGE`), from where the map was when the queue opened, rounded to three decimal places of a degree, about 100 m (`nearFrom` in `queue.ts`). Pages are asked for again after five minutes. Before an answer the browser holds a card's public id, place, view and revision and nothing else. The panel's title and the page title are "Second look" for every card (`REVIEW_TITLE`), and moving between cards changes neither the address nor the history.
- **The map.** `ReviewLayer.tsx`, mounted by the shell so it holds while the layer panel is open over the queue, does four things while `/review` is open. It holds the findings overlay back through `map/hiddenFindings.ts` from the moment the queue opens, so the map neither asks for the findings in view nor draws their markers. It drops every findings query, every help-wanted query, the recent mentions feed, the activity feed and the notifications from the cache (`forgetClaims.ts`), and the unread count is neither asked for nor shown until the queue closes (`useUnreadCount`). It holds the heritage records overlay, the live sources' records among it, off the map from the moment the queue opens until the card's reveal is shown, through the map store's `held` list (`map/heldOverlays.ts`), which `overlayShown` reads, leaving the person's switch as it was ([Decision 0015](decisions/0015-records-are-hidden-during-a-blind-second-look.md)). And for each card it moves the map once to the place in the finder's view (`seeViewAt` in `finding/mapView.ts`) after the panel or sheet has stopped moving (`whenStageSettled`), and draws a frame of four corners round the place, open in the middle.
- **The store.** `reviewStore.ts` keeps the current card, the answer on its way, the answer the server holds for its detail (`held`, with whose it is), the detail being given, what the reveal showed and the cards answered or skipped in this visit, outside the panel, because the shell unmounts the panel while the layer panel is open. While the card's answer waits for its detail or as a draft, the card is kept in `sessionStorage` under `fieldclub.review.card`, so a reload or a provider's sign-in comes back to it. It is read back only while its draft is still there or for the account whose answer it holds, and a copy that isn't wanted is removed on load. A change of person starts a fresh queue.
- **Answering.** A card is answered in the same two steps as on a finding's page, through `useCardAnswers` in `useReviewQueue.ts`, with the shared answer buttons, the detail step and the drafts. The keys 1, 2 and 3 answer too (`useAnswerKeys.ts`), except in a text field, with a dialog open or with a modifier held. Each card's question takes focus as it appears, unless focus is somewhere else on purpose or the page has only just loaded. After an answer pressed, focus goes to the line saying it is in. After one given by its key it goes to "See how it compares" once the answer is in, so a number and Enter answer a card. An answer refused with `shape_changed` shows the card again as it now is, if the queue still offers it.
- **The reveal.** `RevealCard.tsx` shows how the answer compares, whether it moved the finding up, and the finding as the finder marked it: title, tier, meter, class, period, finder, description and the first next step. Focus goes to "Next finding", which the comparison describes, so it is read out with the button. "Open its page" links to the finding.
- **Moving on.** "Skip this one" sends nothing. On a phone, "Next finding" and "Skip this one" bring a fully open sheet down to half-way before the map moves. The queue steps past cards answered, skipped or waiting as a draft. A used-up page leads to the next, and the top is asked for again once before the queue is called empty (`pickNext` in `queue.ts`). An empty queue offers "Scan a square", "Help wanted" and the cards skipped in this visit.

## Help wanted

### On the server

`GET /review/tasks` gives the open next steps across findings, grouped by code (`review.tasks`). Without `code`, every group comes with its first `limit` tasks. With `code`, that group alone, paged by `cursor`. A cursor without a code is 400 `code_required`. `strand` narrows `need_strand` to the findings lacking that kind of desk evidence, and with any other code is 400 `strand_needs_need_strand`. Each group has `code`, `total`, `items`, `next_cursor`, and for `need_strand` alone `strands`: its findings counted by each desk strand they lack, read from the stored assessments, a finding lacking several counted under each.

A task for a step that a second look meets is as blind as a review card: its `step` and `finding` are null, and it lists only findings the queue would offer this viewer, in the queue's order. A task for evidence shows the finding's title, class, tier and state and the step itself. It lists unhidden findings with that step open, newest change first. A task's `place` follows what the viewer may see of the finding, and `shape_revision` is null for a viewer who sees only the square ([Location sensitivity](sensitivity.md)).

### In the interface

Help wanted, at `/help`, lives in `features/help/`. It asks `GET /review/tasks` with `limit=1` for every group's count and offers the work by kind (`kinds.ts`):

- **Second looks**, counted by the busiest of the groups second looks meet, which `/meta`'s rules say (`isAnswerStep`). They go to `/review` and are never listed by finding, whatever the address: `/help/second-look` redirects there.
- **One kind for each desk strand** of the evidence kinds that `/meta`'s rule for `need_strand` names, in the vocabulary's order, counted by the group's `strands`.
- **Field walkers** for `need_ground` and **Record keepers** for `need_official`.

Each kind has a name for the people who do it, such as "Map detectives", and a line on what the work is, written in `kinds.ts` (`STRAND_WORDS`, `CODE_WORDS`), because no route gives the strands' names or those people. A strand with no entry there takes the label and hint of its first evidence kind. A step code with no entry is still listed, by `/meta`'s `label` and `description` for it, or for a code that page's `/meta` lacks too, by its code and the task's prompt. Any kind but second looks opens `/help/:kind`, a list of 50 at a time (`TASKS_PER_PAGE`) paged by the group's cursor, a strand's asked for with `code=need_strand&strand=`. Each finding opens its page with the right form ready through `stepLink.ts` ([Evidence and discussion](evidence-and-discussion.md)).

## Tests

The engine's tests are in `backend/tests/confidence/`: every tier and state boundary from both sides (`test_tiers.py`, `test_states.py`), the next steps, the step rules held to the engine, the settled cases of the module docstring, adversarial cases, invariants over seeded random findings (`generate.py`) and reputation. Second looks over HTTP are in `backend/tests/findings/` (`test_blind.py`, `test_two_step_answers.py`, `test_answers_are_final.py`, `test_leaks.py`). The interface's are beside the code in `features/review/`, `features/help/`, `features/finding/secondLook/` and `features/guide/ladder.test.ts`, with `e2e/review.spec.ts` and `e2e/help.spec.ts` ([Testing](testing.md)).

## Constraints

- `assess` must stay pure: no database, no FastAPI, no SQLAlchemy. Everything it needs arrives in `FindingInputs`.
- A change to the shape of `Assessment.to_json()` bumps `ASSESSMENT_VERSION`, except a field added with a default, which an older stored assessment reads with that default.
- A person gives at most one observation of a finding. A withdrawn answer keeps its row, so a different answer can never replace it.
- Answers, evidence and votes need the exact position. Comments don't.
- Weights are sums of 1.0, 1.5 and 3.0, which floats hold exactly. Ratios aren't exact, so every comparison goes through `_ge`, `_gt`, `_le` and `_lt`.
- `answers_to_next` is a smallint, capped at 32767.
- Cards: 10 by default, 50 at most, nearby within 25 km. The answer routes allow 600 requests an hour per person.

## Implementation status

**Implemented:**

| Part | Where |
|---|---|
| The engine, thresholds, step rules and credits | `backend/src/fieldclub/services/confidence.py` |
| Tiers, states, roles, weights, strands and step words | `backend/src/fieldclub/vocab.py` |
| Gathering inputs, reassessing and `answers_to_next` | `backend/src/fieldclub/services/findings.py` |
| Reputation | `backend/src/fieldclub/services/reputation.py` |
| Answers, the queue and the tasks | `backend/src/fieldclub/services/review.py`, `api/observations.py`, `api/review.py` |
| The `ladder` block and `vocab.next_steps` in `/meta` | `backend/src/fieldclub/services/meta.py` |
| The second look on a finding's page | `frontend/src/features/finding/secondLook/` |
| The queue at `/review` | `frontend/src/features/review/` |
| Help wanted at `/help` | `frontend/src/features/help/` |
| The ladder in the guide | `frontend/src/features/guide/ladder.ts`, `GuidePanel.tsx` |

**Deferred:**

| Part | Gap | Tracking |
|---|---|---|
| The disputed share in `/meta` | `ladder.disputed.ratio_low` and `ruled_out.ratio` are 0.33, so the guide writes "33%" beside "67%". The sentences around the numbers are the interface's own (`TIER_WORDS`, `STATE_WORDS`) | [Interface leftovers](../plans/interface-leftovers.md), WS1 |
| Moderators' and admins' weight in `/meta` | `ladder.weights` has `member`, `trusted` and `expert` only, with no field saying moderators and admins weigh as trusted | [Interface leftovers](../plans/interface-leftovers.md), WS1 |
| `known` from the finder's own record link | An archaeologist finder's own `same_as` link (weight 3.0, above `known_weight` 2.0) makes the finding `known` with nobody else's input, against [Decision 0003](decisions/0003-confidence-ladder.md) point 5. `_evidence_status` tests no independence for `matches_record` | [Interface leftovers](../plans/interface-leftovers.md) |
| Help wanted's words | The kinds of helper and each strand's name are held in `features/help/kinds.ts`. No route gives them | [Interface leftovers](../plans/interface-leftovers.md), WS1 |

## Decisions behind this

- [Decision 0003 — Confidence is a ladder of rules](decisions/0003-confidence-ladder.md)
- [Decision 0008 — Second looks are blind](decisions/0008-second-looks-are-blind.md)
- [Decision 0010 — People who answered are named only to those who may see answers](decisions/0010-people-who-answered-are-named-only-to-those-who-may-see-answers.md)
- [Decision 0015 — Records are hidden during a blind second look](decisions/0015-records-are-hidden-during-a-blind-second-look.md)
- [Decision 0019 — Answers and votes keep the weight they were given with](decisions/0019-answers-and-votes-keep-the-weight-they-were-given-with.md)
- [Decision 0033 — A version passes over stored values a later one added](decisions/0033-a-version-passes-over-stored-values-a-later-one-added.md)
- [Decision 0035 — A version reads a stored class it has no name for as not sure](decisions/0035-a-version-reads-a-stored-class-it-has-no-name-for-as-not-sure.md)
