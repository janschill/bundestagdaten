"""Export the kommentar aggregates as static JSON for the website.

Reads data/protocols/*.xml, writes site/data/ — per-Wahlperiode aggregates in
wp<N>/, cross-period trends in trends.json, and a meta.json index. Landtage
from btd.laender go to site/data/land/<slug>/ in the same per-Wahlperiode
shape, plus land/index.json listing all 16 Länder. Everything the site shows
is precomputed here; the frontend does no aggregation.
"""

import json
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from btd.frames import FRAKTIONEN_BY_WP, PARTY_COLORS, build_frames, interaction_matrix, load_frames
from btd.laender import LAENDER, Land
from btd.parse_legacy import load_archive, modern_sitting_counts
from btd.regierungen import BUNDESTAG as BUNDESTAG_REGIERUNGEN
from btd.regierungen import Regierung, regierungsfraktionen, regierungsphasen
from btd.trends import beifall_fremd_je_fraktion, lager_series

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data" / "protocols"
ARCHIVE_DIR = ROOT / "data" / "archives"
LAND_DATA_DIR = ROOT / "data" / "landtage"
OUT_DIR = ROOT / "site" / "data"
BUNDESTAG = "des Deutschen Bundestages"


def matrix_rows(matrix) -> list[list[float]]:
    return [[round(v, 2) for v in row] for row in matrix.to_numpy().tolist()]


def period_series(
    speeches: pd.DataFrame, events: pd.DataFrame, freq: str, label_key: str, fraktionen: set[str]
) -> dict:
    """Per-period rates: weighted events per speech and the cross-fraktion
    applause share (within attributed applause; government speeches carry a
    role instead of a fraktion and are excluded from the share)."""
    period = lambda df: df["date"].dt.to_period(freq)  # noqa: E731

    reden = speeches.groupby(period(speeches)).size()
    by_kind = {
        kind: events[events["kind"].isin(kinds)].groupby(period(events))["weight"].sum().reindex(reden.index, fill_value=0.0)
        for kind, kinds in {
            "beifall": ["beifall"],
            "zurufe": ["zuruf"],
            "lachen": ["lachen", "heiterkeit"],
        }.items()
    }

    attributed = events[
        (events["kind"] == "beifall") & events["party"].isin(fraktionen) & events["to_party"].isin(fraktionen)
    ]
    total = attributed.groupby(period(attributed))["weight"].sum().reindex(reden.index, fill_value=0.0)
    fremd = attributed[attributed["party"] != attributed["to_party"]]
    fremd_sum = fremd.groupby(period(fremd))["weight"].sum().reindex(reden.index, fill_value=0.0)

    return {
        label_key: [str(p) for p in reden.index],
        "reden": [int(n) for n in reden],
        "beifall_fremd_anteil": [round(f / t, 3) if t else None for f, t in zip(fremd_sum, total)],
        "beifall_pro_rede": [round(v / n, 2) for v, n in zip(by_kind["beifall"], reden)],
        "zurufe_pro_rede": [round(v / n, 2) for v, n in zip(by_kind["zurufe"], reden)],
        "lachen_pro_rede": [round(v / n, 2) for v, n in zip(by_kind["lachen"], reden)],
    }


