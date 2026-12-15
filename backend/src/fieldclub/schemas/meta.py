"""The shape of `GET /meta`, as described in docs/architecture/api.md."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field
from pydantic.json_schema import SkipJsonSchema

from fieldclub.schemas.common import ApiModel

# One shape for a source, in `/meta` as in `GET /sources`.
from fieldclub.schemas.records import SourceOut
from fieldclub.services.confidence import Endorsement, MetBy
from fieldclub.vocab import (
    AgeBand,
    EvidenceKind,
    FollowUp,
    LinkCoverage,
    LinkShows,
    LinkVerified,
    NextStepCode,
    Outcome,
    Relation,
    Sensitivity,
    SensitivityViewer,
    SourceReuse,
    Stance,
)

# --------------------------------------------------------------------------
# Vocabularies
# --------------------------------------------------------------------------


class FeatureClassOut(ApiModel):
    id: str
    label: str
    hint: str
    fish_term: str
    # The level a new finding of this class starts at (`services.sensitivity.default_sensitivity`).
    sensitivity: Sensitivity
    # Whether the marking form offers to draw it as a line, as a bank or a road runs along the ground.
    draws_as_line: bool


class PeriodOut(ApiModel):
    id: str
    label: str
    hint: str


class EvidenceKindOut(ApiModel):
    id: str
    label: str
    strand: str
    group: str
    hint: str
    # Whether adding one is logged as a follow-up (`followup_logged`), and of
    # which sort: `field`, `official`, or `none` for the desk kinds.
    follow_up: FollowUp


class TierOut(ApiModel):
    id: str
    label: str
    description: str
    base_score: int


class State(ApiModel):
    id: str
    label: str
    description: str


class CheckKindOut(ApiModel):
    id: str
    question: str
    hint: str


class ExplanationOut(ApiModel):
    id: str
    label: str
    hint: str


class MentionKindOut(ApiModel):
    id: str
    label: str


class RoleOut(ApiModel):
    id: str
    label: str
    # What the role means, in a sentence. A trusted member is made so by a moderator, not by points alone.
    hint: str


class ActivityGroupOut(ApiModel):
    id: str
    # What the feed's "What" filter calls the group.
    label: str
    # The `ActivityKind`s the group asks the feed for.
    kinds: list[str]


class ModerationTargetOut(ApiModel):
    id: str
    # For a heading: "Comment".
    label: str
    # For a sentence: "a comment".
    phrase: str
    # For a button's name and a dialog's title: "this comment".
    this_phrase: str


class ModerationActionOut(ApiModel):
    id: str
    # What the log says the actor did, to be followed by what it was done to: "hid".
    label: str


class ReportOutcomeOut(ApiModel):
    id: str
    # What the log says of a resolved report, to be followed by its target: "upheld a report on".
    label: str


class StanceOut(ApiModel):
    id: str
    # How evidence is said to bear on the claim: "Supports it".
    label: str


class OutcomeOut(ApiModel):
    id: str
    # What a site visit, survey or dig found: "Found it".
    label: str


class CreditKindOut(ApiModel):
    id: str
    # What a person did, after their name: "spotted it".
    label: str


class PointReasonOut(ApiModel):
    # A reason an award is written with, or `evidence_endorsed` for each of `evidence_endorsed_<id>`.
    id: str
    # Where the points came from, said to the person who got them.
    label: str
    # The same, said to a moderator reading about that person.
    about: str


class HelpKindOut(ApiModel):
    # `second_look`, a strand of desk evidence, or the step code of the field or official work.
    id: str
    # The people who do it: "Map detectives".
    name: str
    # What the work is, in a sentence.
    line: str


class StepCauseOut(ApiModel):
    id: str
    # A sentence the timeline shows under a step that no item on the page explains.
    label: str


class RecordCategoryOut(ApiModel):
    id: str
    label: str
    colour: str


class ReportReasonOut(ApiModel):
    id: str
    label: str
    hint: str
    # Hours within which the law expects a report for this reason to be dealt with, or null.
    due_hours: int | None


class NextStepRuleOut(ApiModel):
    """What meets one next step, from `services.confidence.STEP_RULES`. `id` is the step's code.

    `label` and `description` name the work it asks of someone, for the
    help-wanted lists: "Another kind of evidence", "Check old maps, ...".
    """

    id: NextStepCode
    label: str
    description: str
    met_by: MetBy
    # For a step met by evidence: the kinds that count, and what the item must say.
    evidence_kinds: list[EvidenceKind]
    # The relations with which a `record_link` counts. Empty when no record link does.
    record_relations: list[Relation]
    # What a field item's outcome must be, or null where its stance decides.
    outcome: Outcome | None
    stance: Stance | None
    # When the item counts only once someone other than its contributor and
    # the finder endorses it: `not_needed`, `if_added_by_finder`, or
    # `unless_added_by_trusted_other` (endorsed, or added by a trusted member,
    # archaeologist or moderator who isn't the finder). Every item counts only
    # while its votes sum to zero or more.
    endorsement: Endorsement
    # True when the item counts only once an archaeologist or moderator verifies it.
    needs_verification: bool


class LinkShowsOut(ApiModel):
    """What an external viewer shows at a place, as `GET /context/links` gives its `shows`."""

    id: LinkShows
    label: str
    description: str


class LinkCoverageOut(ApiModel):
    """Where an external viewer has something to show, as `GET /context/links` gives its `coverage`."""

    id: LinkCoverage
    label: str


class LinkVerifiedOut(ApiModel):
    """What the research found when it opened an external viewer, as `GET /context/links` gives `verified`."""

    id: LinkVerified
    label: str
    description: str


class SensitivityLevelOut(ApiModel):
    """The words for one location level (Decision 0005), true of `services.sensitivity`."""

    id: Sensitivity
    label: str
    # Who sees the exact place, and who sees the 1 km square.
    who_sees: str
    # The sentence for someone shown only the square: why, and what would
    # change it. Null for `open`, which nobody sees as a square.
    square_sentence: str | None
    # Who a download gives the exact place to, when fewer people than the page shows it to.
    # Null when a download gives the same as the page.
    downloads: str | None
    # The viewers who see the exact place: `signed_out`, `member`, `finder`,
    # `trusted`, `expert` and `moderator` (admins count as moderators).
    exact_for: list[SensitivityViewer]


class Vocab(BaseModel):
    feature_classes: list[FeatureClassOut]
    periods: list[PeriodOut]
    evidence_kinds: list[EvidenceKindOut]
    tiers: list[TierOut]
    states: list[State]
    checks: list[CheckKindOut]
    explanations: list[ExplanationOut]
    mention_kinds: list[MentionKindOut]
    record_categories: list[RecordCategoryOut]
    report_reasons: list[ReportReasonOut]
    next_steps: list[NextStepRuleOut]
    link_shows: list[LinkShowsOut]
    link_coverages: list[LinkCoverageOut]
    link_verified: list[LinkVerifiedOut]
    sensitivity_levels: list[SensitivityLevelOut]
    # What may move a finding a step on the ladder, as a finding's `steps` name it.
    step_causes: list[StepCauseOut]
    # What each role is called, weakest first.
    roles: list[RoleOut]
    # The kinds of activity, in the groups the feed's filter offers, as they are named.
    activity_groups: list[ActivityGroupOut]
    # What a report or a moderator's action can be about, in three forms.
    moderation_targets: list[ModerationTargetOut]
    # What the moderation log says each kind of action did.
    moderation_actions: list[ModerationActionOut]
    # What the log says of a report that was upheld or dismissed.
    report_outcomes: list[ReportOutcomeOut]
    # How a piece of evidence bears on the claim, most helpful first.
    stances: list[StanceOut]
    # What a site visit, survey or dig found, most helpful first.
    outcomes: list[OutcomeOut]
    # What a finding's credits say each person did.
    credit_kinds: list[CreditKindOut]
    # Where a member's points came from, by the reason each award is written with.
    point_reasons: list[PointReasonOut]
    # The kinds of help Help wanted offers, in the order it offers them.
    help_kinds: list[HelpKindOut]


# --------------------------------------------------------------------------
# Layers
# --------------------------------------------------------------------------

ViewGroup = Literal["lidar", "imagery", "historic", "map", "geology"]

# West, south, east, north in degrees.
Bounds = tuple[float, float, float, float]


class RasterView(BaseModel):
    """A tiled image that can be the main layer or the comparison layer."""

    id: str
    title: str
    description: str
    group: ViewGroup
    type: Literal["raster"] = "raster"
    tiles: list[str] = Field(min_length=1)
    tile_size: int
    minzoom: int
    maxzoom: int
    attribution: str
    # Every layer someone else publishes says under what terms, as a source does (Decision 0004).
    licence: str
    licence_url: str
    reuse: SourceReuse
    bounds: Bounds | None = None
    default: bool = False


class RakingView(BaseModel):
    """Raking light, drawn in the browser as a hillshade of the `dem` source."""

    id: str
    title: str
    group: ViewGroup
    type: Literal["raking"] = "raking"
    description: str
    attribution: str
    licence: str
    licence_url: str
    reuse: SourceReuse


View = Annotated[RasterView | RakingView, Field(discriminator="type")]


class DemSource(BaseModel):
    tiles: list[str] = Field(min_length=1)
    tile_size: int
    encoding: Literal["terrarium"] = "terrarium"
    minzoom: int
    maxzoom: int
    attribution: str
    licence: str
    licence_url: str
    reuse: SourceReuse


class OpenMapTilesOverlay(BaseModel):
    """An OpenMapTiles-schema vector source, styled by the frontend as thin lines and labels."""

    id: str
    title: str
    type: Literal["openmaptiles"] = "openmaptiles"
    tilejson: str
    glyphs: str
    default_opacity: float = Field(ge=0, le=1)
    attribution: str
    licence: str
    licence_url: str
    reuse: SourceReuse


class RecordsOverlay(BaseModel):
    id: str
    title: str
    type: Literal["records"] = "records"
    tiles: list[str] = Field(min_length=1)


class FindingsOverlay(BaseModel):
    """Findings, fetched from `GET /findings?bbox=&format=geojson`. Never tiled, because the answer
    depends on the viewer."""

    id: str
    title: str
    type: Literal["findings"] = "findings"


class CoverageOverlay(BaseModel):
    id: str
    title: str
    type: Literal["coverage"] = "coverage"


Overlay = Annotated[
    OpenMapTilesOverlay | RecordsOverlay | FindingsOverlay | CoverageOverlay, Field(discriminator="type")
]


class InitialView(BaseModel):
    # Longitude then latitude.
    center: tuple[float, float]
    zoom: int | float


class Layers(BaseModel):
    views: list[View]
    dem: DemSource
    overlays: list[Overlay]
    initial_view: InitialView


# --------------------------------------------------------------------------
# The document
# --------------------------------------------------------------------------


class AppInfo(BaseModel):
    name: str
    version: str
    contribution_licence: str
    # The contribution licence's own page.
    contribution_licence_url: str
    # Who to write to about this service (`FIELDCLUB_CONTACT`): an email
    # address or a web address. Null when it isn't set.
    contact: str | None
    # The commit the running build was made from, 40 hex digits, or null
    # when it can't be told, as anywhere but on Fly.
    commit: str | None
    # Where a problem report may be emailed (`FIELDCLUB_REPORT_EMAIL`), or
    # null when it isn't set, and then the report form offers no email link.
    report_email: str | None
    # Where the source of the running site is published (`FIELDCLUB_SOURCE_URL`).
    # The project is AGPL, so the interface offers a person this address.
    source_url: str
    # The pull request this deployment is a preview of
    # (`FIELDCLUB_PREVIEW`). Left out of the document on the live
    # site, so what it is sent doesn't change, and never null.
    preview_pull_request: int | SkipJsonSchema[None] = Field(
        default=None, exclude_if=lambda value: value is None
    )


class Provider(BaseModel):
    id: str
    label: str
    # True only when the provider's sign-in flow is built and its credentials
    # are configured. The sign-in sheet offers only enabled providers.
    enabled: bool


class Terms(BaseModel):
    """The contributor terms the welcome step asks people to accept, from settings."""

    summary: str
    # A path on this site or a full https address.
    url: str


class AuthInfo(BaseModel):
    # Every sign-in provider, in the order the sign-in sheet shows them.
    providers: list[Provider]
    # True where `POST /auth/dev-login` exists: development and test, when asked for.
    dev_login: bool
    # The age bands `POST /auth/welcome` accepts, youngest first (`FIELDCLUB_MIN_AGE`).
    age_bands: list[AgeBand]
    terms: Terms


class FieldVisitNotices(BaseModel):
    england: list[str]
    scotland: list[str]
    wales: list[str]
    northern_ireland: list[str]


class FindReporting(BaseModel):
    """Where to report an object found in one nation. OpenAntiquity stores nothing about finds."""

    scheme: str
    # The scheme's own site, or null where none is known.
    url: str | None
    text: str


class FindReportingNotices(BaseModel):
    england: FindReporting
    scotland: FindReporting
    wales: FindReporting
    northern_ireland: FindReporting


class Notices(BaseModel):
    field_visit: FieldVisitNotices
    # Shown with the nation's lines to an account in the 16 to 17 band.
    field_visit_16_17: str
    sensitivity: str
    # The route for reporting a find, per nation (Decision 0005, item 9).
    find_reporting: FindReportingNotices


class OverviewState(BaseModel):
    # Null when the overview's state couldn't be read just now.
    built: bool | None
    # When the current build was made, as an ISO 8601 time, or null before the first.
    built_at: str | None
    # How many of the 5 km tiles of 1 m elevation the build holds.
    tiles: int
    # True when the build holds every tile the mirror holds, false when the
    # mirror has tiles the build doesn't yet, and null when either couldn't
    # be read just now. The mirror is listed at most once a minute.
    covers_mirror: bool | None = None


class TerrainState(BaseModel):
    """Facts for the map's terrain messages: "zoom in for detail", "the overview is still being prepared"."""

    # From this zoom up, terrain tiles are drawn from the 1 m data. Below it, from the national overview.
    fine_minzoom: int
    # How many 5 km tiles of 1 m elevation exist.
    catalogue_tiles: int
    # How many of them the mirror holds, or null when it couldn't be listed just now.
    mirrored_tiles: int | None = None
    overview: OverviewState


