"""Registry of the 16 Landtage.

Each Land with an adapter can be downloaded, parsed and exported; the others
are listed on the site as not yet available. Adding a Land means writing a
module with `download(dest, wahlperiode)` and `load_term(data_dir, wahlperiode)`
that emits btd.parse Speech / KommentarEvent records, and filling in its entry
here. The site picks it up from the exported index without HTML or JS edits.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from btd.laender import sachsen_anhalt
from btd.parse import KommentarEvent, Speech
from btd.regierungen import Regierung


@dataclass(frozen=True)
class Land:
    """One Landtag and, once supported, how to fetch and parse its protocols."""

    slug: str
    name: str
    parlament: str  # genitive, for page copy: "des Landtages von Sachsen-Anhalt"
    wahlperioden: tuple[int, ...] = ()
    download: Callable[[Path, int], int] | None = None
    load_term: Callable[[Path, int], tuple[list[Speech], list[KommentarEvent]]] | None = None
    hinweis: str = ""  # Land-specific note on the protocol notation, shown on its pages
    hinweise_wp: dict[int, str] = field(default_factory=dict)  # notes for single Wahlperioden
    regierungen: tuple[Regierung, ...] = ()  # cabinets, oldest first (see btd.regierungen)

    @property
    def available(self) -> bool:
        return self.download is not None and self.load_term is not None


LAENDER = [
    Land("baden-wuerttemberg", "Baden-Württemberg", "des Landtages von Baden-Württemberg"),
    Land("bayern", "Bayern", "des Bayerischen Landtages"),
    Land("berlin", "Berlin", "des Abgeordnetenhauses von Berlin"),
    Land("brandenburg", "Brandenburg", "des Landtages Brandenburg"),
    Land("bremen", "Bremen", "der Bremischen Bürgerschaft"),
    Land("hamburg", "Hamburg", "der Hamburgischen Bürgerschaft"),
    Land("hessen", "Hessen", "des Hessischen Landtages"),
    Land("mecklenburg-vorpommern", "Mecklenburg-Vorpommern", "des Landtages Mecklenburg-Vorpommern"),
    Land("niedersachsen", "Niedersachsen", "des Niedersächsischen Landtages"),
    Land("nordrhein-westfalen", "Nordrhein-Westfalen", "des Landtages Nordrhein-Westfalen"),
    Land("rheinland-pfalz", "Rheinland-Pfalz", "des Landtages Rheinland-Pfalz"),
    Land("saarland", "Saarland", "des Landtages des Saarlandes"),
    Land("sachsen", "Sachsen", "des Sächsischen Landtages"),
    Land(
        "sachsen-anhalt",
        "Sachsen-Anhalt",
        "des Landtages von Sachsen-Anhalt",
        wahlperioden=(8, 9),
        download=sachsen_anhalt.download,
        load_term=sachsen_anhalt.load_term,
        hinweis=(
            "Der Landtag von Sachsen-Anhalt protokolliert neben Beifall auch „Zustimmung“. "
            "Sie ist in den Beifall-Auswertungen nicht enthalten. "
            "Quelle sind die Stenografischen Berichte als PDF."
        ),
        regierungen=(
            Regierung("2016-04-25", ("CDU", "SPD", "Grüne"), "Haseloff II"),
            Regierung("2021-07-06", ("CDU", "SPD", "Grüne"), "Haseloff II (geschäftsführend)", geschaeftsfuehrend=True),
            Regierung("2021-09-16", ("CDU", "SPD", "FDP"), "Haseloff III"),
            Regierung("2026-01-28", ("CDU", "SPD", "FDP"), "Schulze"),
            Regierung("2026-10-06", ("CDU", "SPD", "FDP"), "Schulze (geschäftsführend)", geschaeftsfuehrend=True),
            Regierung("2026-12-08", ("AfD",), "Siegmund (Minderheit)"),
        ),
        hinweise_wp={
            8: (
                "Bis zur 17. Sitzung (April 2022) vermerken die Protokolle Beifall ohne Fraktion; "
                "die Fraktionslinien setzen deshalb erst danach ein. Die Wörter dieser Sitzungen "
                "zählen in den Matrizen mit, die Raten der 8. Wahlperiode sind dadurch etwas zu niedrig."
            ),
        },
    ),
    Land("schleswig-holstein", "Schleswig-Holstein", "des Schleswig-Holsteinischen Landtages"),
    Land("thueringen", "Thüringen", "des Thüringer Landtages"),
]

LAENDER_BY_SLUG = {land.slug: land for land in LAENDER}
