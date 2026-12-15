"""`GET /api/v1/meta` in the documented shape."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from fieldclub import layers, vocab
from fieldclub.auth import providers
from fieldclub.models import Source
from fieldclub.services import confidence, findings, sensitivity
from fieldclub.services import meta as meta_service


@pytest.fixture
def meta(client: TestClient) -> dict:
    response = client.get("/api/v1/meta")
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/json"
    return response.json()


def test_top_level_keys(meta: dict) -> None:
    assert list(meta) == [
        "app",
        "auth",
        "vocab",
        "layers",
        "sources",
        "notices",
        "terrain",
        "ladder",
        "shapes",
        "limits",
    ]


def test_app(meta: dict) -> None:
    assert meta["app"] == {
        "name": "OpenAntiquity",
        "version": "0.1.0",
        "contribution_licence": "CC BY 4.0",
        "contribution_licence_url": "https://creativecommons.org/licenses/by/4.0/",
        "contact": None,
        "commit": None,
        "report_email": None,
        "source_url": "https://github.com/robtaylor/openantiquity",
    }


def test_app_gives_the_source_of_the_running_site_from_settings(
    client: TestClient, env: Callable[..., None]
) -> None:
    """The project is AGPL: this is where a person is offered the source of the site they use."""
    env(SOURCE_URL="https://example.org/fork")
    assert client.get("/api/v1/meta").json()["app"]["source_url"] == "https://example.org/fork"


def test_app_gives_the_public_contact_from_settings(client: TestClient, env: Callable[..., None]) -> None:
    env(CONTACT="  hello@openantiquity.example ")
    assert client.get("/api/v1/meta").json()["app"]["contact"] == "hello@openantiquity.example"
    env(CONTACT="   ")
    assert client.get("/api/v1/meta").json()["app"]["contact"] is None


def test_app_gives_the_commit_of_the_running_image(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, env: Callable[..., None]
) -> None:
    commit = "0123456789abcdef0123456789abcdef01234567"
    monkeypatch.setenv("FLY_IMAGE_REF", f"registry.fly.io/openantiquity:{commit}@sha256:{'ab' * 32}")
    env()
    assert client.get("/api/v1/meta").json()["app"]["commit"] == commit


def test_app_gives_the_address_for_problem_reports_only_once_it_is_set(
    client: TestClient, env: Callable[..., None]
) -> None:
    env(REPORT_EMAIL="reports@openantiquity.example")
    assert client.get("/api/v1/meta").json()["app"]["report_email"] == "reports@openantiquity.example"


def test_app_says_which_pull_request_a_preview_is_of(client: TestClient, env: Callable[..., None]) -> None:
    env(PREVIEW="12")
    assert client.get("/api/v1/meta").json()["app"]["preview_pull_request"] == 12


def test_the_preview_field_is_optional_in_the_schema(client: TestClient) -> None:
    app = client.get("/api/openapi.json").json()["components"]["schemas"]["AppInfo"]
    assert app["properties"]["preview_pull_request"]["type"] == "integer"
    assert "preview_pull_request" not in app["required"]


def test_the_contribution_licence_address_is_the_one_the_layers_use_for_it() -> None:
    assert vocab.CONTRIBUTION_LICENCE == "CC BY 4.0"
    assert vocab.CONTRIBUTION_LICENCE_URL == layers.CC_BY_4_URL


SIGN_IN_ORDER = [
    ("google", "Google"),
    ("apple", "Apple"),
    ("microsoft", "Microsoft"),
    ("facebook", "Facebook"),
    ("osm", "OpenStreetMap"),
    ("email", "Email link"),
]


def test_auth_lists_every_provider_in_order_and_none_enabled_until_configured(meta: dict) -> None:
    assert list(meta["auth"]) == ["providers", "dev_login", "age_bands", "terms"]
    assert meta["auth"]["providers"] == [
        {"id": id_, "label": label, "enabled": False} for id_, label in SIGN_IN_ORDER
    ]
    assert all("guest" not in item["id"] for item in meta["auth"]["providers"])


def test_auth_marks_a_provider_enabled_only_while_its_settings_enable_it(client: TestClient) -> None:
    saved = dict(providers._providers)
    try:
        providers.register_provider("email", lambda settings: True)
        providers.register_provider("apple", lambda settings: True)
        providers.register_provider("google", lambda settings: True)
        providers.register_provider("osm", lambda settings: False)
        # The shape in docs/architecture/api.md, "The meta document".
        listed = client.get("/api/v1/meta").json()["auth"]["providers"]
        assert [(item["id"], item["label"]) for item in listed] == SIGN_IN_ORDER
        assert {item["id"]: item["enabled"] for item in listed} == {
            "google": True,
            "apple": True,
            "microsoft": False,
            "facebook": False,
            "osm": False,
            "email": True,
        }
    finally:
        providers._providers.clear()
        providers._providers.update(saved)


def test_vocab_has_exactly_the_documented_vocabularies(meta: dict) -> None:
    assert list(meta["vocab"]) == [
        "feature_classes",
        "periods",
        "evidence_kinds",
        "tiers",
        "states",
        "checks",
        "explanations",
        "mention_kinds",
        "record_categories",
        "report_reasons",
        "next_steps",
        "link_shows",
        "link_coverages",
        "link_verified",
        "sensitivity_levels",
        "step_causes",
        "roles",
        "activity_groups",
        "moderation_targets",
        "moderation_actions",
        "report_outcomes",
        "stances",
        "outcomes",
        "credit_kinds",
        "point_reasons",
        "help_kinds",
    ]


@pytest.mark.parametrize(
    ("name", "keys", "count"),
    [
        (
            "feature_classes",
            ["id", "label", "hint", "fish_term", "sensitivity", "draws_as_line"],
            len(vocab.FeatureClass),
        ),
        ("periods", ["id", "label", "hint"], len(vocab.Period)),
        ("evidence_kinds", ["id", "label", "strand", "group", "hint", "follow_up"], len(vocab.EvidenceKind)),
        ("tiers", ["id", "label", "description", "base_score"], len(vocab.Tier)),
        ("states", ["id", "label", "description"], len(vocab.FindingState)),
        ("checks", ["id", "question", "hint"], len(vocab.Check)),
        ("explanations", ["id", "label", "hint"], len(vocab.Explanation)),
        ("mention_kinds", ["id", "label"], len(vocab.MentionKind)),
        ("record_categories", ["id", "label", "colour"], len(vocab.RecordCategory)),
        ("link_shows", ["id", "label", "description"], len(vocab.LinkShows)),
        ("link_coverages", ["id", "label"], len(vocab.LinkCoverage)),
        ("link_verified", ["id", "label", "description"], len(vocab.LinkVerified)),
        ("step_causes", ["id", "label"], len(vocab.ShownStepCause)),
        ("roles", ["id", "label", "hint"], len(vocab.Role)),
    ],
)
def test_each_vocabulary_has_the_documented_item_shape(
    meta: dict, name: str, keys: list[str], count: int
) -> None:
    items = meta["vocab"][name]
    assert len(items) == count
    for item in items:
        assert list(item) == keys
        assert all(value not in ("", None) for value in item.values())


def test_vocab_examples_from_the_contract(meta: dict) -> None:
    by_id = {name: {item["id"]: item for item in items} for name, items in meta["vocab"].items()}
    assert by_id["feature_classes"]["enclosure"]["label"] == "Enclosure"
    assert by_id["feature_classes"]["enclosure"]["fish_term"] == "ENCLOSURE"
    assert by_id["periods"]["iron_age"] == {"id": "iron_age", "label": "Iron Age", "hint": "800 BC to AD 43"}
    aerial = by_id["evidence_kinds"]["aerial"]
    assert (aerial["label"], aerial["strand"], aerial["group"]) == ("Aerial photo", "aerial", "desk")
    seen = by_id["tiers"]["seen"]
    assert (seen["label"], seen["base_score"]) == ("Seen by others", 30)
    assert by_id["states"]["known"]["label"] == "Matches a known record"
    assert by_id["checks"]["not_modern"]["question"] == "Could it be modern?"
    assert by_id["explanations"]["modern"]["label"] == "Modern feature"
    assert by_id["mention_kinds"]["video"] == {"id": "video", "label": "Video"}
    assert by_id["record_categories"]["designation"] == {
        "id": "designation",
        "label": "Designations",
        "colour": "#ff2f99",
    }


def test_layers(meta: dict) -> None:
    layers = meta["layers"]
    assert list(layers) == ["views", "dem", "overlays", "initial_view"]
    assert [view["id"] for view in layers["views"]][:7] == [
        "composite",
        "local_relief",
        "sky_view",
        "multi_shade",
        "slope",
        "openness",
        "raking",
    ]
    composite = layers["views"][0]
    assert composite["tiles"][0].startswith("/tiles/lidar/composite/{z}/{x}/{y}.png?v=")
    assert (composite["bounds"], composite["default"]) == (None, False)
    raking = layers["views"][6]
    assert set(raking) == {
        "id",
        "title",
        "group",
        "type",
        "description",
        "attribution",
        "licence",
        "licence_url",
        "reuse",
    }
    assert layers["dem"]["encoding"] == "terrarium"
    assert [overlay["type"] for overlay in layers["overlays"]] == [
        "openmaptiles",
        "records",
        "findings",
        "coverage",
    ]
    assert set(layers["overlays"][2]) == {"id", "title", "type"}, "findings come through the API, not tiles"
    assert set(layers["overlays"][3]) == {"id", "title", "type"}
    assert layers["initial_view"] == {"center": [-1.8542, 51.4286], "zoom": 14}


def test_sources_is_empty_until_something_is_ingested(meta: dict) -> None:
    assert meta["sources"] == []


@pytest.fixture
def sources(db: Session) -> None:
    common = {"licence": "OGL v3.0", "access": "bulk", "reuse": "open"}
    db.add_all(
        [
            Source(
                key="nhle-scheduled",
                name="Scheduled monuments",
                publisher="Historic England",
                attribution="© Historic England",
                homepage="https://historicengland.org.uk/listing/the-list/",
                category="designation",
                record_count=19_900,
                **common,
            ),
            Source(
                key="fresh",
                name="Not ingested yet",
                publisher="Someone",
                attribution="© Someone",
                category="monument",
                **common,
            ),
            Source(
                key="switched-off",
                name="Disabled source",
                publisher="Nobody",
                attribution="none",
                category="find",
                enabled=False,
                **common,
            ),
        ]
    )
    db.commit()


def test_sources_lists_enabled_sources_with_attribution(sources: None, client: TestClient) -> None:
    """Each source carries what showing or copying its records needs, reuse class included (Decision 0004)."""
    listed = client.get("/api/v1/meta").json()["sources"]
    assert listed == [
        {
            "key": "fresh",
            "name": "Not ingested yet",
            "publisher": "Someone",
            "licence": "OGL v3.0",
            "licence_url": None,
            "attribution": "© Someone",
            "reuse": "open",
            # A row with no label or credit of its own shows its full terms.
            "licence_label": "OGL v3.0",
            "credit": "© Someone",
            "homepage": None,
            "coverage": None,
            "category": "monument",
            "access": "bulk",
            "record_count": 0,
            "last_ingest_at": None,
        },
        {
            "key": "nhle-scheduled",
            "name": "Scheduled monuments",
            "publisher": "Historic England",
            "licence": "OGL v3.0",
            "licence_url": None,
            "attribution": "© Historic England",
            "reuse": "open",
            "licence_label": "OGL v3.0",
            "credit": "© Historic England",
            "homepage": "https://historicengland.org.uk/listing/the-list/",
            "coverage": None,
            "category": "designation",
            "access": "bulk",
            "record_count": 19_900,
            "last_ingest_at": None,
        },
    ]


def test_meta_and_the_sources_list_describe_a_source_the_same_way(sources: None, client: TestClient) -> None:
    assert client.get("/api/v1/meta").json()["sources"] == client.get("/api/v1/sources").json()


def test_notices(meta: dict) -> None:
    notices = meta["notices"]
    assert list(notices) == ["field_visit", "field_visit_16_17", "sensitivity", "find_reporting"]
    assert list(notices["field_visit"]) == ["england", "scotland", "wales", "northern_ireland"]
    for nation, lines in notices["field_visit"].items():
        assert lines == list(vocab.FIELD_VISIT_NOTICES[vocab.Nation(nation)])
        assert len(lines) >= 4
        assert all(isinstance(line, str) and line.endswith(".") for line in lines)
    assert notices["field_visit_16_17"] == vocab.FIELD_VISIT_NOTICE_16_17
    assert "adult" in notices["field_visit_16_17"]
    assert "one-kilometre" in notices["sensitivity"]
    assert "protected" in notices["sensitivity"]


def test_meta_needs_no_session_and_no_client_header(app) -> None:
    bare = TestClient(app, base_url="https://testserver")
    assert bare.get("/api/v1/meta").status_code == 200


def test_meta_is_described_in_the_openapi_schema(client: TestClient) -> None:
    schema = client.get("/api/openapi.json").json()
    operation = schema["paths"]["/api/v1/meta"]["get"]
    assert operation["operationId"] == "meta_get_meta"
    assert operation["responses"]["200"]["content"]["application/json"]["schema"] == {
        "$ref": "#/components/schemas/Meta"
    }
    auth = schema["components"]["schemas"]["AuthInfo"]
    assert list(auth["properties"]) == ["providers", "dev_login", "age_bands", "terms"]
    assert auth["properties"]["providers"]["items"] == {"$ref": "#/components/schemas/Provider"}
    assert list(schema["components"]["schemas"]["Provider"]["properties"]) == ["id", "label", "enabled"]
    assert "tiles" not in schema["components"]["schemas"]["FindingsOverlay"]["properties"]
    views = schema["components"]["schemas"]["Layers"]["properties"]["views"]["items"]
    assert {ref["$ref"].rsplit("/", 1)[-1] for ref in views["oneOf"]} == {"RasterView", "RakingView"}
    assert views["discriminator"]["propertyName"] == "type"


# --------------------------------------------------------------------------
# What the welcome step, the map and the find notice need from the server
# --------------------------------------------------------------------------


def test_meta_says_whether_the_development_sign_in_is_on(
    client: TestClient, app, env: Callable[..., None]
) -> None:
    # The tests run with it on (conftest.py), as `POST /auth/dev-login` is.
    assert client.get("/api/v1/meta").json()["auth"]["dev_login"] is True
    env(DEV_LOGIN="false")
    assert client.get("/api/v1/meta").json()["auth"]["dev_login"] is False
    env(DEV_LOGIN="true", ENV="dev")
    assert client.get("/api/v1/meta").json()["auth"]["dev_login"] is True


@pytest.mark.parametrize(
    ("min_age", "bands"), [("16", ["16_17", "18_plus"]), ("17", ["18_plus"]), ("18", ["18_plus"])]
)
def test_meta_lists_the_age_bands_the_welcome_step_accepts(
    client: TestClient, env: Callable[..., None], min_age: str, bands: list[str]
) -> None:
    env(MIN_AGE=min_age)
    assert client.get("/api/v1/meta").json()["auth"]["age_bands"] == bands


def test_meta_gives_the_contributor_terms_from_settings(client: TestClient, env: Callable[..., None]) -> None:
    terms = client.get("/api/v1/meta").json()["auth"]["terms"]
    assert terms["url"] == "/about#terms"
    assert vocab.CONTRIBUTION_LICENCE in terms["summary"]
    assert "16" in terms["summary"]
    env(TERMS_SUMMARY="Be kind.", TERMS_URL="https://example.org/terms")
    assert client.get("/api/v1/meta").json()["auth"]["terms"] == {
        "summary": "Be kind.",
        "url": "https://example.org/terms",
    }


def test_each_feature_class_carries_the_level_a_new_finding_starts_at(meta: dict) -> None:
    levels = {item["id"]: item["sensitivity"] for item in meta["vocab"]["feature_classes"]}
    assert levels == {
        item.id.value: sensitivity.default_sensitivity(item.id).value for item in vocab.FEATURE_CLASSES
    }
    assert levels["round_barrow"] == "protected"
    assert levels["enclosure"] == "open"


def test_each_nation_has_its_route_for_reporting_a_find(meta: dict) -> None:
    routes = meta["notices"]["find_reporting"]
    assert list(routes) == ["england", "scotland", "wales", "northern_ireland"]
    assert routes["england"]["scheme"] == "Portable Antiquities Scheme"
    assert routes["wales"]["scheme"] == "Portable Antiquities Scheme in Wales"
    assert routes["scotland"]["scheme"] == "Treasure Trove Scotland"
    # Northern Ireland has no Portable Antiquities Scheme.
    assert "Portable Antiquities" not in routes["northern_ireland"]["text"]
    for nation, route in routes.items():
        info = vocab.FIND_REPORTING[vocab.Nation(nation)]
        assert route == {"scheme": info.scheme, "url": info.url, "text": info.text}
        assert route["url"] is None or route["url"].startswith("https://")
        assert route["text"].endswith(".")


def test_meta_may_be_cached_by_anyone_for_a_short_while(client: TestClient) -> None:
    assert client.get("/api/v1/meta").headers["cache-control"] == "public, max-age=300"


def test_each_next_step_says_what_meets_it(meta: dict) -> None:
    rules = {rule["id"]: rule for rule in meta["vocab"]["next_steps"]}
    assert list(rules) == list(vocab.NextStepCode)
    second_looks = {code for code, rule in rules.items() if rule["met_by"] == "second_look"}
    assert second_looks == {
        "need_observers",
        "need_class_agreement",
        "need_check",
        "need_trusted_review",
        "look_at_new_part",
    }
    for code in second_looks:
        assert rules[code]["evidence_kinds"] == []
    strand = rules["need_strand"]
    assert strand["evidence_kinds"] == ["lidar_view", "aerial", "historic_map", "record_link", "document"]
    assert (strand["record_relations"], strand["stance"]) == (["part_of", "related"], "supports")
    ground = rules["need_ground"]
    assert ground["evidence_kinds"] == ["photo", "field_visit", "geophysics", "excavation"]
    assert (ground["outcome"], ground["needs_verification"]) == ("supports", False)
    official = rules["need_official"]
    assert official["evidence_kinds"] == ["her_record", "designation", "publication"]
    assert official["needs_verification"] is True
    # tests/confidence/test_step_rules.py holds these to the engine.
    assert [rules[code]["endorsement"] for code in ("need_strand", "need_ground", "need_official")] == [
        "if_added_by_finder",
        "unless_added_by_trusted_other",
        "not_needed",
    ]


def test_the_next_step_kinds_are_the_engine_s_strands(meta: dict) -> None:
    """Each kind listed for a step is one whose strand the engine counts for it."""
    rules = {rule["id"]: rule for rule in meta["vocab"]["next_steps"]}
    strands = {kind: vocab.strand_for(kind, vocab.Relation.RELATED) for kind in vocab.EvidenceKind}
    assert {strands[kind] for kind in rules["need_strand"]["evidence_kinds"]} == set(vocab.DESK_STRANDS)
    assert {strands[kind] for kind in rules["need_ground"]["evidence_kinds"]} == {
        vocab.Strand.GROUND,
        vocab.Strand.SURVEY,
    }
    assert {strands[kind] for kind in rules["need_official"]["evidence_kinds"]} == {vocab.Strand.OFFICIAL}


def test_meta_says_where_the_one_metre_data_starts_and_whether_the_overview_is_built(meta: dict) -> None:
    assert meta["terrain"] == {
        "fine_minzoom": 13,
        "catalogue_tiles": 5877,
        "mirrored_tiles": 0,
        "overview": {"built": False, "built_at": None, "tiles": 0, "covers_mirror": True},
    }


def test_each_evidence_kind_says_whether_it_is_a_follow_up(meta: dict) -> None:
    """From the sets `followup_logged` is recorded by, which are the engine's field and official strands."""
    kinds = {item["id"]: item["follow_up"] for item in meta["vocab"]["evidence_kinds"]}
    assert {kind for kind, value in kinds.items() if value == "field"} == findings.FIELD_KINDS
    assert {kind for kind, value in kinds.items() if value == "official"} == findings.OFFICIAL_KINDS
    # The same sets the confidence engine counts towards Checked on the ground and On record.
    for kind, value in kinds.items():
        strand = vocab.EVIDENCE_STRANDS[vocab.EvidenceKind(kind)]
        expected = (
            "field"
            if strand in confidence.FIELD_STRANDS
            else "official"
            if strand is vocab.Strand.OFFICIAL
            else "none"
        )
        assert value == expected, kind
    assert kinds["aerial"] == "none"