# --------------------------------------------------------------------------
# The ladder's numbers
# --------------------------------------------------------------------------


class LadderWeights(BaseModel):
    """The weight one person's agreement carries, for every role."""

    member: float
    trusted: float
    expert: float
    moderator: float
    admin: float


class SeenRule(BaseModel):
    """Seen by others: summed weight of yeses, distinct people saying yes, and the share of yes."""

    weight: float
    observers: int
    ratio: float


class CorroboratedRule(BaseModel):
    """Corroborated: supporting desk strands, and agreement on the class."""

    strands: int
    class_agreement: float
    class_people: int
    class_support: float


class ProbableRule(BaseModel):
    """Probable: each check cleared, and a reviewer's yes or enough weight without one."""

    # The weight asserting a check must reach, and the multiple of the
    # matching explanation's weight it must exceed.
    check_weight: float
    check_margin: float
    # The weight of yeses that stands in for a yes from a trusted member or archaeologist.
    seen_without_reviewer: float


class EvidenceRule(BaseModel):
    """What an evidence item needs: the endorsement weight that makes it independent and
    checks it on the ground, and the weight that makes a matching record known."""

    endorsement_weight: float
    known_weight: float


class DisputedRule(BaseModel):
    """Disputed: both weights at least `weight`, with the share of yes strictly inside the band."""

    weight: float
    ratio_low: float
    ratio_high: float


