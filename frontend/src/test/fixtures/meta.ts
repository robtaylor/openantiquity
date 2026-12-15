import type { Meta, NextStepRule, RasterView, Vocab } from "../../api/meta.js";

/**
 * A stand-in for `GET /api/v1/meta`, used by tests and by `VITE_USE_FIXTURES=1`
 * to run the app with no backend.
 *
 * The vocabulary mirrors `backend/src/fieldclub/vocab.py`, and the layer ids,
 * titles and descriptions mirror `backend/src/fieldclub/layers.py`, both as of
 * November 2026. The catalogue has the shape the backend serves, but its
 * tiles come from public services that work with no backend running:
 *
 * - LIDAR views use the Environment Agency's hillshade WMS. Every LIDAR view
 *   shows that one hillshade until the backend renders the real styles. The
 *   service is slow at times and now and then leaves a tile unanswered.
 * - The elevation source is the Terrarium tile set on AWS Open Data.
 * - The map view is the OpenStreetMap standard layer.
 * - The layers other publishers serve (two hillshades, a satellite picture
 *   and two geology maps) are as the backend's catalogue sends them, word
 *   for word, as read from `GET /meta` on 28 November 2026.
 * - The overlay is OpenFreeMap's OpenMapTiles build.
 *
 * Records tiles and the findings endpoint keep their contract paths, which
 * answer nothing until the backend is running.
 *
 * Each class's `sensitivity` follows `PROTECTED_CLASSES` in vocab.py.
 */

const EA_ATTRIBUTION = "© Environment Agency copyright and/or database right 2022. All rights reserved.";

const DEM_ATTRIBUTION =
  "Elevation: Mapzen terrain tiles on AWS Open Data, from Environment Agency LIDAR and other open sources.";

// Attribution may carry links, as map attribution conventionally does. These two
// are the strings the backend's catalogue serves.
const OSM_ATTRIBUTION = '© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors';
const OPENFREEMAP_ATTRIBUTION =
  '<a href="https://openfreemap.org">OpenFreeMap</a> ' +
  '<a href="https://www.openmaptiles.org/">© OpenMapTiles</a> ' +
  'Data from <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>';

/**
 * The WMS is asked for 512 px images on Web Mercator tile bounds. Requests of
 * that size bypass its tile cache, which is slow to fill, and are rendered
 * directly in about a second. Below zoom 10 a single image covers too much
 * one-metre data to render in time.
 */
const EA_HILLSHADE_TILES = [
  "https://environment.data.gov.uk/spatialdata/lidar-composite-digital-terrain-model-dtm-1m/wms" +
    "?service=WMS&version=1.3.0&request=GetMap&layers=Lidar_Composite_Hillshade_DTM_1m&styles=" +
    "&format=image/png&transparent=true&crs=EPSG:3857&width=512&height=512&bbox={bbox-epsg-3857}",
];

/** The licence every LIDAR view and the elevation are under, as the backend's catalogue names it. */
const OGL = {
  licence: "Open Government Licence v3.0",
  licence_url: "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
  reuse: "open",
} as const;

/** OpenStreetMap's data licence, for the standard map and the overlay. */
const ODBL = {
  licence: "Open Database License 1.0",
  licence_url: "https://www.openstreetmap.org/copyright",
  reuse: "share_alike",
} as const;

function lidarView(id: string, title: string, description: string, isDefault = false): RasterView {
  return {
    ...OGL,
    id,
    title,
    description,
    group: "lidar",
    type: "raster",
    tiles: EA_HILLSHADE_TILES,
    tile_size: 512,
    minzoom: 10,
    maxzoom: 16,
    attribution: EA_ATTRIBUTION,
    bounds: [-7.11, 49.85, 2.09, 55.88],
    ...(isDefault ? { default: true } : {}),
  };
}

/** A next step that a second look meets, and nothing else. */
function secondLookRule(id: string, label: string, description: string): NextStepRule {
  return {
    id,
    label,
    description,
    met_by: "second_look",
    evidence_kinds: [],
    record_relations: [],
    outcome: null,
    stance: null,
    endorsement: "not_needed",
    needs_verification: false,
  };
}