def test_the_ladder_numbers_are_the_engine_s_own(meta: dict) -> None:
    """Every threshold the engine uses is stated once, with the engine's value, and so are the weights."""
    ladder = meta["ladder"]
    # Every role's weight, so the guide needn't know that moderators and admins count as trusted.
    assert ladder["weights"] == {role.value: vocab.role_weight(role) for role in vocab.Role}
    assert ladder["weights"] == {"member": 1.0, "trusted": 1.5, "expert": 3.0, "moderator": 1.5, "admin": 1.5}
    stated = {
        "seen_weight": ladder["seen"]["weight"],
        "seen_observers": ladder["seen"]["observers"],
        "seen_ratio": ladder["seen"]["ratio"],
        "corroborating_strands": ladder["corroborated"]["strands"],
        "class_agreement": ladder["corroborated"]["class_agreement"],
        "class_support": ladder["corroborated"]["class_support"],
        "class_people": ladder["corroborated"]["class_people"],
        "check_weight": ladder["probable"]["check_weight"],
        "check_margin": ladder["probable"]["check_margin"],
        "probable_seen_without_reviewer": ladder["probable"]["seen_without_reviewer"],
        "endorsement_weight": ladder["evidence"]["endorsement_weight"],
        "known_weight": ladder["evidence"]["known_weight"],
        "disputed_weight": ladder["disputed"]["weight"],
        "disputed_ratio_low": ladder["disputed"]["ratio_low"],
        "disputed_ratio_high": ladder["disputed"]["ratio_high"],
        "ruled_out_unseen": ladder["ruled_out"]["unseen"],
        "ruled_out_ratio": ladder["ruled_out"]["ratio"],
        "ruled_out_explanation": ladder["ruled_out"]["explanation"],
    }
    # A threshold added to the engine fails here until the ladder states it.
    assert set(stated) == {field.name for field in dataclasses.fields(confidence.Thresholds)}
    assert stated == dataclasses.asdict(confidence.THRESHOLDS)


