"""Positions written in free text, found and hidden (Decision 0005).

The module docstring of `services/text_positions.py` says what counts and
what is left alone. These cases hold it to that.
"""

from __future__ import annotations

import random
import re
import time
import unicodedata

import pytest

from fieldclub import gridref
from fieldclub.services import text_positions
from fieldclub.services.text_positions import (
    PLACEHOLDER,
    PositionKind,
    find_positions,
    holds_position,
    redact,
)
from tests.helpers import AVEBURY

# Avebury's henge, written every way people write it.
GRID_REFERENCES = [
    "SU 102 699",
    "SU102699",
    "su 102 699",
    "Su102 699",
    "SU 1025 6996",
    "SU10256996",
    "su 10256 69961",
    "SU\u00a01025\u00a06996",
    "SU 1025\u20096996",
    "SU 102\u200b699",
    # The Irish grid: one letter.
    "J 338 740",
    "j338740",
    "O 1590 3440",
    # Shetland and the far south-west.
    "HU 4741 4112",
    "SV 9050 1025",
    # Figure groups split by a hyphen, a dot, a comma or a slash.
    "SU 102-699",
    "SU-102-699",
    "SU.102.699",
    "SU 102,699",
    "SU 102/699",
    "SU-102699",
]

COORDINATES = [
    "51.4286, -1.8542",
    "51.4286,-1.8542",
    "51.4286 -1.8542",
    "51.43, -1.85",
    "-1.8542, 51.4286",
    "51.4286N 1.8542W",
    "51.4286 N, 1.8542 W",
    "N 51.4286 W 1.8542",
    "N51.4286, W1.8542",
    "51.4286\u00b0N 1.8542\u00b0W",
    "51.4286\u00b0 -1.8542\u00b0",
    "@51.4286,-1.8542,17z",
    "#map=17/51.4286/-1.8542",
    "geo:51.4286,-1.8542",
    "51.4286 \u22121.8542",
    "51\u00b025'43\"N 1\u00b051'15\"W",
    "51\u00b0 25' 43\" N, 1\u00b0 51' 15\" W",
    "51\u00b025\u203243\u2033N 1\u00b051\u203215\u2033W",
    "51\u00b0 25.716\u2032 N, 1\u00b0 51.252\u2032 W",
    "N 51\u00b025.7' W 1\u00b051.2'",
    # Dublin and Lerwick, on the edges of what is looked for.
    "53.3498, -6.2603",
    "60.1546, -1.1494",
    # Labelled latitude and longitude.
    "lat 51.4286 lon -1.8542",
    "Lat: 51.4286, Long: -1.8542",
    "latitude 51.4286 longitude -1.8542",
    "lat=51.4286&lon=-1.8542",
    "lng -1.8542, lat 51.4286",
    # Degrees and decimal minutes without symbols, the hemisphere first.
    "N51 25.716 W1 51.250",
    "N 51 25.716, W 1 51.252",
    # Degrees, minutes and seconds without symbols, or with letters.
    "51 25 43N 1 51 15W",
    "51 25 43 N, 1 51 15 W",
    "51d25m43s N 1d51m15s W",
    "51d 25m 43s N, 1d 51m 15s W",
    # Decimal commas.
    "51,4286 -1,8542",
    "51,4286; -1,8542",
]

EASTINGS_AND_NORTHINGS = [
    "E 410250 N 169960",
    "E:410250 N:169960",
    "410250E 169960N",
    "easting 410250, northing 169960",
    "Easting: 410250 Northing: 169960",
    "410250, 169960",
    "410250,169960",
    "447410, 1141250",
    # Separated by a space or a slash.
    "410250 169960",
    "410250/169960",
]

THREE_WORDS = [
    "///filled.count.soap",
    "/// filled.count.soap",
    "https://what3words.com/filled.count.soap",
    "w3w.co/filled.count.soap",
    "filled.count.soap",
    "Filled.Count.Soap",
]