const vocab: Vocab = {
  feature_classes: [
    {
      id: "enclosure",
      label: "Enclosure",
      hint: "A patch of ground with a bank, a ditch or both running round it.",
      fish_term: "ENCLOSURE",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "hillfort",
      label: "Hillfort",
      hint: "A hilltop ringed by one or more big banks and ditches, usually Iron Age.",
      fish_term: "HILLFORT",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "round_barrow",
      label: "Round barrow or mound",
      hint: "A round burial mound, often with a ditch circling it, usually Bronze Age.",
      fish_term: "ROUND BARROW",
      sensitivity: "protected",
      draws_as_line: false,
    },
    {
      id: "long_barrow",
      label: "Long barrow",
      hint: "A long, low burial mound from the Neolithic, often with a ditch down each side.",
      fish_term: "LONG BARROW",
      sensitivity: "protected",
      draws_as_line: false,
    },
    {
      id: "hut_circle",
      label: "Hut circle",
      hint: "A low ring a few metres across, left by the wall of a prehistoric round house.",
      fish_term: "HUT CIRCLE",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "settlement",
      label: "Settlement earthworks",
      hint: "The bumps and hollows left by the houses, yards and lanes of an abandoned village or farm.",
      fish_term: "SETTLEMENT",
      sensitivity: "protected",
      draws_as_line: false,
    },
    {
      id: "building",
      label: "Building or ruin",
      hint: "The footprint, walls or foundations of a house, barn, chapel or other building, standing or fallen.",
      fish_term: "BUILDING",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "field_system",
      label: "Field system",
      hint: "A pattern of old field edges, seen as low banks, ditches or steps in a slope.",
      fish_term: "FIELD SYSTEM",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "ridge_and_furrow",
      label: "Ridge and furrow",
      hint: "Long parallel ridges, like corduroy, left by medieval and later ploughing.",
      fish_term: "RIDGE AND FURROW",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "linear",
      label: "Linear bank or ditch",
      hint: "A single bank or ditch running across country, such as an old boundary.",
      fish_term: "LINEAR EARTHWORK",
      sensitivity: "open",
      draws_as_line: true,
    },
    {
      id: "trackway",
      label: "Trackway or hollow way",
      hint: "An old route worn into the ground by feet, hooves and wheels, often a sunken lane.",
      fish_term: "TRACKWAY",
      sensitivity: "open",
      draws_as_line: true,
    },
    {
      id: "road",
      label: "Road",
      hint: "A built road, often straight and raised on a bank, such as a Roman road.",
      fish_term: "ROAD",
      sensitivity: "open",
      draws_as_line: true,
    },
    {
      id: "moat",
      label: "Moat",
      hint: "A wide ditch, once full of water, round the island where a house stood.",
      fish_term: "MOAT",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "motte",
      label: "Motte or castle earthwork",
      hint: "A steep man-made mound or ring of bank built for an early castle.",
      fish_term: "MOTTE",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "platform",
      label: "Platform",
      hint: "A levelled patch cut into a slope or built out from it, where a building once stood.",
      fish_term: "BUILDING PLATFORM",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "pond",
      label: "Pond or water management",
      hint: "Ponds, dams and channels made to hold or move water, such as fishponds and water meadows.",
      fish_term: "POND",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "pit",
      label: "Pit or quarry",
      hint: "A hollow or cluster of hollows left by digging for stone, chalk, clay or ore.",
      fish_term: "EXTRACTIVE PIT",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "industrial",
      label: "Industrial",
      hint: "Remains of industry, such as spoil heaps, kilns, tramways and mine workings.",
      fish_term: "INDUSTRIAL SITE",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "military",
      label: "Military",
      hint: "Remains of defence or training, such as trenches, gun positions and airfields.",
      fish_term: "MILITARY INSTALLATION",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "ritual",
      label: "Ritual monument",
      hint: "A prehistoric ceremonial site, such as a henge, a stone circle or a cursus.",
      fish_term: "RELIGIOUS RITUAL AND FUNERARY",
      sensitivity: "protected",
      draws_as_line: false,
    },
    {
      id: "garden",
      label: "Garden earthworks",
      hint: "Terraces, mounds, ponds and paths left by a formal garden that has gone.",
      fish_term: "GARDEN",
      sensitivity: "open",
      draws_as_line: false,
    },
    {
      id: "unknown",
      label: "Not sure",
      hint: "You can see something but can't say what it is. Other people can help work it out.",
      fish_term: "SITE",
      sensitivity: "open",
      draws_as_line: false,
    },
  ],
  periods: [
    {
      id: "prehistoric",
      label: "Prehistoric",
      hint: "Before AD 43, when you can't say which part",
    },
    {
      id: "neolithic",
      label: "Neolithic",
      hint: "4000 to 2500 BC",
    },
    {
      id: "bronze_age",
      label: "Bronze Age",
      hint: "2500 to 800 BC",
    },
    {
      id: "iron_age",
      label: "Iron Age",
      hint: "800 BC to AD 43",
    },
    {
      id: "roman",
      label: "Roman",
      hint: "AD 43 to 410",
    },
    {
      id: "early_medieval",
      label: "Early medieval",
      hint: "AD 410 to 1066",
    },
    {
      id: "medieval",
      label: "Medieval",
      hint: "1066 to 1540",
    },
    {
      id: "post_medieval",
      label: "Post-medieval",
      hint: "1540 to 1901",
    },
    {
      id: "modern",
      label: "Modern",
      hint: "1901 to today",
    },
    {
      id: "unknown",
      label: "Not sure",
      hint: "No guess at a date",
    },
  ],
  evidence_kinds: [
    {
      id: "lidar_view",
      label: "LIDAR view",
      strand: "lidar",
      group: "desk",
      hint: "Another LIDAR view that shows it, in a different style or with the light from another side.",
      follow_up: "none",
    },
    {
      id: "aerial",
      label: "Aerial photo",
      strand: "aerial",
      group: "desk",
      hint: "An aerial or satellite photo that shows it, as a mark in a crop, in bare soil or in shadow.",
      follow_up: "none",
    },
    {
      id: "historic_map",
      label: "Old map",
      strand: "historic_map",
      group: "desk",
      hint: "An old map that draws or names it, such as a first edition Ordnance Survey sheet.",
      follow_up: "none",
    },
    {
      id: "record_link",
      label: "Heritage record",
      strand: "records",
      group: "desk",
      hint: "A link to an existing record of the same site or one connected to it.",
      follow_up: "none",
    },
    {
      id: "document",
      label: "Book or report",
      strand: "literature",
      group: "desk",
      hint: "A book, article or report that mentions it.",
      follow_up: "none",
    },
    {
      id: "photo",
      label: "Ground photo",
      strand: "ground",
      group: "field",
      hint: "A photograph taken standing at the site.",
      follow_up: "field",
    },
    {
      id: "field_visit",
      label: "Site visit",
      strand: "ground",
      group: "field",
      hint: "Notes from someone who has been to look, with the landowner's permission.",
      follow_up: "field",
    },
    {
      id: "geophysics",
      label: "Geophysical survey",
      strand: "survey",
      group: "field",
      hint: "A survey that maps what lies under the surface without digging, such as magnetometry.",
      follow_up: "field",
    },
    {
      id: "excavation",
      label: "Excavation",
      strand: "survey",
      group: "field",
      hint: "A dig by archaeologists that tested what's there.",
      follow_up: "field",
    },
    {
      id: "her_record",
      label: "HER entry",
      strand: "official",
      group: "official",
      hint: "An entry in a Historic Environment Record, the local list of known sites.",
      follow_up: "official",
    },
    {
      id: "designation",
      label: "Designation",
      strand: "official",
      group: "official",
      hint: "Legal protection, such as being scheduled as an ancient monument.",
      follow_up: "official",
    },
    {
      id: "publication",
      label: "Publication",
      strand: "official",
      group: "official",
      hint: "A published account in a journal, a monograph or a report series.",
      follow_up: "official",
    },
  ],
  tiers: [
    {
      id: "spotted",
      label: "Spotted",
      description: "One person has marked it.",
      base_score: 10,
    },
    {
      id: "seen",
      label: "Seen by others",
      description: "At least two other people can see it too, and few can't.",
      base_score: 30,
    },
    {
      id: "corroborated",
      label: "Corroborated",
      description:
        "It shows up in two more kinds of evidence, such as an aerial photo and an old map, and people agree what it is.",
      base_score: 50,
    },
    {
      id: "probable",
      label: "Probable",
      description:
        "Reviewers have ruled out modern, natural and data-processing explanations, and an experienced reviewer or many other people can see it.",
      base_score: 70,
    },
    {
      id: "ground_checked",
      label: "Checked on the ground",
      description: "Someone has visited or surveyed it and what they found supports it.",
      base_score: 85,
    },
    {
      id: "confirmed",
      label: "On record",
      description: "A Historic Environment Record, a designation or a publication now includes it.",
      base_score: 100,
    },
  ],
  states: [
    {
      id: "open",
      label: "Open",
      description: "Still being looked at.",
    },
    {
      id: "known",
      label: "Matches a known record",
      description: "It's the same thing as an existing heritage record, which is linked from the finding.",
    },
    {
      id: "disputed",
      label: "Disputed",
      description: "People or evidence disagree about it.",
    },
    {
      id: "ruled_out",
      label: "Explained",
      description: "Most people can't see it, or it turned out to be modern, natural or a fault in the data.",
    },
    {
      id: "withdrawn",
      label: "Withdrawn",
      description: "The finder took it back.",
    },
  ],
  checks: [
    {
      id: "not_modern",
      question: "Could it be modern?",
      hint: "Drains, pipelines, golf bunkers, vehicle tracks and recent field edges can all look old in LIDAR.",
    },
    {
      id: "not_natural",
      question: "Could it be natural?",
      hint: "Old river channels, landslips, sinkholes and frost patterns make shapes that look built.",
    },
    {
      id: "not_artefact",
      question: "Could it be a fault in the data?",
      hint: "Stripes where survey flights overlap, steps at tile edges and blotches under trees come from processing, not from the ground.",
    },
  ],
  explanations: [
    {
      id: "modern",
      label: "Modern feature",
      hint: "Something recent, such as a drain, a pipeline, a bunker or a vehicle track.",
    },
    {
      id: "natural",
      label: "Natural feature",
      hint: "Shaped by water, ice or geology, not by people.",
    },
    {
      id: "artefact",
      label: "Data artefact",
      hint: "A stripe, step or blotch that comes from how the LIDAR was flown or processed.",
    },
  ],
  mention_kinds: [
    {
      id: "video",
      label: "Video",
    },
    {
      id: "article",
      label: "Article",
    },
    {
      id: "podcast",
      label: "Podcast",
    },
    {
      id: "paper",
      label: "Paper",
    },
    {
      id: "broadcast",
      label: "Broadcast",
    },
    {
      id: "social",
      label: "Social post",
    },
  ],
  record_categories: [
    {
      id: "designation",
      label: "Designations",
      colour: "#d9544d",
    },
    {
      id: "monument",
      label: "Monument records",
      colour: "#4fb3a5",
    },
    {
      id: "find",
      label: "Finds",
      colour: "#e6c84f",
    },
    {
      id: "event",
      label: "Fieldwork",
      colour: "#6ba6c9",
    },
    {
      id: "document",
      label: "Reports and publications",
      colour: "#b08fd8",
    },
    {
      id: "community",
      label: "Community data",
      colour: "#7fb069",
    },
    {
      id: "map_label",
      label: "Antiquities on old maps",
      colour: "#c9a27e",
    },
  ],
  // The backend's `confidence.STEP_RULES`, as `/meta` serves them.
  next_steps: [
    secondLookRule(
      "need_observers",
      "Second looks",
      "Look at it as the finder did and say whether you can see it too.",
    ),
    {
      id: "need_strand",
      label: "Another kind of evidence",
      description: "Check old maps, aerial photos, heritage records and reports for it.",
      met_by: "evidence",
      evidence_kinds: ["lidar_view", "aerial", "historic_map", "record_link", "document"],
      record_relations: ["part_of", "related"],
      outcome: null,
      stance: "supports",
      endorsement: "if_added_by_finder",
      needs_verification: false,
    },
    secondLookRule(
      "need_class_agreement",
      "Say what it is",
      "Look at it and say what kind of feature you think it is.",
    ),
    secondLookRule(
      "need_check",
      "Rule out the everyday",
      "Say whether it could be something modern, something natural or a quirk of the data.",
    ),
    secondLookRule(
      "need_trusted_review",
      "An experienced eye",
      "A trusted member or an archaeologist looks at it and says whether they see it.",
    ),
    {
      id: "need_ground",
      label: "Look on the ground",
      description: "Visit it with the landowner's permission, or survey it, and say what you found.",
      met_by: "evidence",
      evidence_kinds: ["photo", "field_visit", "geophysics", "excavation"],
      record_relations: [],
      outcome: "supports",
      stance: null,
      endorsement: "unless_added_by_trusted_other",
      needs_verification: false,
    },
    {
      id: "need_official",
      label: "Find it on record",
      description:
        "Find a heritage record, designation or publication that includes it, for an archaeologist to check.",
      met_by: "evidence",
      evidence_kinds: ["her_record", "designation", "publication"],
      record_relations: [],
      outcome: null,
      stance: "supports",
      endorsement: "not_needed",
      needs_verification: true,
    },
    secondLookRule(
      "look_at_new_part",
      "Look at the new part",
      "Look at what was added to a line since the last second look and say whether you can see it.",
    ),
  ],
  link_shows: [
    {
      id: "records",
      label: "Heritage records",
      description: "What a register or database of known sites holds here.",
    },
    {
      id: "historic_maps",
      label: "Old maps",
      description: "Maps of this place from the last two hundred years.",
    },
    {
      id: "aerial_photographs",
      label: "Aerial photographs",
      description: "Photographs of this place taken from the air.",
    },
    {
      id: "lidar",
      label: "LIDAR",
      description: "The shape of the ground here, from laser survey, in another viewer.",
    },
    {
      id: "photographs",
      label: "Photographs",
      description: "Photographs people have taken here on the ground.",
    },
    {
      id: "other",
      label: "Other",
      description: "Something else about this place, such as a report or a place-name.",
    },
  ],
  link_coverages: [
    {
      id: "england",
      label: "England",
    },
    {
      id: "scotland",
      label: "Scotland",
    },
    {
      id: "wales",
      label: "Wales",
    },
    {
      id: "northern_ireland",
      label: "Northern Ireland",
    },
    {
      id: "gb",
      label: "Great Britain",
    },
    {
      id: "uk",
      label: "The United Kingdom",
    },
    {
      id: "wider",
      label: "Beyond the UK too",
    },
  ],
  link_verified: [
    {
      id: "yes",
      label: "Checked",
      description: "When it was last checked, the page opened.",
    },
    {
      id: "redirect_only",
      label: "Redirects",
      description:
        "When it was last checked, the address sent the browser on to a new one, but the page it reached wasn't seen.",
    },
    {
      id: "not_tested",
      label: "Not checked",
      description: "Nobody has checked yet that it opens.",
    },
  ],
  report_reasons: [
    {
      id: "location_risk",
      label: "Puts a site at risk",
      hint: "It could lead someone to damage a site or dig or detect there.",
      due_hours: null,
    },
    {
      id: "illegal",
      label: "Illegal",
      hint: "It encourages a crime, such as metal detecting on a scheduled monument.",
      due_hours: null,
    },
    {
      id: "intimate_image",
      label: "Intimate image",
      hint: "A sexual or intimate image of someone shared without their consent.",
      due_hours: 48,
    },
    {
      id: "privacy",
      label: "Reveals personal details",
      hint: "It identifies a person, a home or a private garden, or says who owns the land.",
      due_hours: null,
    },
    {
      id: "defamation",
      label: "Untrue about a person",
      hint: "It says something untrue that harms a person's or an organisation's reputation.",
      due_hours: 48,
    },
    { id: "abuse", label: "Abusive", hint: "Harassment, threats, hate or bullying of anyone.", due_hours: null },
    {
      id: "under_age",
      label: "Under 16",
      hint: "The person behind this account seems to be younger than 16.",
      due_hours: null,
    },
    { id: "spam", label: "Spam", hint: "Advertising, or posts that have nothing to do with the map.", due_hours: null },
    {
      id: "misleading",
      label: "Deliberately false",
      hint: "Made up on purpose, such as a fake finding or a doctored picture.",
      due_hours: null,
    },
    { id: "other", label: "Something else", hint: "Tell the moderators what is wrong in the note.", due_hours: null },
  ],
  // `vocab.SENSITIVITY_LEVELS`, word for word.
  sensitivity_levels: [
    {
      id: "open",
      label: "Open",
      who_sees: "Everyone sees its exact place.",
      square_sentence: null,
      downloads: null,
      exact_for: ["signed_out", "member", "finder", "trusted", "expert", "moderator"],
    },
    {
      id: "protected",
      label: "Protected",
      who_sees: "Only people who have signed in see its exact place, and everyone else its one-kilometre square.",
      square_sentence:
        "Sites like this can attract illegal metal detecting, so its exact place is kept back. Sign in to see it.",
      downloads: "Downloads give its exact place only to its finder, trusted members, archaeologists and moderators.",
      exact_for: ["member", "finder", "trusted", "expert", "moderator"],
    },
  ],
  // `vocab.ROLES`, word for word.
  roles: [
    { id: "member", label: "Member", hint: "Someone who has joined OpenAntiquity." },
    {
      id: "trusted",
      label: "Trusted member",
      hint: "Trusted by a moderator after earning fifty points. Their checks count for more.",
    },
    { id: "expert", label: "Archaeologist", hint: "A recognised archaeologist or records officer." },
    { id: "moderator", label: "Moderator", hint: "Looks after reports and protected places." },
    { id: "admin", label: "Admin", hint: "Runs the service." },
  ],
  // `vocab.ACTIVITY_GROUPS`, word for word.
  activity_groups: [
    {
      id: "findings",
      label: "Findings marked, drawn further or handed on",
      kinds: ["finding_created", "shape_extended", "keeper_changed"],
    },
    { id: "steps", label: "Steps and states", kinds: ["tier_changed", "state_changed"] },
    { id: "looks", label: "Second looks", kinds: ["observation_added"] },
    { id: "evidence", label: "Evidence and visits", kinds: ["evidence_added", "followup_logged"] },
    { id: "comments", label: "Comments", kinds: ["comment_added"] },
    { id: "mentions", label: "Mentions", kinds: ["mention_added"] },
    { id: "investigations", label: "Investigations", kinds: ["investigation_published"] },
  ],
  // `vocab.REPORT_TARGETS`, `vocab.MODERATION_ACTIONS` and `vocab.REPORT_OUTCOMES`, word for word.
  moderation_targets: [
    { id: "finding", label: "Finding", phrase: "a finding", this_phrase: "this finding" },
    { id: "comment", label: "Comment", phrase: "a comment", this_phrase: "this comment" },
    { id: "evidence", label: "Evidence", phrase: "a piece of evidence", this_phrase: "this evidence" },
    { id: "mention", label: "Mention", phrase: "a mention", this_phrase: "this mention" },
    { id: "photo", label: "Photo", phrase: "a photo", this_phrase: "this photo" },
    { id: "user", label: "Person", phrase: "a person", this_phrase: "this person" },
    { id: "investigation", label: "Investigation", phrase: "an investigation", this_phrase: "this investigation" },
  ],
  moderation_actions: [
    { id: "hide", label: "hid" },
    { id: "unhide", label: "showed again" },
    { id: "resolve_report", label: "resolved a report on" },
    { id: "change_role", label: "changed the role of" },
    { id: "ban", label: "banned" },
    { id: "unban", label: "lifted the ban on" },
    { id: "change_sensitivity", label: "changed the level of" },
    { id: "approve_photo", label: "approved" },
    { id: "reject_photo", label: "refused" },
    { id: "remove_marking", label: "took back the marking of" },
  ],
  report_outcomes: [
    { id: "upheld", label: "upheld a report on" },
    { id: "dismissed", label: "dismissed a report on" },
  ],
  // `vocab.STANCES`, `vocab.OUTCOMES` and `confidence.CREDIT_WORDS`, word for word.
  stances: [
    { id: "supports", label: "Supports it" },
    { id: "neutral", label: "Neither way" },
    { id: "contradicts", label: "Counts against it" },
  ],
  outcomes: [
    { id: "supports", label: "Found it" },
    { id: "inconclusive", label: "Couldn't tell" },
    { id: "contradicts", label: "Found nothing there" },
  ],
  credit_kinds: [
    { id: "spotted", label: "spotted it" },
    { id: "saw_it", label: "can see it" },
    { id: "could_not_see", label: "can't see it" },
    { id: "unsure", label: "isn't sure" },
    { id: "explained", label: "explained it" },
    { id: "added_evidence", label: "added evidence" },
    { id: "endorsed", label: "endorsed evidence" },
    { id: "verified", label: "verified a record" },
  ],
  // `reputation.POINT_REASONS`, word for word.
  point_reasons: [
    { id: "tier_seen", label: "Your finding reached Seen by others", about: "Their finding reached Seen by others" },
    {
      id: "tier_corroborated",
      label: "Your finding reached Corroborated",
      about: "Their finding reached Corroborated",
    },
    { id: "tier_probable", label: "Your finding reached Probable", about: "Their finding reached Probable" },
    {
      id: "tier_ground_checked",
      label: "Your finding reached Checked on the ground",
      about: "Their finding reached Checked on the ground",
    },
    { id: "tier_confirmed", label: "Your finding reached On record", about: "Their finding reached On record" },
    {
      id: "evidence_endorsed",
      label: "Two people endorsed evidence you added",
      about: "Two people endorsed evidence they added",
    },
    { id: "known_record", label: "Your finding matched a known record", about: "Their finding matched a known record" },
    {
      id: "observation_corroborated",
      label: "Your second look agreed with how it turned out",
      about: "Their second look agreed with how it turned out",
    },
    {
      id: "observation_ruled_out",
      label: "Your second look agreed that it was explained",
      about: "Their second look agreed that it was explained",
    },
    {
      id: "second_looks",
      label: "Your second looks agreed with how findings turned out",
      about: "Their second looks agreed with how findings turned out",
    },
  ],
  // `vocab.HELP_KINDS`, word for word.
  help_kinds: [
    {
      id: "second_look",
      name: "Second looks",
      line: "Look at a finding in the view its finder used, and say whether you can see it. You're shown what they thought afterwards, so your eye stays your own.",
    },
    {
      id: "lidar",
      name: "Layer lookers",
      line: "Layer lookers check a finding in another LIDAR view, or with the light from another side.",
    },
    {
      id: "aerial",
      name: "Sky checkers",
      line: "Sky checkers look for cropmarks and shadows in aerial photos.",
    },
    {
      id: "historic_map",
      name: "Map detectives",
      line: "Map detectives check old maps for a feature drawn or named there.",
    },
    {
      id: "records",
      name: "Record matchers",
      line: "Record matchers link findings to the heritage records that already describe them.",
    },
    { id: "literature", name: "Readers", line: "Readers look for a mention in books, articles and reports." },
    {
      id: "need_ground",
      name: "Field walkers",
      line: "Field walkers go and look, with the landowner's permission, and say what they found on the ground.",
    },
    {
      id: "need_official",
      name: "Record keepers",
      line: "Record keepers find it in a Historic Environment Record (the local list of known sites), a designation or a publication.",
    },
  ],
  // `vocab.STEP_CAUSES`, word for word.
  step_causes: [
    { id: "created", label: "It was marked on the map." },
    { id: "evidence", label: "Evidence was added, removed or verified." },
    { id: "vote", label: "Someone voted on its evidence." },
    { id: "second_look", label: "Someone took a second look." },
    { id: "edited", label: "Its class or its shape was changed." },
    { id: "counts_changed", label: "What counts towards it changed." },
    { id: "withdrawn", label: "It was withdrawn." },
  ],
};