class RuledOutRule(BaseModel):
    """Ruled out: enough weight of no with a low share of yes, or one heavy explanation."""

    unseen: float
    ratio: float
    explanation: float


class Ladder(BaseModel):
    """The numbers of the confidence ladder, from the engine's own `Thresholds` and role weights."""

    weights: LadderWeights
    seen: SeenRule
    corroborated: CorroboratedRule
    probable: ProbableRule
    evidence: EvidenceRule
    disputed: DisputedRule
    ruled_out: RuledOutRule


# --------------------------------------------------------------------------
# Lines and shapes
# --------------------------------------------------------------------------


class ShapeLimits(BaseModel):
    """The limits on a finding's line or shape and the curve's name, from `services.shapes`.

    The last two are how much of what second looks were given on an edit must
    keep, from `services.looked_at`: `looked_at_min_kept` of it within
    `looked_at_max_move_m`.

    The frontend reads them here rather than keeping copies, so the two can't drift.
    """

    path_max_points: int
    shape_max_vertices: int
    shape_max_across_m: int
    line_max_length_m: int
    shape_max_gap_m: int
    curve: str
    looked_at_max_move_m: int
    looked_at_min_kept: float


class ProfileLimits(BaseModel):
    """What `POST /terrain/profile` takes, from `terrain.service`."""

    # The most points a line may have.
    max_points: int
    # The most samples one profile may ask for.
    max_samples: int


