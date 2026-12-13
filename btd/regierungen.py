"""Who governed when: government timelines per parliament.

A timeline lists each cabinet with the day it took office and the fraktionen
that formed it; a cabinet governs until the next one takes office, including
any caretaker (geschäftsführend) phase. Party names match the canonical
fraktion names used by the parsers, so the site can mark governing fraktionen
in its charts.
"""

from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class Regierung:
    """One cabinet: when it took office and which fraktionen formed it."""

    von: str  # ISO date the cabinet took office
    parteien: tuple[str, ...]
    name: str  # cabinet name, e.g. "Scholz"; minority governments as "Scholz (Minderheit)"


BUNDESTAG = (
    Regierung("2013-12-17", ("CDU/CSU", "SPD"), "Merkel III"),
    Regierung("2018-03-14", ("CDU/CSU", "SPD"), "Merkel IV"),
    Regierung("2021-12-08", ("SPD", "Grüne", "FDP"), "Scholz"),
    # FDP ministers left the coalition on 7 November 2024
    Regierung("2024-11-07", ("SPD", "Grüne"), "Scholz (Minderheit)"),
    Regierung("2025-05-06", ("CDU/CSU", "SPD"), "Merz"),
)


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
            }
        )
    return phasen


def regierungsfraktionen(phasen: list[dict[str, str | list[str]]]) -> list[str]:
    """Fraktionen of the longest-serving cabinet in `phasen`: the period's government at a glance."""
    if not phasen:
        return []
    laengste = max(phasen, key=lambda p: date.fromisoformat(p["bis"]) - date.fromisoformat(p["von"]))
    return list(laengste["parteien"])