def export_wahlperiode(
    wp: int,
    speeches: pd.DataFrame,
    events: pd.DataFrame,
    fraktionen: list[str],
    out: Path,
    regierungen: tuple[Regierung, ...],
    laufend: bool,
) -> dict:
    """Write one Wahlperiode's JSON files to `out`; returns its meta.json entry.

    `laufend` marks the running Wahlperiode: its government timeline extends to
    today, so a cabinet newer than the latest protocol still shows.
    """
    von = speeches["date"].min().strftime("%Y-%m-%d")
    bis = speeches["date"].max().strftime("%Y-%m-%d")
    heute = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    phasen = regierungsphasen(regierungen, von, max(bis, heute) if laufend else bis)
    if laufend and phasen:
        phasen[-1]["laufend"] = True

    write(out / "matrices.json", {
        "fraktionen": fraktionen,
        # governing parties may have left parliament (FDP in Sachsen-Anhalt WP9)
        "colors": {
            p: PARTY_COLORS[p] for p in [*fraktionen, *(q for ph in phasen for q in ph["parteien"])] if p in PARTY_COLORS
        },
        # rows: party of the speaker on the lectern, cols: fraktion reacting;
        # values: weighted events per speech held (see interaction_matrix)
        "beifall": matrix_rows(interaction_matrix(events, speeches, "beifall", fraktionen)),
        "zuruf": matrix_rows(interaction_matrix(events, speeches, "zuruf", fraktionen)),
        # cabinets in office during the Wahlperiode; the charts mark the fraktionen
        # of the longest-serving cabinet within the protocolled sittings
        "regierung": phasen,
        "regierungsfraktionen": [
            p for p in regierungsfraktionen(regierungsphasen(regierungen, von, bis)) if p in fraktionen
        ],
    })

    spoken = speeches.groupby(["speaker", "party"]).agg(
        n_reden=("rede_id", "size"), woerter=("words", "sum")
    ).reset_index()
    named = events[(events["kind"] == "zuruf") & (events["person"] != "")]

    received = events[
        (events["kind"] == "beifall")
        & events["party"].isin(fraktionen)
        & events["to_party"].isin(fraktionen)
    ]
    totals = received.groupby("to_party")["weight"].sum()
    own = received[received["party"] == received["to_party"]].groupby("to_party")["weight"].sum()
    share = (own / totals).reindex(fraktionen).dropna()
    write(out / "selbstapplaus.json", [
        {"party": party, "share": round(value, 3)}
        for party, value in share.sort_values(ascending=False).items()
    ])

    quotes = events[events["quote"] != ""].dropna(subset=["date"])
    frequent = quotes["quote"].value_counts().head(12)
    recent = quotes.sort_values("date").tail(20).iloc[::-1]
    write(out / "zitate.json", {
        "gesamt": int(len(quotes)),
        "jahre": sorted(quotes["date"].dt.year.unique().tolist()),
        "haeufig": [{"quote": quote, "n": int(n)} for quote, n in frequent.items()],
        "zuletzt": [
            {
                "quote": r.quote, "person": r.person, "party": r.party,
                "to_speaker": r.to_speaker, "to_party": r.to_party,
                "date": r.date.strftime("%Y-%m-%d"),
            }
            for r in recent.itertuples()
        ],
    })

    # drill-down page data: within-WP timeline (monthly, plus per-fraktion
    # heckling), full person lists, the whole quote archive (one file per
    # year, fetched on demand), per-sitting stats
    reden_je_monat = speeches.groupby(speeches["date"].dt.to_period("M")).size()
    zurufe = events[(events["kind"] == "zuruf") & events["party"].isin(fraktionen)].copy()
    zurufe["monat"] = zurufe["date"].dt.to_period("M")
    zurufe_je_fraktion = {}
    for party in fraktionen:
        summe = (
            zurufe[zurufe["party"] == party]
            .groupby("monat")["weight"].sum()
            .reindex(reden_je_monat.index, fill_value=0.0)
        )
        zurufe_je_fraktion[party] = [round(v / n, 2) for v, n in zip(summe, reden_je_monat)]
    # who applauds whom, monthly, per 1,000 words spoken by the receiving
    # fraktion (the dyadic view of Küpfer/Müller/Stecker 2025, fig. 2)
    monat_woerter = (
        speeches.assign(monat=speeches["date"].dt.to_period("M"))
        .groupby(["monat", "party"])["words"].sum()
    )
    beifall = events[
        (events["kind"] == "beifall") & events["party"].isin(fraktionen) & events["to_party"].isin(fraktionen)
    ].copy()
    beifall["monat"] = beifall["date"].dt.to_period("M")
    beifall_sums = beifall.groupby(["monat", "to_party", "party"])["weight"].sum()
    beifall_dyaden = {}
    for to_party in fraktionen:
        beifall_dyaden[to_party] = {}
        for from_party in fraktionen:
            rates = []
            for monat in reden_je_monat.index:
                woerter = monat_woerter.get((monat, to_party), 0)
                summe = beifall_sums.get((monat, to_party, from_party), 0.0)
                rates.append(round(summe / (woerter / 1000), 2) if woerter else None)
            beifall_dyaden[to_party][from_party] = rates

    write(out / "verlauf.json", period_series(speeches, events, "M", "monate", set(fraktionen)) | {
        "fraktionen": fraktionen,
        "zurufe_je_fraktion": zurufe_je_fraktion,
        "beifall_dyaden": beifall_dyaden,
    })

    all_speakers = (
        events[events["kind"] == "beifall"]
        .groupby(["to_speaker", "to_party"], as_index=False)["weight"].sum()
        .merge(spoken, left_on=["to_speaker", "to_party"], right_on=["speaker", "party"], how="right")
        .fillna({"weight": 0.0})
    )
    all_speakers = all_speakers[all_speakers["n_reden"] >= 5]
    all_speakers["rate"] = all_speakers["weight"] / (all_speakers["woerter"] / 1000)
    write(out / "personen.json", {
        "redner": [
            {"name": r.speaker, "party": r.party, "reden": int(r.n_reden), "rate": round(r.rate, 1)}
            for r in all_speakers.sort_values(["rate", "speaker"], ascending=[False, True]).itertuples()
        ],
        "zwischenrufer": [
            {"person": r.person, "party": r.party, "n": int(r.n)}
            for r in named.groupby(["person", "party"]).size().rename("n").reset_index()
            .sort_values(["n", "person"], ascending=[False, True]).itertuples()
        ],
    })

    # compact rows [quote, person, party, to_speaker, date] — these files are
    # large (thousands of quotes per year), so no repeated object keys
    for year, group in quotes.groupby(quotes["date"].dt.year):
        chronological = group.sort_values("date", ascending=False)
        write(out / f"zitate-{year}.json", [
            [r.quote, r.person, r.party, r.to_speaker, r.date.strftime("%Y-%m-%d")]
            for r in chronological.itertuples()
        ])

    per_sitting = speeches.groupby(["sitzung", "date"]).size().rename("reden").reset_index()
    kind_counts = {
        kind: events[events["kind"].isin(kinds)].groupby("sitzung")["weight"].sum()
        for kind, kinds in {"beifall": ["beifall"], "zurufe": ["zuruf"], "lachen": ["lachen", "heiterkeit"]}.items()
    }
    write(out / "sitzungen.json", [
        {
            "nr": int(r.sitzung),
            "datum": r.date.strftime("%Y-%m-%d"),
            "reden": int(r.reden),
            **{kind: int(kind_counts[kind].get(r.sitzung, 0)) for kind in kind_counts},
        }
        for r in per_sitting.sort_values("sitzung").itertuples()
    ])

    tausend_woerter = speeches["words"].sum() / 1000

    def kind_weight(kinds: list[str]) -> float:
        return events.loc[events["kind"].isin(kinds), "weight"].sum()

    received_total = received["weight"].sum()
    return {
        "wp": wp,
        "sitzungen": int(speeches["sitzung"].nunique()),
        "reden": int(len(speeches)),
        "ereignisse": int(len(events)),
        "von": von,
        "bis": bis,
        "fraktionen": fraktionen,
        "regierung": phasen,
        # headline figures for the overview cards, comparable across Wahlperioden
        "kennzahlen": {
            "beifall_je_1000": round(kind_weight(["beifall"]) / tausend_woerter, 1),
            "zurufe_je_1000": round(kind_weight(["zuruf"]) / tausend_woerter, 1),
            "beifall_fremd_anteil": round(
                received.loc[received["party"] != received["to_party"], "weight"].sum() / received_total, 3
            ) if received_total else None,
        },
    }


