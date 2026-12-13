"""Quarterly applause series across Wahlperioden for the overview page.

All rates are applause weight per 1,000 words spoken by the receiving side,
following Küpfer/Müller/Stecker 2025. Quarters where the receiving side spoke
fewer than `min_woerter` words come out as None: small groups, a fraktion's
first or last weeks, or the remnant of a quarter left after a caretaker phase.
"""

import pandas as pd

from btd.regierungen import Regierung, regierung_am

MIN_WOERTER = 20_000
# share of a Wahlperiode's fraktion speaking time a fraktion needs to count as
# an applauding side; speaking time follows seats, so this leaves out groups
# below roughly 2.5 % of seats (BSW in the 20th Bundestag held 1.4 %)
MIN_REDEANTEIL = 0.025


def quarterly_rate(
    applause: pd.DataFrame, words: pd.DataFrame, quartale: pd.PeriodIndex, min_woerter: int = MIN_WOERTER
) -> list[float | None]:
    """Applause weight per 1,000 words, one value per quarter.

    Both frames need a `quartal` column; `applause` a `weight`, `words` a `words` column.
    """
    summe = applause.groupby("quartal")["weight"].sum().reindex(quartale, fill_value=0.0)
    woerter = words.groupby("quartal")["words"].sum().reindex(quartale, fill_value=0)
    return [round(s / (w / 1000), 2) if w >= min_woerter else None for s, w in zip(summe, woerter)]


def beifall_fremd_je_fraktion(
    speeches: pd.DataFrame, beifall: pd.DataFrame, fraktionen: list[str], quartale: pd.PeriodIndex
) -> dict[str, list[float | None]]:
    """Applause a fraktion's speeches get from the other fraktionen, quarterly.

    Fraktionen that never reach the word threshold (small groups) are left out.
    """
    fremd = beifall[beifall["party"] != beifall["to_party"]]
    series = {
        party: quarterly_rate(fremd[fremd["to_party"] == party], speeches[speeches["party"] == party], quartale)
        for party in fraktionen
    }
    return {party: rates for party, rates in series.items() if any(r is not None for r in rates)}


def lager_series(
    speeches: pd.DataFrame,
    beifall: pd.DataFrame,
    regierungen: tuple[Regierung, ...],
    fraktionen_by_wp: dict[int, list[str]],
    quartale: pd.PeriodIndex,
) -> dict[str, list[float | None]]:
    """Applause between government and opposition, per applauding fraktion, quarterly.

    Sides follow the cabinet in office on the day of the speech, so a coalition
    break (FDP, November 2024) moves a fraktion mid-term. Caretaker phases are
    left out, and speeches from the government bench carry no fraktion.

    A three-party coalition has two partners to applaud, a two-party one only
    one, so each event is divided by the number of fraktionen on the applauding
    side. Only fraktionen with at least MIN_REDEANTEIL of the Wahlperiode's
    speaking time count, which keeps small groups (BSW) from diluting the
    opposition; their own applause is left out too.
    """
    speeches = speeches.assign(lager=_lager(speeches, "party", regierungen, fraktionen_by_wp))
    beifall = beifall.assign(
        an=_lager(beifall, "to_party", regierungen, fraktionen_by_wp),
        von=_lager(beifall, "party", regierungen, fraktionen_by_wp),
    )

    # fixed per Wahlperiode, so the divisor never flips between quarters
    woerter = speeches[speeches["lager"].notna()].groupby(["wahlperiode", "party"])["words"].sum()
    aktiv = {
        wp: set(group.index.get_level_values("party")[group >= MIN_REDEANTEIL * group.sum()])
        for wp, group in woerter.groupby(level=0)
    }
    regierung_je_tag = {tag: regierung_am(regierungen, tag) for tag in beifall["date"].dt.strftime("%Y-%m-%d").unique()}

    def applaudierende(row) -> int:
        regierung = regierung_je_tag[row.date.strftime("%Y-%m-%d")]
        im_saal = aktiv.get(row.wahlperiode, set())
        if row.party not in im_saal:
            return 0
        auf_der_regierungsbank = len(im_saal & set(regierung.parteien))
        if row.von == "opposition":
            return len(im_saal) - auf_der_regierungsbank
        # coalition-internal applause comes only from the partners
        return auf_der_regierungsbank - (1 if row.an == "regierung" else 0)

    beifall = beifall[beifall["von"].notna() & beifall["an"].notna()]
    beifall = beifall[(beifall["von"] == "opposition") | (beifall["party"] != beifall["to_party"])]
    n = pd.Series([applaudierende(row) for row in beifall.itertuples()], index=beifall.index, dtype="float")
    # applause from a group below the speaking-time share has no side to count it in
    beifall = beifall[n > 0].assign(weight=beifall["weight"] / n[n > 0])

    def rate(von: str, an: str) -> list[float | None]:
        return quarterly_rate(
            beifall[(beifall["von"] == von) & (beifall["an"] == an)], speeches[speeches["lager"] == an], quartale
        )

    return {
        "opposition_fuer_regierung": rate("opposition", "regierung"),
        "regierung_fuer_opposition": rate("regierung", "opposition"),
        "koalition_untereinander": rate("regierung", "regierung"),
    }


def _lager(
    frame: pd.DataFrame, party_col: str, regierungen: tuple[Regierung, ...], fraktionen_by_wp: dict[int, list[str]]
) -> pd.Series:
    """Side per row: "regierung", "opposition" or None (caretaker phase, government bench, no fraktion)."""
    tage = frame["date"].dt.strftime("%Y-%m-%d")
    regierung = {tag: regierung_am(regierungen, tag) for tag in tage.unique()}

    def side(tag: str, party: str, wp: int) -> str | None:
        r = regierung[tag]
        if r is None or r.geschaeftsfuehrend or party not in fraktionen_by_wp.get(wp, []):
            return None
        return "regierung" if party in r.parteien else "opposition"

    return pd.Series(
        [side(tag, party, wp) for tag, party, wp in zip(tage, frame[party_col], frame["wahlperiode"])],
        index=frame.index,
        dtype="object",
    )
