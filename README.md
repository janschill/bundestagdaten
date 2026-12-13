# bundestagsdaten.de

Analytics on German Bundestag open data. Starting with the plenary protocol
`<kommentar>` metadata (Beifall, Zurufe, Lachen …), heading toward a website
at [bundestagsdaten.de](https://bundestagsdaten.de).

## How it works

Fully serverless: `.github/workflows/publish.yml` runs daily, downloads any
new protocol XMLs (cached between runs, never committed), regenerates the
JSON aggregates in `site/data/`, commits them, and deploys `site/` to
GitHub Pages.

## Layout

- `scripts/download_protocols.py`: downloads plenary protocol XMLs from the
  [Bundestag open data portal](https://www.bundestag.de/services/opendata)
  into `data/protocols/` (`uv run scripts/download_protocols.py 19 20 21`)
  and re-fetches protocols the Bundestag has corrected since (changed URL, or one
  of the 30 newest sittings)
- `btd/parse.py`: parses the `dbtplenarprotokoll` XML into speeches and
  structured kommentar events (kind, source fraktion/person, partial applause,
  verbatim quotes)
- `btd/frames.py`: pandas DataFrames + party colors + interaction matrices
- `btd/regierungen.py`: who governed when (cabinets and their fraktionen),
  shown on every Wahlperiode page and marked in the matrices
- `scripts/export_json.py`: writes the site's data files to `site/data/`
- `btd/laender/`: the Landtage. `__init__.py` lists all 16 Länder; a Land
  with an adapter module (so far `sachsen_anhalt.py`) is downloaded, parsed
  into the same `Speech`/`KommentarEvent` records and exported to
  `site/data/land/<slug>/`, shown under `/land/`
- `scripts/download_laender.py`: downloads Landtag protocols into
  `data/landtage/<slug>/` (`uv run scripts/download_laender.py`; PDF-based
  Länder need `pdftotext` from poppler)
- `site/`: the static website (plain HTML/CSS/JS, no dependencies)
- `notebooks/01_kommentare.ipynb`: first exploration: applause matrix,
  heckling matrix, top speakers/hecklers, self-applause shares

## Setup

```sh
uv sync
uv run scripts/download_protocols.py 19 20 21   # ~540 XMLs, ~450 MB
uv run jupyter lab notebooks/
```

## Local site

```sh
uv run scripts/export_json.py
python3 -m http.server -d site
```

## Adding a Land

Write `btd/laender/<land>.py` with `download(dest, wahlperiode)` and
`load_term(data_dir, wahlperiode)` returning `btd.parse` records, register it
in `btd/laender/__init__.py` (including its cabinets in `regierungen`, see
`btd/regierungen.py`), and add tests under `tests/`. Fraktionen are read
from the parsed speeches; the `/land/` pages need no changes. Party names the
site has not seen yet need an entry in `PARTY_COLORS` (`btd/frames.py`) and
`GRAMMAR` (`site/charts.js`).

```sh
uv run pytest
```

## Data notes

- Kommentar attribution coverage: ~99% of events classified and attributed.
- The Bundestag XML occasionally doubles text nodes ("SPDSPD") — the parser
  de-doubles them.
- Speaker `id` is the stable MDB id, joinable with MDB_STAMMDATEN.XML for
  biographic data.
- Government members speak without a fraktion in the protocol; `Speech.party`
  then carries their role (e.g. "Bundesminister BMI").
- Sachsen-Anhalt: the Stenografische Berichte are two-column PDFs; text is
  extracted per column (plain pdftotext splices the columns). "Zustimmung" is
  a separate kind and not counted as Beifall. Until sitting 8/17 (April 2022)
  applause was protocolled without a fraktion. Unparseable sittings are
  skipped with a warning.
