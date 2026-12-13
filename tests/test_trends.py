import pandas as pd

from btd.regierungen import Regierung
from btd.trends import beifall_fremd_je_fraktion, lager_series

REGIERUNGEN = (
    Regierung("2021-12-08", ("SPD", "Grüne", "FDP"), "Scholz"),
    Regierung("2024-11-07", ("SPD", "Grüne"), "Scholz (Minderheit)"),
    Regierung("2025-03-25", ("SPD", "Grüne"), "Scholz (geschäftsführend)", geschaeftsfuehrend=True),
)
FRAKTIONEN = {20: ["CDU/CSU", "SPD", "FDP", "Grüne", "BSW"]}
WORDS = 100_000  # every speech clears the word threshold on its own
WEIGHT = 1000.0  # large enough that rates survive rounding to two decimals


def frames(rows: list[tuple[str, str, str]], words: dict[str, int] | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Speeches by (date, speaker party); each gets one applause event from `applauder`."""
    speeches = pd.DataFrame(
        {
            "rede_id": f"r{i}",
            "date": pd.Timestamp(day),
            "party": party,
            "words": (words or {}).get(party, WORDS),
            "wahlperiode": 20,
        }
        for i, (day, party, _) in enumerate(rows)
    )
    speeches["quartal"] = speeches["date"].dt.to_period("Q")
    beifall = pd.DataFrame(
        {
            "rede_id": f"r{i}",
            "date": pd.Timestamp(day),
            "to_party": party,
            "party": applauder,
            "weight": WEIGHT,
            "wahlperiode": 20,
        }
        for i, (day, party, applauder) in enumerate(rows)
    )
    beifall["quartal"] = beifall["date"].dt.to_period("Q")
    return speeches, beifall


def test_coalition_break_moves_fdp_to_opposition():
    speeches, beifall = frames(
        [
            ("2024-11-05", "SPD", "FDP"),  # still coalition: partner applause
            ("2024-11-05", "Grüne", "CDU/CSU"),
            ("2024-11-05", "FDP", "SPD"),
            ("2024-11-05", "CDU/CSU", "SPD"),
            ("2024-11-08", "SPD", "FDP"),  # after the break: opposition applause
        ]
    )
    quartale = pd.PeriodIndex(["2024Q4"], freq="Q")
    lager = lager_series(speeches, beifall, REGIERUNGEN, FRAKTIONEN, quartale)

    # 2 events from partners (FDP→SPD, SPD→FDP); before the break each event is
    # split over the 2 partners an SPD or FDP speaker has; speeches 1-3 are government
    # (300k words), the post-break SPD speech adds 100k
    assert lager["koalition_untereinander"] == [2.5]
    # CDU/CSU→Grüne (1 of 1 opposition fraktion before), FDP→SPD (1 of 2 after) over 400k words
    assert lager["opposition_fuer_regierung"] == [3.75]
    # SPD→CDU/CSU, split over the 3 coalition fraktionen; opposition spoke 100k words
    assert lager["regierung_fuer_opposition"] == [3.33]


def test_caretaker_phase_and_government_bench_are_left_out():
    speeches, beifall = frames(
        [
            ("2025-04-01", "SPD", "CDU/CSU"),  # caretaker phase
            ("2025-04-01", "Bundeskanzler", "CDU/CSU"),
        ]
    )
    quartale = pd.PeriodIndex(["2025Q2"], freq="Q")
    lager = lager_series(speeches, beifall, REGIERUNGEN, FRAKTIONEN, quartale)
    assert lager == {
        "opposition_fuer_regierung": [None],
        "regierung_fuer_opposition": [None],
        "koalition_untereinander": [None],
    }


def test_fremd_ignores_own_applause_and_drops_silent_fraktionen():
    speeches, beifall = frames(
        [
            ("2024-01-10", "SPD", "SPD"),
            ("2024-01-10", "SPD", "Grüne"),
        ]
    )
    quartale = pd.PeriodIndex(["2024Q1"], freq="Q")
    series = beifall_fremd_je_fraktion(speeches, beifall, ["SPD", "Grüne"], quartale)
    assert series == {"SPD": [5.0]}


def test_small_group_neither_applauds_nor_counts_as_a_side():
    rows = [
        ("2024-11-20", "SPD", "CDU/CSU"),
        ("2024-11-20", "Grüne", "FDP"),
        ("2024-11-20", "CDU/CSU", "SPD"),
        ("2024-11-20", "FDP", "SPD"),
        ("2024-11-20", "SPD", "BSW"),  # 1 % of speaking time: below the share
        ("2024-11-20", "BSW", "SPD"),
    ]
    speeches, beifall = frames(rows, words={"BSW": 4_000})
    quartale = pd.PeriodIndex(["2024Q4"], freq="Q")
    lager = lager_series(speeches, beifall, REGIERUNGEN, FRAKTIONEN, quartale)
    # after the coalition break: CDU/CSU→SPD and FDP→Grüne, each 1 of the 2
    # opposition fraktionen (counting BSW would make it 1 of 3); the BSW event is
    # dropped, so SPD and Grüne get 1000 over 300k words
    assert lager["opposition_fuer_regierung"] == [round(1000 / 300, 2)]