# Text that only looks like a position, and is left alone.
LOOKALIKES = [
    # Postcodes.
    "SO17 1BJ",
    "SN8 1RF",
    "SW1A 1AA",
    # Dates and times.
    "2024-11-11",
    "11/11/2024",
    "11.11.2024",
    "at 12.30, 13.45",
    # Telephone numbers.
    "01672 539250",
    "+44 1672 539250",
    "Tel 01672 539250",
    "T 01672 539250",
    # List entry numbers, a monument number and an NMR number.
    "List entry 1012345",
    "NHLE 1012345",
    "Scheduled Monument 1008527",
    "MWI12345",
    "SU 16 NW 12",
    # A 1 km square, or coarser.
    "SU 10 69",
    "SU1069",
    "SU 1 6",
    # Fewer decimal places than a kilometre needs, or whole minutes.
    "51.4, -1.8",
    "51.43, -1.8",
    "51\u00b025'N 1\u00b051'W",
    # Whole kilometres.
    "410000, 169000",
    # Numbers out of the British Isles, and prices.
    "40.7128, -74.0060",
    "\u00a351.20, \u00a31.50",
    "12.30 13.45",
    # Web and file addresses.
    "www.bbc.co.uk",
    "historicengland.org.uk",
    "report.final.pdf",
    "e.g. the bank",
    # An odd run of figures, which isn't a grid reference.
    "SU 1234567",
    # Two hemispheres of one kind.
    "51.4286N 1.8542N",
    # Numbers with hemisphere letters that aren't a position.
    "51 25 43N",
    "N51 25 W1 51",
    "51 75 43N 1 51 15W",
    # Words between two numbers that aren't labels.
    "51.4286 metres from -1.8542",
    # A telephone number and a date, both with spaces.
    "07700 900123",
    "20241111 120000",
]

# Ordinary text that is caught, as the module docstring accepts.
CAUGHT_ALL_THE_SAME = [
    "no 123456",
    "A 123 456",
    "No. 123.456",
    "fish.and.chips",
    "52.10 0.25",
    "52,000 1,250",
    "123456 654321",
]


@pytest.mark.parametrize("text", GRID_REFERENCES)
def test_grid_references_are_found_in_every_spacing_and_case(text: str) -> None:
    (found,) = find_positions(f"The bank at {text} runs north.")
    assert found.kind is PositionKind.GRID_REFERENCE
    assert redact(f"The bank at {text} runs north.") == f"The bank at {PLACEHOLDER} runs north."


def test_the_grid_references_are_real_ones() -> None:
    ref = gridref.parse_gridref(GRID_REFERENCES[0])
    lon, lat = ref.centre()
    assert gridref.to_gridref(*AVEBURY, 6) == "SU 102 699"
    assert abs(lon - AVEBURY[0]) < 0.01
    assert abs(lat - AVEBURY[1]) < 0.01


@pytest.mark.parametrize("text", COORDINATES)
def test_latitude_and_longitude_are_found_in_several_notations(text: str) -> None:
    found = find_positions(f"Look at {text} on the map")
    assert [item.kind for item in found] == [PositionKind.COORDINATES], text
    hidden = redact(f"Look at {text}")
    assert PLACEHOLDER in hidden
    assert "4286" not in hidden
    assert "8542" not in hidden


@pytest.mark.parametrize("text", EASTINGS_AND_NORTHINGS)
def test_eastings_and_northings_are_found(text: str) -> None:
    assert [item.kind for item in find_positions(f"Centred on {text}.")] == [PositionKind.EASTING_NORTHING]


@pytest.mark.parametrize("text", THREE_WORDS)
def test_three_word_addresses_are_found(text: str) -> None:
    assert [item.kind for item in find_positions(f"Meet at {text} please")] == [PositionKind.THREE_WORDS]
    assert redact(f"Meet at {text} please") == f"Meet at {PLACEHOLDER} please"


@pytest.mark.parametrize("text", LOOKALIKES)
def test_text_that_only_looks_like_a_position_is_left_alone(text: str) -> None:
    assert find_positions(text) == [], text
    assert redact(f"See {text}.") == f"See {text}."


