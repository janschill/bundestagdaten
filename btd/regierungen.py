"""Who governed when: government timelines per parliament.

A timeline lists each cabinet with the day it took office and the fraktionen
that formed it; a cabinet governs until the next entry starts. A caretaker
(geschäftsführend) phase is its own entry: it begins when a newly elected
parliament first meets and lasts until the next cabinet takes office. Party
names match the canonical fraktion names used by the parsers, so the site can
mark governing fraktionen in its charts.
"""

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Regierung:
    """One cabinet: when it took office and which fraktionen formed it."""

    von: str  # ISO date the cabinet took office
    parteien: tuple[str, ...]
    name: str  # cabinet name, e.g. "Scholz"; minority governments as "Scholz (Minderheit)"
    geschaeftsfuehrend: bool = False  # caretaker phase: in office, but not a governing majority


BUNDESTAG = (
    Regierung("2013-12-17", ("CDU/CSU", "SPD"), "Merkel III"),
    Regierung("2017-10-24", ("CDU/CSU", "SPD"), "Merkel III (geschäftsführend)", geschaeftsfuehrend=True),
    Regierung("2018-03-14", ("CDU/CSU", "SPD"), "Merkel IV"),
    Regierung("2021-10-26", ("CDU/CSU", "SPD"), "Merkel IV (geschäftsführend)", geschaeftsfuehrend=True),
    Regierung("2021-12-08", ("SPD", "Grüne", "FDP"), "Scholz"),
    # FDP ministers left the coalition on 7 November 2024
    Regierung("2024-11-07", ("SPD", "Grüne"), "Scholz (Minderheit)"),
    Regierung("2025-03-25", ("SPD", "Grüne"), "Scholz (geschäftsführend)", geschaeftsfuehrend=True),
    Regierung("2025-05-06", ("CDU/CSU", "SPD"), "Merz"),
)


def regierung_am(regierungen: tuple[Regierung, ...], tag: str) -> Regierung | None:
    """The cabinet in office on `tag` (ISO date), or None before the first one."""
    im_amt = [r for r in regierungen if r.von <= tag]
    return im_amt[-1] if im_amt else None


def regierungsphasen(regierungen: tuple[Regierung, ...], von: str, bis: str) -> list[dict[str, str | list[str]]]:
    """The cabinets in office between `von` and `bis` (ISO dates), clipped to that range.

    Returns JSON-ready dicts with von, bis, parteien and name, oldest first.
    """
    phasen = []
    for i, regierung in enumerate(regierungen):
        ende = regierungen[i + 1].von if i + 1 < len(regierungen) else None
        # a cabinet ends the day before its successor takes office
        letzter_tag = (date.fromisoformat(ende) - timedelta(days=1)).isoformat() if ende else bis
        if letzter_tag < von or regierung.von > bis:
            continue
        phasen.append(
            {
                "von": max(regierung.von, von),
                "bis": min(letzter_tag, bis),
                "parteien": list(regierung.parteien),
                "name": regierung.name,
                "geschaeftsfuehrend": regierung.geschaeftsfuehrend,
            }
        )
    return phasen


def regierungsfraktionen(phasen: list[dict[str, str | list[str]]]) -> list[str]:
    """Fraktionen of the longest-serving cabinet in `phasen`: the period's government at a glance.

    Caretaker phases don't count: a term that opens with weeks of caretaker
    government and then elects a new cabinet is governed by the new one.
    """
    im_amt = [p for p in phasen if not p.get("geschaeftsfuehrend")]
    if not im_amt:
        return []
    laengste = max(im_amt, key=lambda p: date.fromisoformat(p["bis"]) - date.fromisoformat(p["von"]))
    return list(laengste["parteien"])
