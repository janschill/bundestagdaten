import pytest

from btd.regierungen import BUNDESTAG, Regierung, regierungsfraktionen, regierungsphasen

TIMELINE = (
    Regierung("2016-04-25", ("CDU", "SPD", "Grüne"), "A"),
    Regierung("2021-09-16", ("CDU", "SPD", "FDP"), "B"),
    Regierung("2026-12-08", ("AfD",), "C"),
)


@pytest.mark.parametrize(
    ("von", "bis", "expected"),
    [
        # a term starting under a caretaker cabinet: the old one is clipped to the term start
        (
            "2021-07-06",
            "2026-06-26",
            [("2021-07-06", "2021-09-15", "A"), ("2021-09-16", "2026-06-26", "B")],
        ),
        # the term ends before the next cabinet: only the running one
        ("2026-10-06", "2026-11-19", [("2026-10-06", "2026-11-19", "B")]),
        # a change inside the range, the last cabinet open-ended
        ("2026-10-06", "2026-12-10", [("2026-10-06", "2026-12-07", "B"), ("2026-12-08", "2026-12-10", "C")]),
    ],
)
def test_regierungsphasen(von: str, bis: str, expected: list[tuple[str, str, str]]) -> None:
    assert [(p["von"], p["bis"], p["name"]) for p in regierungsphasen(TIMELINE, von, bis)] == expected


def test_regierungsfraktionen_takes_the_longest_cabinet() -> None:
    phasen = regierungsphasen(BUNDESTAG, "2021-10-26", "2025-03-24")
    assert [p["name"] for p in phasen] == ["Merkel IV", "Scholz", "Scholz (Minderheit)"]
    assert regierungsfraktionen(phasen) == ["SPD", "Grüne", "FDP"]


def test_regierungsfraktionen_empty() -> None:
    assert regierungsfraktionen([]) == []