@pytest.mark.parametrize("text", CAUGHT_ALL_THE_SAME)
def test_some_ordinary_text_is_caught_all_the_same(text: str) -> None:
    assert holds_position(text)


def test_every_position_in_a_text_is_replaced_and_the_rest_kept() -> None:
    text = "Two banks: SU 1025 6996 and 51.4286, -1.8542. Gate at ///filled.count.soap, list entry 1012345."
    assert redact(text) == (
        f"Two banks: {PLACEHOLDER} and {PLACEHOLDER}. Gate at {PLACEHOLDER}, list entry 1012345."
    )
    assert holds_position(text)
    assert not holds_position(None)
    assert not holds_position("")
    assert redact("") == ""


# Avebury in the share links people paste from map sites.
MAP_LINKS = [
    "https://www.openstreetmap.org/?mlat=51.42863&mlon=-1.85417",
    "https://www.openstreetmap.org/?mlat=51.42863&mlon=-1.85417#map=18/51.42863/-1.85417",
    "https://www.openstreetmap.org/#map=18/51.42863/-1.85417",
    "https://www.bing.com/maps?cp=51.42863~-1.85417&lvl=18",
    "https://www.google.com/maps/@51.42863,-1.85417,18z",
    "https://www.google.com/maps/place/51%C2%B025%2743.1%22N+1%C2%B051%2715.0%22W",
    "https://www.google.com/maps/place/Avebury/data=!3m1!4b1!4m5!3m4!1s0x0:0x0!8m2!3d51.42863!4d-1.85417",
    "https://www.google.com/maps/search/?api=1&query=51.42863%2C-1.85417",
    "https://www.google.com/maps/search/?api=1&query=51.42863%252C-1.85417",
    "http://maps.apple.com/?ll=51.42863,-1.85417&z=18",
    "https://maps.example/viewer?lat=51.42863&zoom=17&layer=os&lng=-1.85417",
    "https://maps.example/viewer?x=410250&y=169960",
    "geo:51.42863,-1.85417",
    "https://gridreferencefinder.com/?gr=SU1025069960",
    "https://what3words.com/filled.count.soap",
]


@pytest.mark.parametrize("link", MAP_LINKS)
def test_map_links_are_positions_however_the_site_writes_them(link: str) -> None:
    assert holds_position(link), link
    hidden = redact(f"See {link} for it")
    for figures in ("51.4286", "1.8541", "410250"):
        assert figures not in hidden, hidden
    assert hidden.startswith("See ")
    assert hidden.endswith(" for it")
    assert PLACEHOLDER in hidden


@pytest.mark.parametrize(
    "link",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        "https://doi.org/10.5284/1040209",
        "https://historicengland.org.uk/listing/the-list/list-entry/1008391",
        "https://example.org/a%20page%20about%20barrows",
        "Visit 100%25 of the site",
    ],
)
def test_ordinary_links_and_escapes_are_left_alone(link: str) -> None:
    assert not holds_position(link)
    assert redact(link) == link


def test_reading_escaped_and_paired_values_is_quick_on_long_hostile_text() -> None:
    for text in ("a" * 50_000, "%41" * 16_000, "lat=51.42863&" + "z=3&" * 12_000, "51.42863~" * 5_000):
        started = time.monotonic()
        redact(text)
        assert time.monotonic() - started < 0.5, text[:20]