/** The points that make a member eligible for trusted, as `/meta` gives them. */
export const MODERATION_LIMITS = { trusted_at_points: 50 };

/** What a search reads, as `/meta` gives it. */
export const RECORD_LIMITS = { query_max_chars: 200 };

/** What "Scan a square" may ask for and report, as `/meta` gives it. */
export const SCAN_LIMITS = { max_exclude: 100, max_seconds: 86_400, max_findings: 100, max_coverage_km2: 2500 };

/** What `POST /terrain/profile` takes, as `/meta` gives it. */
export const PROFILE_LIMITS = { max_points: 200, max_samples: 1000 };

export const metaFixture: Meta = {
  app: {
    name: "OpenAntiquity",
    version: "0.1.0",
    contribution_licence: "CC BY 4.0",
    contribution_licence_url: "https://creativecommons.org/licenses/by/4.0/",
    contact: null,
    commit: null,
    report_email: null,
    source_url: "https://github.com/robtaylor/openantiquity",
  },
  auth: {
    providers: [
      { id: "google", label: "Google", enabled: true },
      { id: "apple", label: "Apple", enabled: false },
      { id: "osm", label: "OpenStreetMap", enabled: true },
      { id: "email", label: "Email link", enabled: true },
    ],
    age_bands: ["16_17", "18_plus"],
    terms: {
      summary:
        "You're 16 or over. What you add is public and published under CC BY 4.0, so anyone may reuse it with credit. If you leave, it stays on the map, credited to “Former member”.",
      url: "/about#terms",
    },
  },
  vocab,
  layers: {
    views: [
      lidarView(
        "composite",
        "Composite",
        "Sky-view, openness, slope and hillshade blended. Shows most earthworks with no light to aim.",
        true,
      ),
      lidarView(
        "local_relief",
        "Local relief",
        "Takes away the hills and keeps the small stuff. Best for ploughed-down features on flat ground.",
      ),
      lidarView(
        "sky_view",
        "Sky-view",
        "Ditches and hollows go dark, banks go bright. Good for enclosures and hollow ways.",
      ),
      lidarView(
        "multi_shade",
        "Multi-direction shade",
        "Three lights in red, green and blue, so nothing hides by running parallel to the sun.",
      ),
      lidarView("slope", "Slope", "Steepness. Picks out the sharp edges of platforms, lynchets and quarries."),
      lidarView(
        "openness",
        "Openness",
        "How much sky each spot sees, without the light. Banks and ridges go bright, ditches dark.",
      ),
      {
        id: "raking",
        title: "Raking light",
        description: "Low light from a side you choose. Drag the sun round and watch faint ridges appear.",
        group: "lidar",
        type: "raking",
        attribution: DEM_ATTRIBUTION,
        ...OGL,
      },
      {
        id: "ea_hillshade",
        title: "Environment Agency hillshade",
        description: "The publisher's own grey hillshade, lit from one side. For comparing with the views above.",
        group: "lidar",
        type: "raster",
        tiles: [
          "https://environment.data.gov.uk/spatialdata/lidar-composite-digital-terrain-model-dtm-1m/wmts?service=WMTS&version=1.0.0&request=GetTile&layer=Lidar_Composite_Hillshade_DTM_1m&style=hillshade&tilematrixset=WebMercatorQuad&format=image/png&tilematrix={z}&tilerow={y}&tilecol={x}",
        ],
        tile_size: 256,
        minzoom: 6,
        maxzoom: 19,
        attribution: "© Environment Agency copyright and/or database right 2022. All rights reserved.",
        licence: "Open Government Licence v3.0",
        licence_url: "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
        reuse: "open",
        bounds: null,
        default: false,
      },
      {
        id: "nls_hillshade",
        title: "Three-light hillshade (NLS)",
        description:
          "The National Library of Scotland's own picture of the same survey, lit from three sides as Multi-direction shade is. For comparing the two.",
        group: "lidar",
        type: "raster",
        tiles: ["https://mapseries-tilesets.s3.amazonaws.com/lidar/england/{z}/{x}/{y}.png"],
        tile_size: 256,
        minzoom: 1,
        maxzoom: 18,
        attribution:
          "© Environment Agency copyright and/or database right 2022. All rights reserved. Processing by Richard Pearson using RVT, National Library of Scotland",
        licence: "Open Government Licence v3.0",
        licence_url: "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
        reuse: "open",
        bounds: [-6.4665, 49.8506, 1.7782, 55.8782],
        default: false,
      },
      {
        id: "eox_sentinel_2016",
        title: "Satellite, 2016",
        description: "A cloud-free satellite picture at 10 metres. Shows field patterns, not cropmarks or earthworks.",
        group: "imagery",
        type: "raster",
        tiles: ["https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless_3857/default/g/{z}/{y}/{x}.jpg"],
        tile_size: 256,
        minzoom: 0,
        maxzoom: 14,
        attribution:
          "Sentinel-2 cloudless - https://s2maps.eu by EOX IT Services GmbH (Contains modified Copernicus Sentinel data 2016)",
        licence: "Creative Commons Attribution 4.0 International",
        licence_url: "https://creativecommons.org/licenses/by/4.0/",
        reuse: "open",
        bounds: null,
        default: false,
      },
      {
        id: "osm_standard",
        title: "OpenStreetMap",
        description: "The standard OpenStreetMap map, for roads, paths and place names.",
        group: "map",
        type: "raster",
        tiles: ["https://tile.openstreetmap.org/{z}/{x}/{y}.png"],
        tile_size: 256,
        minzoom: 0,
        maxzoom: 19,
        attribution: OSM_ATTRIBUTION,
        ...ODBL,
        bounds: null,
      },
      {
        id: "bgs_bedrock_625k",
        title: "Bedrock geology",
        description: "The rock under the soil across the UK, at 1:625,000. Up to zoom 12.",
        group: "geology",
        type: "raster",
        tiles: [
          "https://ogc.bgs.ac.uk/cgi-bin/BGS_Bedrock_and_Superficial_Geology/wms?service=WMS&version=1.3.0&request=GetMap&layers=GBR_BGS_625k_BLS&styles=&format=image/png&transparent=true&crs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}",
        ],
        tile_size: 256,
        minzoom: 0,
        maxzoom: 12,
        attribution: "Contains British Geological Survey materials © UKRI 2026",
        licence: "BGS 1:625k DiGMap terms: all uses, no resale",
        licence_url:
          "https://ogc.bgs.ac.uk/cgi-bin/BGS_Bedrock_and_Superficial_Geology/wms?service=WMS&request=GetCapabilities",
        reuse: "open",
        bounds: null,
        default: false,
      },
      {
        id: "bgs_superficial_50k",
        title: "Superficial deposits",
        description:
          "Clay, sand, gravel and peat laid over the rock, at 1:50,000, where the survey has mapped them. From zoom 13.",
        group: "geology",
        type: "raster",
        tiles: [
          "https://map.bgs.ac.uk/arcgis/services/BGS_Detailed_Geology/MapServer/WMSServer?service=WMS&version=1.3.0&request=GetMap&layers=BGS.50k.Superficial.deposits&styles=&format=image/png&transparent=true&crs=EPSG:3857&width=256&height=256&bbox={bbox-epsg-3857}",
        ],
        tile_size: 256,
        minzoom: 13,
        maxzoom: 20,
        attribution: "Contains British Geological Survey materials © UKRI 2026",
        licence: "Open Government Licence v3.0",
        licence_url: "https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
        reuse: "open",
        bounds: null,
        default: false,
      },
    ],
    dem: {
      tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
      tile_size: 256,
      encoding: "terrarium",
      minzoom: 0,
      maxzoom: 15,
      attribution: DEM_ATTRIBUTION,
      ...OGL,
    },
    overlays: [
      {
        id: "osm",
        title: "OpenStreetMap",
        type: "openmaptiles",
        tilejson: "https://tiles.openfreemap.org/planet",
        glyphs: "https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf",
        default_opacity: 0.8,
        attribution: OPENFREEMAP_ATTRIBUTION,
        ...ODBL,
      },
      {
        id: "records",
        title: "Heritage records",
        type: "records",
        tiles: ["/tiles/records/{z}/{x}/{y}.mvt?v=fixture1"],
      },
      { id: "findings", title: "Findings", type: "findings" },
      { id: "coverage", title: "Scan coverage", type: "coverage" },
    ],
    initial_view: { center: [-1.8542, 51.4286], zoom: 14 },
  },
  sources: [
    {
      key: "nhle-scheduled",
      name: "Scheduled monuments in England",
      publisher: "Historic England",
      licence: "OGL v3.0",
      attribution: "© Historic England. Contains Ordnance Survey data © Crown copyright and database right.",
      licence_label: "OGL v3",
      credit: "© Historic England",
      homepage: "https://historicengland.org.uk/listing/the-list/",
      category: "designation",
      access: "bulk",
      record_count: 0,
    },
  ],
  notices: {
    field_visit: {
      england: [
        "Get the landowner's permission before you leave a public right of way or open access land.",
        "Look, photograph and take notes. Never dig, and don't take anything away.",
        "Using a metal detector on a scheduled monument without written consent from Historic England is a criminal offence.",
        "Report anything you find to the Portable Antiquities Scheme. Possible treasure must be reported to the coroner within 14 days.",
      ],
      scotland: [
        "You have a right of responsible access to most land. Follow the Scottish Outdoor Access Code, and ask before going near houses, farmyards or growing crops.",
        "Look, photograph and take notes. Never dig, and don't take anything away.",
        "Using a metal detector on a scheduled monument without written consent from Historic Environment Scotland is a criminal offence.",
        "Every archaeological find in Scotland, whatever it's made of, must be reported to the Treasure Trove Unit.",
      ],
      wales: [
        "Get the landowner's permission before you leave a public right of way or open access land.",
        "Look, photograph and take notes. Never dig, and don't take anything away.",
        "Using a metal detector on a scheduled monument without written consent from Cadw is a criminal offence.",
        "Report anything you find to the Portable Antiquities Scheme in Wales. Possible treasure must be reported to the coroner within 14 days.",
      ],
      northern_ireland: [
        "Get the landowner's permission before you go onto private land.",
        "Look, photograph and take notes. Digging to search for archaeological objects anywhere in Northern Ireland needs a licence from the Department for Communities.",
        "Using a metal detector on a scheduled monument or a monument in state care without written consent from the Department for Communities is a criminal offence.",
        "Any archaeological object you find must be reported within 14 days to the Ulster Museum, the police or the Department for Communities.",
      ],
    },
    find_reporting: {
      england: {
        scheme: "Portable Antiquities Scheme",
        url: "https://finds.org.uk/",
        text: "Report anything you find to the Portable Antiquities Scheme. Possible treasure must be reported to the coroner within 14 days.",
      },
      scotland: {
        scheme: "Treasure Trove Scotland",
        url: "https://treasuretrovescotland.co.uk/",
        text: "Every archaeological object you find, whatever it's made of, must be reported to Treasure Trove.",
      },
      wales: {
        scheme: "Portable Antiquities Scheme in Wales",
        url: "https://finds.org.uk/",
        text: "Report anything you find to the Portable Antiquities Scheme in Wales. Possible treasure must be reported to the coroner within 14 days.",
      },
      northern_ireland: {
        scheme: "Department for Communities",
        url: null,
        text: "Report any archaeological object you find within 14 days, to the Ulster Museum, the police or the Department for Communities. Possible treasure must be reported to the coroner within 14 days.",
      },
    },
    field_visit_16_17: "You're 16 or 17, so go with an adult you know, and tell someone at home where you're going.",
    sensitivity:
      "Some findings have their position hidden to protect the site, and are shown as a one-kilometre square to anyone who hasn't signed in. Signed-in members see protected findings exactly.",
  },
  terrain: { fine_minzoom: 13, catalogue_tiles: 5877, overview: { built: false, built_at: null, tiles: 0 } },
  shapes: {
    path_max_points: 5000,
    shape_max_vertices: 50000,
    shape_max_across_m: 25000,
    line_max_length_m: 600000,
    shape_max_gap_m: 1000,
    curve: "catmull-rom-centripetal-1",
    looked_at_max_move_m: 250,
    looked_at_min_kept: 0.75,
  },
  limits: {
    profile: PROFILE_LIMITS,
    scan: SCAN_LIMITS,
    records: RECORD_LIMITS,
    moderation: MODERATION_LIMITS,
  },
  // As the backend sends it: 2 / 3 is the 0.6666666666666666 of its JSON.
  ladder: {
    weights: { member: 1, trusted: 1.5, expert: 3, moderator: 1.5, admin: 1.5 },
    seen: { weight: 2, observers: 2, ratio: 2 / 3 },
    corroborated: { strands: 2, class_agreement: 2 / 3, class_people: 2, class_support: 2 },
    probable: { check_weight: 2, check_margin: 2, seen_without_reviewer: 7 },
    evidence: { endorsement_weight: 1, known_weight: 2 },
    disputed: { weight: 2, ratio_low: 0.33, ratio_high: 2 / 3 },
    ruled_out: { unseen: 3, ratio: 0.33, explanation: 3 },
  },
};