class ScanLimits(BaseModel):
    """What "Scan a square" may ask for and report, from `services.squares`."""

    # The most squares `GET /squares/next` takes in `exclude`.
    max_exclude: int
    # The longest time, in seconds, a result may say was spent on a square.
    max_seconds: int
    # The most findings a result may count.
    max_findings: int
    # The largest box, in square kilometres, `GET /squares/coverage` answers for.
    max_coverage_km2: float


class RecordLimits(BaseModel):
    """What a search of the records and of places reads, from `services.records`, and how the
    records' map is drawn."""

    # The longest text searched for, in characters. A longer `q` is refused with 422.
    query_max_chars: int
    # The zoom from which a record tile holds the records one by one, below which it holds
    # counts (`services.record_tiles.FEATURES_FROM_ZOOM`).
    features_from_zoom: int
    # From this precision up, in metres, a record's position is a square, not a spot
    # (`services.records.SQUARE_PRECISION_M`).
    square_precision_m: int


class ModerationLimits(BaseModel):
    """The one number a moderator's lists rest on, from `services.reputation`."""

    # The points that make a member eligible to be made trusted. Points never make anyone trusted alone.
    trusted_at_points: float


class Limits(BaseModel):
    """Limits the interface used to copy, each read from the constant the server checks.

    Every group is optional to a client: a server older than it sends none.
    """

    profile: ProfileLimits
    scan: ScanLimits
    records: RecordLimits
    moderation: ModerationLimits


class Meta(BaseModel):
    app: AppInfo
    auth: AuthInfo
    vocab: Vocab
    layers: Layers
    sources: list[SourceOut]
    notices: Notices
    terrain: TerrainState
    ladder: Ladder
    shapes: ShapeLimits
    limits: Limits