# Positions written in other characters, or in other systems than the grid and degrees.
DISGUISED = [
    # Full-width letters and figures, as a phone keyboard in another script gives them.
    "\uff33\uff35\uff11\uff10\uff12\uff13\uff16\uff19\uff19\uff16",
    "\uff33\uff35 \uff11\uff10\uff12\uff13 \uff16\uff19\uff19\uff16",
    "\uff15\uff11.\uff14\uff12\uff18\uff16, -\uff11.\uff18\uff15\uff14\uff12",
    # Mathematical and circled forms that read as the same figures.
    "SU \U0001d7cf\U0001d7ce\U0001d7d0\U0001d7d1 6996",
    # Invisible format characters inside the figures.
    "SU 10\u200d23 69\u200c96",
    "SU 1023\u2066 6996",
    "51.42\u00ad86, -1.8542",
    # Open Location Codes ("plus codes"), in full and short with a place, as Google shares them.
    "9C3WC4HW+F8",
    "9c3wc4hw+f8",
    "C4HW+F8 Avebury",
    "C4HW+F8R",
    "https://plus.codes/9C3WC4HW+F8",
    "https://www.google.com/maps/search/9C3WC4HW%2BF8",
    # Geohash links.
    "https://geohash.org/gcnstf3c",
    "geohash.org/gcnhrwf9",
]


@pytest.mark.parametrize("text", DISGUISED)
def test_positions_in_other_characters_and_systems_are_found(text: str) -> None:
    sentence = f"Look at {text} today."
    assert holds_position(sentence), text
    hidden = redact(sentence)
    assert hidden.startswith("Look at "), hidden
    assert hidden.endswith(" today."), hidden
    assert PLACEHOLDER in hidden
    for figures in ("6996", "\uff16\uff19\uff19\uff16", "4286", "C4HW", "c4hw", "gcn"):
        assert figures not in hidden, hidden


# Links to map sites say where a place is even when no figures show it.
MAP_SITE_LINKS = [
    "https://maps.app.goo.gl/AbCdEf123",
    "https://goo.gl/maps/AbCdEf123",
    "https://www.google.com/maps/place/Avebury+Henge",
    "https://www.google.co.uk/maps/@?api=1&map_action=pano&pano=abc",
    "https://maps.google.com/?cid=1234567890",
    "https://osm.org/go/euu4P0Ia-",
    "https://www.openstreetmap.org/way/4054513",
    "https://tile.openstreetmap.org/18/129718/87091.png",
    "https://www.bing.com/maps?osid=abc",
    "https://maps.apple.com/?auid=123456",
    "https://wego.here.com/p/s-abc",
    "https://www.streetmap.co.uk/map.srf?x=410250&y=169960",
]


@pytest.mark.parametrize("link", MAP_SITE_LINKS)
def test_links_to_map_sites_are_positions(link: str) -> None:
    assert holds_position(link), link
    assert redact(f"See {link} for it") == f"See {PLACEHOLDER} for it"


@pytest.mark.parametrize(
    "text",
    [
        "+44 1672 539250",
        "C++ and C# code",
        "2+2 is 4, 22+33 is 55",
        "Grades A+ and B+",
        "openstreetmap.org has the paths",
        "We used Google Maps and OpenStreetMap.",
        "https://wiki.openstreetmap.org.example/page",
        "\uff21\uff42\uff43 is full-width text",
    ],
)
def test_text_near_those_systems_is_left_alone(text: str) -> None:
    assert not holds_position(text), text
    assert redact(text) == text


def test_redaction_keeps_the_text_around_a_position_exactly_as_written() -> None:
    text = "Ring\u00a0\u00a0ditch \uff08see\uff09 at SU\u200b 1023  6996, then\u3000\u3000north."
    assert redact(text) == f"Ring\u00a0\u00a0ditch \uff08see\uff09 at {PLACEHOLDER}, then\u3000\u3000north."


@pytest.mark.parametrize("separator", [" ", "\u00a0", "\t", "\u3000", "\u200b", " \u200b"])
@pytest.mark.parametrize(
    "before",
    [
        "a",
        "SU",
        "SU 123",
        "51.4286",
        "51.4286\u00b0",
        "N",
        "N 51",
        "51 25",
        "410250",
        "E",
        "lat",
        "51\u00b025'",
    ],
)
def test_finding_positions_takes_linear_time_however_long_the_spaces(before: str, separator: str) -> None:
    """A run of spaces once took time growing with its square or cube, from a signed-out read."""
    text = before + separator * (50_000 // len(separator)) + "x 1"
    started = time.monotonic()
    find_positions(text)
    assert time.monotonic() - started < 0.5, repr(before)


# Hiding a position puts a bracket where a figure or letter stood, and a reference
# written hard against it then stands on its own.
@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("SU123456TQ 123 456 runs north", f"{PLACEHOLDER}{PLACEHOLDER} runs north"),
        ("SU123456TQ123456", PLACEHOLDER * 2),
        ("Bank at SU123456TQ123456NT123456.", f"Bank at {PLACEHOLDER * 3}."),
        ("su102699su 102 698, and SU 102 697", f"{PLACEHOLDER * 2}, and {PLACEHOLDER}"),
    ],
)
def test_a_position_written_hard_against_another_is_hidden_with_it(text: str, hidden: str) -> None:
    assert redact(text) == hidden


