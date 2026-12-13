from pathlib import Path

import pytest

from btd.laender.sachsen_anhalt import load_term, parse_protocol, parse_reaction, reconcile_names
from btd.parse import KommentarEvent, Speech


def summary(events: list[KommentarEvent]) -> list[tuple[str, str, str, bool]]:
    return [(e.kind, e.party, e.person, e.partial) for e in events]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("(Beifall bei der AfD)", [("beifall", "AfD", "", False)]),
        (
            "(Beifall bei den GRÜNEN und bei der LINKEN)",
            [("beifall", "Grüne", "", False), ("beifall", "Linke", "", False)],
        ),
        ("(Beifall im ganzen Hause)", [("beifall", "", "", False)]),
        (
            # "Oh!" starts its own segment; the AfD did not agree
            "(Zustimmung bei der CDU - Oh! bei der AfD - Zurufe)",
            [("zustimmung", "CDU", "", False), ("oh", "AfD", "", False), ("zuruf", "", "", False)],
        ),
        (
            "(Zustimmung von Jörg Bernstein, FDP, und von Guido Heuer, CDU)",
            [("zustimmung", "FDP", "Jörg Bernstein", True), ("zustimmung", "CDU", "Guido Heuer", True)],
        ),
        (
            # a member's gesture is not applause from their fraktion
            "(Beifall bei der AfD - Guido Kosmehl, FDP, lacht)",
            [("beifall", "AfD", "", False), ("lachen", "FDP", "Guido Kosmehl", True)],
        ),
        (
            "(Lachen und Zustimmung bei der CDU und bei der FDP)",
            [
                ("lachen", "CDU", "", False),
                ("lachen", "FDP", "", False),
                ("zustimmung", "CDU", "", False),
                ("zustimmung", "FDP", "", False),
            ],
        ),
        (
            "(Starker, lang anhaltender Beifall bei den GRÜNEN, bei der SPD und bei der FDP)",
            [("beifall", "SPD", "", False), ("beifall", "FDP", "", False), ("beifall", "Grüne", "", False)],
        ),
        (
            "(Beifall bei der AfD - Minister Sven Schulze: Was sagt denn Tillschneider dazu?)",
            [("beifall", "AfD", "", False), ("zuruf", "Regierung", "Minister Sven Schulze", True)],
        ),
        ("(Zuruf von Matthias Büttner (Staßfurt), AfD)", [("zuruf", "AfD", "Matthias Büttner (Staßfurt)", True)]),
        (
            "(Oliver Kirchner, AfD: Das wollen wir nicht wissen! - Weitere Zurufe)",
            [("zuruf", "AfD", "Oliver Kirchner", True), ("zuruf", "", "", False)],
        ),
        (
            # the " -" before the quoted interjection was lost at a line end in extraction
            "(Beifall bei der LINKEN - Oh! bei der CDU Tobias Rausch, AfD: Jetzt wissen wir’s!)",
            [("beifall", "Linke", "", False), ("oh", "CDU", "", False), ("zuruf", "AfD", "Tobias Rausch", True)],
        ),
    ],
)
def test_parse_reaction(text: str, expected: list[tuple[str, str, str, bool]]) -> None:
    assert sorted(summary(parse_reaction(text, "r1"))) == sorted(expected)


def test_parse_reaction_keeps_quotes_containing_dashes() -> None:
    events = parse_reaction(
        "(Beifall bei der CDU - Olaf Meister, GRÜNE: Aber Nahverkehr geht! Das geht schon! - Zuruf von Guido Heuer, CDU)",
        "r1",
    )
    assert summary(events) == [
        ("beifall", "CDU", "", False),
        ("zuruf", "Grüne", "Olaf Meister", True),
        ("zuruf", "CDU", "Guido Heuer", True),
    ]
    assert events[1].quote == "Aber Nahverkehr geht! Das geht schon!"


def test_parse_reaction_keeps_quotes_only_for_named_interjectors() -> None:
    events = parse_reaction("(Zurufe von der AfD: Jawohl! - Zuruf von Guido Heuer, CDU: Unsinn!)", "r1")
    assert [(e.party, e.person, e.quote) for e in events] == [("AfD", "", ""), ("CDU", "Guido Heuer", "Unsinn!")]