def export_trends(speeches: pd.DataFrame, events: pd.DataFrame, regierungen: tuple[Regierung, ...]) -> None:
    """Quarterly series across all Wahlperioden."""
    fraktionen = [p for p in PARTY_COLORS if any(p in parties for parties in FRAKTIONEN_BY_WP.values())]
    series = period_series(speeches, events, "Q", "quartale", set(fraktionen))
    quartale = pd.PeriodIndex(series["quartale"], freq="Q")

    speeches = speeches.assign(quartal=speeches["date"].dt.to_period("Q"))
    beifall = events[
        (events["kind"] == "beifall") & events["party"].isin(fraktionen) & events["to_party"].isin(fraktionen)
    ]
    beifall = beifall.assign(quartal=beifall["date"].dt.to_period("Q"))

    write(OUT_DIR / "trends.json", series | {
        "wp_marken": [
            {"wp": int(wp), "von": group["date"].min().strftime("%Y-%m-%d")}
            for wp, group in speeches.groupby("wahlperiode")
        ],
        "colors": {p: PARTY_COLORS[p] for p in fraktionen},
        "beifall_fremd_je_fraktion": beifall_fremd_je_fraktion(speeches, beifall, fraktionen, quartale),
        "lager": lager_series(speeches, beifall, regierungen, FRAKTIONEN_BY_WP, quartale),
    })