def test_a_long_run_of_positions_written_together_is_given_up_on_and_hidden_to_the_end() -> None:
    """Each reference stands clear only once the one before it is hidden, so reading them all
    would take a pass each. The guard stops after a few, and hides the rest of the text."""
    run = "".join(f"SU{number}" for number in range(100_000, 106_250))
    started = time.monotonic()
    hidden = redact(f"See {run} and the rest.")
    assert time.monotonic() - started < 2
    assert re.fullmatch(rf"See (?:{re.escape(PLACEHOLDER)})+", hidden), hidden[:200]


def test_the_guard_reads_four_times_before_it_gives_up_on_the_rest() -> None:
    assert redact("SU123456" * 4 + " and the rest.") == PLACEHOLDER * 4 + " and the rest."
    assert redact("SU123456" * 5 + " and the rest.") == PLACEHOLDER * 5


def test_what_comes_back_holds_no_position_whatever_was_written() -> None:
    """Pieces of positions and of ordinary text, in a fixed shuffle, joined every way."""
    pieces = [
        *("SU123456", "TQ 123 456", "su102699", "J 338 740", "SU 1025 6996", "NT-123456"),
        *("51.4286, -1.8542", "51.43N 1.85W", "410250, 169960", "410250 169960", "E 410250 N 169960"),
        *("9C3WC4HW+F8", "///fish.and.chips", "lat=51.4286&lon=-1.8542"),
        "51%C2%B025%2743%22N 1%C2%B051%2715%22W",
        *("bank", "No", "A", "12", "345", "6", "north of", "the", "x", "E", "N"),
    ]
    joins = ["", "", "", " ", ",", ", ", ".", "/", "-", "\u00a0", "\u200b", "\n"]
    joins += ["\u0301", "\ufe0f\u20e3", "\u034f", "\u2800", "\u3164", "\u2065", "\u200d", "e\u0301"]
    random.seed(20261215)
    for _ in range(1500):
        text = "".join(random.choice(pieces) + random.choice(joins) for _ in range(random.randint(2, 9)))
        assert not holds_position(redact(text)), repr(text)


def test_a_text_the_guard_can_never_finish_hiding_comes_back_as_the_placeholder_alone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    never_clear = [text_positions.Found(PositionKind.GRID_REFERENCE, 0, 1)]
    monkeypatch.setattr(text_positions, "find_positions", lambda text: never_clear)
    assert text_positions.redact("Something no pass ever clears") == PLACEHOLDER


def test_the_placeholder_is_not_itself_a_position() -> None:
    for text in (PLACEHOLDER, PLACEHOLDER * 3, f"{PLACEHOLDER} {PLACEHOLDER}", f"12{PLACEHOLDER}34"):
        assert not holds_position(text), text


# Characters that show as nothing, or as a blank, and aren't format characters.
NOTHING_SHOWN = [
    "\u034f",  # combining grapheme joiner
    "\ufe0f",  # a variation selector
    "\U000e0100",  # one of the further variation selectors
    "\u17b4",  # a Khmer vowel that is never drawn
    "\u180b",  # a Mongolian variation selector
    "\u2065",  # set aside, and shown as nothing
    "\u0301",  # an accent, which sits on the figure before it
    "\u20e3",  # the keycap drawn round a figure
    "\ufe0f\u20e3",  # as a telephone's keyboard writes a keycap
]
BLANKS = ["\u2800", "\u3164", "\u1160", "\u115f", "\uffa0"]