PROTOCOL = """100. Sitzung, Donnerstag, 13.11.2025
–
Magdeburg, Landtagsgebäude
Eröffnung ......................................................... 7
Olaf Meister (GRÜNE)....................................... 9
Beginn: 9:32 Uhr.
Präsident Dr. Gunnar Schellenberger:
Ich eröffne die Sitzung.
(Beifall im ganzen Hause)
Olaf Meister (GRÜNE):
Meine Frage an die
Landesregierung wäre jetzt:
gibt es einen Plan?
(Beifall bei den GRÜNEN
und bei der SPD)
Präsident Dr. Gunnar Schellenberger:
Gestatten Sie eine Nachfrage?
Olaf Meister (GRÜNE):
Ja, gern.
\f
Präsident Dr. Gunnar Schellenberger:
Frau Ministerin, bitte.
Dr. Tamara Zieschang (Ministerin für
Inneres und Sport):
Es gibt einen Plan.
(Zuruf von Guido Heuer, CDU)
Präsident Dr. Gunnar Schellenberger:
Herr Siegmund, wollen Sie reagieren?
Ulrich Siegmund (AfD):
Nein.
Präsident Dr. Gunnar Schellenberger:
Schluss: 19:42 Uhr.
"""


def test_parse_protocol() -> None:
    speeches, events = parse_protocol(PROTOCOL, 8)

    assert [(s.speaker, s.party, s.is_government) for s in speeches] == [
        ("Olaf Meister", "Grüne", False),  # both turns merged: only the chair spoke in between
        ("Dr. Tamara Zieschang", "Ministerin für Inneres und Sport", True),
        ("Ulrich Siegmund", "AfD", False),  # the chair's question is not part of the header
    ]
    assert speeches[0].words == 13  # "Meine Frage … Plan?" + "Ja, gern."
    assert speeches[0].date == "13.11.2025"
    assert speeches[0].sitzung == 100
    assert speeches[0].rede_id == "st-8-100-001"
    # the chair-turn applause is dropped, a multi-line reaction is joined
    assert sorted((e.rede_id, e.kind, e.party) for e in events) == [
        ("st-8-100-001", "beifall", "Grüne"),
        ("st-8-100-001", "beifall", "SPD"),
        ("st-8-100-002", "zuruf", "CDU"),
    ]


@pytest.mark.parametrize(
    ("header", "sitzung", "date"),
    [
        ("100. Sitzung, Donnerstag, 13.11.2025", 100, "13.11.2025"),
        ("1. Sitzung, 06.07.2021", 1, "06.07.2021"),
        ("86. Sitzung, Donnerstag 27.03.2025", 86, "27.03.2025"),
        ("40. Sitzung, Donnerstag, 27.042023", 40, "27.04.2023"),
    ],
)
def test_parse_protocol_sitting_header_variants(header: str, sitzung: int, date: str) -> None:
    speeches, _ = parse_protocol(PROTOCOL.replace("100. Sitzung, Donnerstag, 13.11.2025", header), 8)
    assert (speeches[0].sitzung, speeches[0].date) == (sitzung, date)


def test_parse_protocol_header_never_continues_a_broken_off_sentence() -> None:
    text = PROTOCOL.replace("Gestatten Sie eine Nachfrage?", "Na ja, das bringt dann wieder - -")
    speeches, _ = parse_protocol(text, 8)
    assert speeches[0].speaker == "Olaf Meister"


def test_parse_protocol_splits_reaction_joined_to_broken_off_sentence() -> None:
    text = PROTOCOL.replace("gibt es einen Plan?\n", "gibt es einen Plan - (Unruhe)\n")
    _, events = parse_protocol(text, 8)
    assert ("st-8-100-001", "unruhe") in {(e.rede_id, e.kind) for e in events}


def test_parse_protocol_requires_sitting_header() -> None:
    with pytest.raises(ValueError, match="sitting"):
        parse_protocol("Beginn: 9:00 Uhr.\n", 8)


def speech(name: str, party: str) -> Speech:
    return Speech("r", 1, 8, "01.01.2025", "", name, name, party, False, 100)


def test_reconcile_names() -> None:
    speeches = [speech("Sandra HietelHeuer", "CDU"), speech("Chris Schulenburg", "")]
    events = [
        KommentarEvent("r", "zuruf", "CDU", "Sandra Hietel-Heuer", True, "", ""),
        KommentarEvent("r", "zuruf", "CDU", "Chris Schulenburg", True, "Ja!", ""),
    ]
    reconcile_names(speeches, events)

    assert speeches[0].speaker == "Sandra Hietel-Heuer"
    assert speeches[1].party == "CDU"  # the rapporteur's fraktion, from an attributed interjection


def test_load_term_skips_unparseable_sittings(tmp_path: Path) -> None:
    term = tmp_path / "wp8"
    term.mkdir()
    (term / "100.txt").write_text(PROTOCOL, encoding="utf-8")
    (term / "101.txt").write_text("kein Protokoll", encoding="utf-8")

    speeches, _ = load_term(tmp_path, 8)

    assert {s.sitzung for s in speeches} == {100}