def export_history() -> None:
    """Yearly kind counts per 10,000 words, 1949 to today, across both formats.

    Counted once per kommentar segment (see btd.parse_legacy), so the
    unattributed early decades and the structured present are comparable.
    """
    sittings = [s for zip_path in sorted(ARCHIVE_DIR.glob("pp*.zip")) for s in load_archive(zip_path)]
    sittings += [modern_sitting_counts(path) for path in sorted(DATA_DIR.glob("*.xml"))]
    if not sittings:
        return
    frame = pd.DataFrame(
        {
            "year": int(s.date[-4:]),
            "words": s.words,
            "beifall": s.counts["beifall"],
            "zurufe": s.counts["zuruf"],
            "lachen": s.counts["lachen"] + s.counts["heiterkeit"],
        }
        for s in sittings
    )
    yearly = frame.groupby("year").sum()
    yearly["sitzungen"] = frame.groupby("year").size()
    per10k = lambda kind: [round(v / w * 10_000, 2) for v, w in zip(yearly[kind], yearly["words"])]  # noqa: E731

    write(OUT_DIR / "seit1949.json", {
        "jahre": [int(y) for y in yearly.index],
        "sitzungen": [int(n) for n in yearly["sitzungen"]],
        "beifall": per10k("beifall"),
        "zurufe": per10k("zurufe"),
        "lachen": per10k("lachen"),
    })


def write_wp_page(page_dir: Path, wp: int, parlament: str, data_dir: Path, back: str, hinweis: str = "") -> None:
    """Stamp out one drill-down page from site/wp/template.html.

    Paths in the template are relative, so the page works at any depth:
    {{ROOT}} leads back to site/, {{DATA}} to the Wahlperiode's data tree.
    """
    site = ROOT / "site"
    root = "../" * len(page_dir.relative_to(site).parts)
    replacements = {
        "{{WP}}": str(wp),
        "{{ROOT}}": root,
        "{{DATA}}": root + data_dir.relative_to(site).as_posix() + "/",
        "{{PARLAMENT}}": parlament,
        "{{BACK}}": back,
        "{{HINWEIS}}": f'<p class="note hinweis">{hinweis}</p>' if hinweis else "",
    }
    page = (site / "wp" / "template.html").read_text(encoding="utf-8")
    for placeholder, value in replacements.items():
        page = page.replace(placeholder, value)
    page_dir.mkdir(parents=True, exist_ok=True)
    (page_dir / "index.html").write_text(page, encoding="utf-8")
    print(f"wrote {(page_dir / 'index.html').relative_to(ROOT)}")