@pytest.mark.parametrize("character", NOTHING_SHOWN)
def test_a_position_split_by_a_character_that_shows_as_nothing_is_found(character: str) -> None:
    text = f"The bank at SU 123{character}456 runs north."
    assert redact(text) == f"The bank at {PLACEHOLDER} runs north."
    assert holds_position(f"410{character}250, 169960")


@pytest.mark.parametrize(
    "before",
    [
        "cafe\u0301",  # an accented letter typed as a letter and its accent
        "caf\u00e9",  # the same letter as one character
        "x\u20dd",  # a letter in a circle, which no single character writes
        ",\u0301",  # an accent on a comma
    ],
)
def test_a_mark_on_a_letter_stays_so_the_letter_isnt_read_as_a_plain_one(before: str) -> None:
    """Dropping the accent would leave `e` hard against the reference, where letters never count."""
    assert redact(f"{before}SU123456") == f"{before}{PLACEHOLDER}"


@pytest.mark.parametrize("before", ["cafe\u0301", "x\u20dd", ",\u0301"])
def test_a_mark_kept_on_a_letter_or_a_comma_still_parts_it_from_figures(before: str) -> None:
    """As it always has. Hard against the letter itself, the pair would be left alone."""
    assert redact(f"{before}410250 169960") == f"{before}{PLACEHOLDER}"


@pytest.mark.parametrize(
    ("before", "position"),
    [
        ("Pit 12 ", "51\u00b025'43\"N 1\u00b051'15\"W"),
        ("Pit 12 ", "51 25 43N 1 51 15W"),
        ("item 3 ", "51\u00b0 25.7' N, 1\u00b0 51.2' W"),
        ("ring 700000 ", "410250 169960"),
        ("99.12 ", "51.4286, -1.8542"),
        ("12,51 ", "51.4286,-1.8542"),
        ("12\u2800", "51d25m43s N 1d51m15s W"),
        ("lat=99.1234&zoom=1&", "lat=51.4286&z=3&lon=-1.8542"),
    ],
)
def test_a_number_written_before_a_pair_doesnt_take_its_first_half(before: str, position: str) -> None:
    """The number and the pair's first half fail as a pair, and the real pair used to go with them."""
    assert redact(f"{before}{position} is the place") == f"{before}{PLACEHOLDER} is the place"


def test_numbers_earlier_in_a_sentence_leave_a_pair_hidden_as_they_always_did() -> None:
    assert redact("depth 1.25 and 3.50 at 51.4286 -1.8542") == f"depth 1.25 and 3.50 at {PLACEHOLDER}"


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("99.50 1.50 51.4286, -1.8542", f"99.50 {PLACEHOLDER}"),
        ("ring, 15.62 57.4246 -6.9890, 49.2442", f"ring, 15.62 {PLACEHOLDER}"),
        ("51.4286, -1.8542, 51.4290 and on", f"{PLACEHOLDER} and on"),
        ("700000 410250 169960 410260", f"700000 {PLACEHOLDER}"),
    ],
)
def test_a_number_that_pairs_with_both_its_neighbours_is_hidden_with_both(text: str, hidden: str) -> None:
    """A pair that passes doesn't end the search for another that shares a number with it.

    Stopping at the first would leave the other's far half in view, and in
    `99.50 1.50 51.4286, -1.8542` the first to pass is the chance one.
    """
    assert redact(text) == hidden