def test_the_ladder_follows_the_engine_when_a_threshold_moves(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Read from the engine at request time, not copied: a tuned threshold reaches `/meta`."""
    tuned = dataclasses.replace(confidence.THRESHOLDS, seen_weight=2.5, probable_seen_without_reviewer=8.0)
    monkeypatch.setattr(confidence, "THRESHOLDS", tuned)
    monkeypatch.setattr(meta_service, "THRESHOLDS", tuned)
    ladder = client.get("/api/v1/meta").json()["ladder"]
    assert (ladder["seen"]["weight"], ladder["probable"]["seen_without_reviewer"]) == (2.5, 8.0)


def test_limits_give_the_profile_caps_the_terrain_service_holds(meta: dict) -> None:
    from fieldclub.terrain import service as terrain_service

    assert meta["limits"]["profile"] == {
        "max_points": terrain_service.MAX_PROFILE_VERTICES,
        "max_samples": terrain_service.MAX_PROFILE_SAMPLES,
    }


def test_limits_give_the_scan_limits_the_squares_service_checks(meta: dict) -> None:
    from fieldclub.services import squares

    assert meta["limits"]["scan"] == {
        "max_exclude": squares.MAX_EXCLUDE,
        "max_seconds": squares.MAX_SECONDS,
        "max_findings": squares.MAX_FINDINGS,
        "max_coverage_km2": squares.MAX_COVERAGE_KM2,
    }


def test_only_the_classes_that_run_along_the_ground_invite_a_line(meta: dict) -> None:
    lines = {item["id"] for item in meta["vocab"]["feature_classes"] if item["draws_as_line"]}
    assert lines == {"linear", "trackway", "road"}


def test_limits_give_the_longest_search_and_how_the_records_map_is_drawn(meta: dict) -> None:
    """Each from the server's own constant. The map's two are served one deploy before the
    interface reads them, since an older server would leave its style nothing to use."""
    from fieldclub.services import record_tiles, records

    assert meta["limits"]["records"] == {
        "query_max_chars": records.MAX_QUERY_CHARS,
        "features_from_zoom": record_tiles.FEATURES_FROM_ZOOM,
        "square_precision_m": records.SQUARE_PRECISION_M,
    }
    assert (record_tiles.FEATURES_FROM_ZOOM, records.SQUARE_PRECISION_M) == (12, 1000)


def test_limits_give_the_points_that_make_a_member_eligible_for_trusted(meta: dict) -> None:
    from fieldclub.services import reputation

    assert meta["limits"]["moderation"] == {"trusted_at_points": reputation.TRUSTED_AT}


def test_roles_are_named_and_explained_in_the_words_the_interface_showed(meta: dict) -> None:
    by_id = {role["id"]: role for role in meta["vocab"]["roles"]}
    assert [role["id"] for role in meta["vocab"]["roles"]] == list(vocab.Role)
    assert by_id["expert"]["label"] == "Archaeologist"
    assert by_id["trusted"]["hint"] == (
        "Trusted by a moderator after earning fifty points. Their checks count for more."
    )
    assert by_id["member"]["hint"] == "Someone who has joined OpenAntiquity."
    assert by_id["moderator"]["hint"] == "Looks after reports and protected places."


def test_the_trusted_hint_says_fifty_by_hand_so_the_number_must_stay_fifty() -> None:
    from fieldclub.services import reputation

    hint = next(info.description for info in vocab.ROLES if info.id is vocab.Role.TRUSTED)
    assert reputation.TRUSTED_AT == 50, (
        f"reputation.TRUSTED_AT is {reputation.TRUSTED_AT}: the trusted role's hint in vocab.ROLES says "
        f"'fifty' by hand ({hint!r}), so change the hint too"
    )
    assert "fifty" in hint


def test_activity_groups_name_every_kind_the_feed_lists_in_the_words_the_filter_showed(meta: dict) -> None:
    groups = meta["vocab"]["activity_groups"]
    assert [group["id"] for group in groups] == [
        "findings",
        "steps",
        "looks",
        "evidence",
        "comments",
        "mentions",
        "investigations",
    ]
    by_id = {group["id"]: group for group in groups}
    assert by_id["findings"] == {
        "id": "findings",
        "label": "Findings marked, drawn further or handed on",
        "kinds": ["finding_created", "shape_extended", "keeper_changed"],
    }
    assert by_id["steps"]["label"] == "Steps and states"
    assert by_id["steps"]["kinds"] == ["tier_changed", "state_changed"]
    assert by_id["evidence"]["kinds"] == ["evidence_added", "followup_logged"]
    listed = [kind for group in groups for kind in group["kinds"]]
    assert len(listed) == len(set(listed))
    # The feed lists every kind but the ones that are only ever a notification to one person.
    assert set(listed) == set(vocab.ActivityKind) - vocab.NOTIFICATION_ONLY_KINDS


def test_moderation_targets_are_named_three_ways_in_the_words_the_interface_showed(meta: dict) -> None:
    targets = meta["vocab"]["moderation_targets"]
    assert [target["id"] for target in targets] == list(vocab.ReportTarget)
    by_id = {target["id"]: target for target in targets}
    assert by_id["comment"] == {
        "id": "comment",
        "label": "Comment",
        "phrase": "a comment",
        "this_phrase": "this comment",
    }
    assert by_id["evidence"]["phrase"] == "a piece of evidence"
    assert by_id["user"] == {
        "id": "user",
        "label": "Person",
        "phrase": "a person",
        "this_phrase": "this person",
    }
    assert by_id["investigation"]["this_phrase"] == "this investigation"


def test_moderation_actions_and_report_outcomes_say_what_a_moderator_did(meta: dict) -> None:
    actions = meta["vocab"]["moderation_actions"]
    assert [action["id"] for action in actions] == list(vocab.ModerationActionKind)
    by_id = {action["id"]: action["label"] for action in actions}
    assert by_id["hide"] == "hid"
    assert by_id["unhide"] == "showed again"
    assert by_id["unban"] == "lifted the ban on"
    assert by_id["remove_marking"] == "took back the marking of"
    assert by_id["resolve_report"] == "resolved a report on"
    assert meta["vocab"]["report_outcomes"] == [
        {"id": "upheld", "label": "upheld a report on"},
        {"id": "dismissed", "label": "dismissed a report on"},
    ]


def test_stances_outcomes_and_credits_are_named_in_the_words_the_interface_showed(meta: dict) -> None:
    from fieldclub.services.confidence import CreditKind

    v = meta["vocab"]
    assert [(item["id"], item["label"]) for item in v["stances"]] == [
        ("supports", "Supports it"),
        ("neutral", "Neither way"),
        ("contradicts", "Counts against it"),
    ]
    assert [(item["id"], item["label"]) for item in v["outcomes"]] == [
        ("supports", "Found it"),
        ("inconclusive", "Couldn't tell"),
        ("contradicts", "Found nothing there"),
    ]
    assert [item["id"] for item in v["stances"]] == list(vocab.Stance)
    assert [item["id"] for item in v["outcomes"]] == list(vocab.Outcome)
    assert [item["id"] for item in v["credit_kinds"]] == list(CreditKind)
    credits = {item["id"]: item["label"] for item in v["credit_kinds"]}
    assert credits["saw_it"] == "can see it"
    assert credits["could_not_see"] == "can't see it"
    assert credits["unsure"] == "isn't sure"
    assert credits["verified"] == "verified a record"


def test_point_reasons_say_where_each_kind_of_award_came_from_in_the_words_the_interface_showed(
    meta: dict,
) -> None:
    from fieldclub.services import moderation, reputation

    by_id = {item["id"]: item["label"] for item in meta["vocab"]["point_reasons"]}
    about = {item["id"]: item["about"] for item in meta["vocab"]["point_reasons"]}
    assert about["tier_seen"] == "Their finding reached Seen by others"
    assert about["evidence_endorsed"] == "Two people endorsed evidence they added"
    assert about["known_record"] == "Their finding matched a known record"
    assert about["observation_corroborated"] == "Their second look agreed with how it turned out"
    assert about["observation_ruled_out"] == "Their second look agreed that it was explained"
    assert about["second_looks"] == "Their second looks agreed with how findings turned out"
    assert by_id["tier_seen"] == "Your finding reached Seen by others"
    assert by_id["tier_confirmed"] == "Your finding reached On record"
    assert by_id["evidence_endorsed"] == "Two people endorsed evidence you added"
    assert by_id["known_record"] == "Your finding matched a known record"
    assert by_id["observation_corroborated"] == "Your second look agreed with how it turned out"
    assert by_id["observation_ruled_out"] == "Your second look agreed that it was explained"
    assert by_id["second_looks"] == "Your second looks agreed with how findings turned out"
    # Every reason an award is written with has words, the evidence ones by their kind.
    written = {reputation.tier_reason(tier) for tier in reputation.TIER_POINTS}
    written |= {
        reputation.KNOWN_RECORD,
        reputation.OBSERVATION_CORROBORATED,
        reputation.OBSERVATION_RULED_OUT,
        moderation.SECOND_LOOKS,
        reputation.EVIDENCE_ENDORSED,
    }
    assert set(by_id) == written
    assert reputation.evidence_reason(12) == f"{reputation.EVIDENCE_ENDORSED}_12"


def test_help_kinds_name_each_kind_of_helper_in_the_words_the_interface_showed(meta: dict) -> None:
    listed = meta["vocab"]["help_kinds"]
    # Second looks, then each desk strand in the vocabulary's order, then the field and official work.
    assert [item["id"] for item in listed] == [
        "second_look",
        "lidar",
        "aerial",
        "historic_map",
        "records",
        "literature",
        "need_ground",
        "need_official",
    ]
    assert all(set(item) == {"id", "name", "line"} for item in listed)
    by_id = {item["id"]: item for item in listed}
    assert by_id["historic_map"]["name"] == "Map detectives"
    assert (
        by_id["historic_map"]["line"] == "Map detectives check old maps for a feature drawn or named there."
    )
    assert by_id["need_ground"]["name"] == "Field walkers"
    assert by_id["second_look"]["name"] == "Second looks"
    # Every strand a desk finding can lack has a helper.
    assert {item["id"] for item in listed} >= {strand.value for strand in vocab.DESK_STRANDS}