def landtag_fraktionen(speeches: pd.DataFrame, min_reden: int = 5) -> list[str]:
    """Fraktionen of a Landtag Wahlperiode, read from who spoke.

    Derived from the data rather than configured: Landtag compositions change
    with every election and a fraktion that speaks is a fraktion that sits.
    Ordered like PARTY_COLORS, so matrices keep their layout between runs.
    """
    counts = speeches.loc[~speeches["is_government"], "party"].value_counts()
    return [p for p in PARTY_COLORS if p != "fraktionslos" and counts.get(p, 0) >= min_reden]


def export_land(land: Land) -> list[dict]:
    """Export every downloaded Wahlperiode of one Land; returns their meta entries."""
    out = OUT_DIR / "land" / land.slug
    page_root = ROOT / "site" / "land" / land.slug
    wahlperioden = []
    for wp in land.wahlperioden:
        speeches, events = land.load_term(LAND_DATA_DIR / land.slug, wp)
        if not speeches:
            continue
        sdf, edf = build_frames(speeches, events)
        fraktionen = landtag_fraktionen(sdf)
        laufend = wp == max(land.wahlperioden)
        wahlperioden.append(export_wahlperiode(wp, sdf, edf, fraktionen, out / f"wp{wp}", land.regierungen, laufend))
        hinweis = " ".join(filter(None, [land.hinweis, land.hinweise_wp.get(wp, "")]))
        write_wp_page(page_root / "wp" / str(wp), wp, land.parlament, out, back="../../../", hinweis=hinweis)
    if not wahlperioden:
        return []
    write(out / "meta.json", {"name": land.name, "parlament": land.parlament, "wahlperioden": wahlperioden})
    # /land/<slug>/ itself opens the latest Wahlperiode
    latest = wahlperioden[-1]["wp"]
    (page_root / "index.html").write_text(
        f'<!doctype html>\n<html lang="de"><head><meta charset="utf-8">'
        f'<meta http-equiv="refresh" content="0; url=wp/{latest}/">'
        f'<link rel="canonical" href="wp/{latest}/"><title>{land.name} · bundestagsdaten.de</title></head>'
        f'<body><a href="wp/{latest}/">{land.name}: {latest}. Wahlperiode</a></body></html>\n',
        encoding="utf-8",
    )
    return wahlperioden


def export_laender() -> None:
    """All 16 Länder for /land/, with data for those that have an adapter and downloads."""
    index = []
    for land in LAENDER:
        wahlperioden = export_land(land) if land.available else []
        index.append({
            "slug": land.slug,
            "name": land.name,
            "available": bool(wahlperioden),
            "wahlperioden": [
                {key: entry[key] for key in ("wp", "sitzungen", "reden", "von", "bis")} for entry in wahlperioden
            ],
        })
    write(OUT_DIR / "land" / "index.json", {"laender": index})


def export() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    present = sorted({int(path.name[:2]) for path in DATA_DIR.glob("*.xml")})
    for wp in present:
        write_wp_page(ROOT / "site" / "wp" / str(wp), wp, BUNDESTAG, OUT_DIR, back="../../")

    wahlperioden = []
    all_speeches, all_events = [], []
    for wp in present:
        speeches, events = load_frames(DATA_DIR, wp)
        wahlperioden.append(
            export_wahlperiode(
                wp, speeches, events, FRAKTIONEN_BY_WP[wp], OUT_DIR / f"wp{wp}", BUNDESTAG_REGIERUNGEN, wp == present[-1]
            )
        )
        all_speeches.append(speeches)
        all_events.append(events)

    export_trends(
        pd.concat(all_speeches, ignore_index=True), pd.concat(all_events, ignore_index=True), BUNDESTAG_REGIERUNGEN
    )
    export_history()

    write(OUT_DIR / "meta.json", {
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wahlperioden": wahlperioden,
    })
    export_laender()


def write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {path.relative_to(ROOT)} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    export()