def test_two_neighbours_that_make_a_position_are_hidden_whatever_stands_round_them() -> None:
    rng = random.Random(20261215)
    values = [
        *("99.50", "1.50", "15.62", "51.4286", "-1.8542", "57.4246", "-6.9890", "49.2442", "0.25"),
        *("700000", "410250", "169960", "410260", "12", "Pit", "about"),
        *("51\u00b025'43\"N", "1\u00b051'15\"W", "51 25 43N", "1 51 15W"),
        *("51\u00b0 25.7' N", "1\u00b0 51.2' W"),
    ]
    pairs = 0
    for _ in range(3000):
        tokens = [rng.choice(values) for _ in range(rng.randint(2, 7))]
        joins = [rng.choice([" ", ", ", "; "]) for _ in tokens[1:]]
        text, starts = "", []
        for token, join in zip(tokens, ["", *joins], strict=True):
            text += join
            starts.append(len(text))
            text += token
        found = find_positions(text)
        for i, join in enumerate(joins):
            # What is hidden of two neighbours on their own is hidden of them in any company.
            for alone in find_positions(tokens[i] + join + tokens[i + 1]):
                pairs += 1
                start, end = starts[i] + alone.start, starts[i] + alone.end
                covered = any(item.start <= start and end <= item.end for item in found)
                assert covered, (text, tokens[i], tokens[i + 1])
    assert pairs > 500, "the made-up texts hold pairs to check"


def test_numbers_that_pair_with_nothing_are_still_left_alone() -> None:
    for text in ("depths of 1.25 2.75 3.50 4.25 metres", "700000 800000 900000", "12 34 56N of nowhere"):
        assert redact(text) == text


@pytest.mark.parametrize("piece", ["12.34 ", "12 34 56N ", "700000 ", "lat=99.1234&a=1&"])
def test_a_long_run_of_numbers_that_pair_with_nothing_takes_linear_time(piece: str) -> None:
    text = piece * (50_000 // len(piece))
    started = time.monotonic()
    find_positions(text)
    assert time.monotonic() - started < 1, piece


@pytest.mark.parametrize("before", ["and\u0489", "bank\u180b", "cafe\u0301"])
def test_a_mark_on_a_letter_stays_in_a_word_with_escapes_too(before: str) -> None:
    """Typed plain, the reference after the marked letter is hidden. So it is with its `S` escaped."""
    assert redact(f"{before}SU123456") == f"{before}{PLACEHOLDER}"
    assert redact(f"See {before}%53U123456 there") == f"See {PLACEHOLDER} there"


def test_no_ascii_character_is_one_the_reading_skips() -> None:
    """The folding looks a character's category up only when it isn't ASCII."""
    assert not {unicodedata.category(chr(code)) for code in range(128)} & {"Cf", "Cn", "Mn", "Me"}


def test_a_character_that_takes_no_room_inside_an_escape_doesnt_stop_it_decoding() -> None:
    for unseen in ("\u200d", "\u034f", "\u2065"):
        link = f"x%3{unseen}D410250%26y%3D169960"
        assert redact(f"See {link} for it") == f"See {PLACEHOLDER} for it", ascii(link)


def test_figures_written_as_keycaps_are_read_as_figures() -> None:
    keycaps = "".join(f"{figure}\ufe0f\u20e3" for figure in "102699")
    assert redact(f"Meet at SU {keycaps} at noon") == f"Meet at {PLACEHOLDER} at noon", (
        "the last keycap goes too"
    )


def test_a_format_character_after_a_position_stays_where_it_was_written() -> None:
    """One that closes a change of direction would otherwise leave the rest of the line reversed."""
    assert redact("\u202eSU 102 699\u202c then north") == f"\u202e{PLACEHOLDER}\u202c then north"


@pytest.mark.parametrize("character", BLANKS)
def test_a_character_that_shows_as_a_blank_is_read_as_a_space(character: str) -> None:
    text = f"The bank at SU{character}123{character}456 runs north."
    assert redact(text) == f"The bank at {PLACEHOLDER} runs north."
    assert holds_position(f"410250{character}169960")
    assert not holds_position(f"SU 1234{character}5678901"), "a blank still splits the figures unevenly"


@pytest.mark.parametrize("character", [*NOTHING_SHOWN, *BLANKS])
def test_such_a_character_in_ordinary_text_stays_where_it_was(character: str) -> None:
    text = f"A ring{character}ditch, 12{character}34 paces across."
    assert redact(text) == text
