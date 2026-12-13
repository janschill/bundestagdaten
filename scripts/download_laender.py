"""Download Landtag plenary protocols into data/landtage/<slug>/.

    uv run scripts/download_laender.py                  # every supported Land
    uv run scripts/download_laender.py sachsen-anhalt   # just these

Only missing sittings are fetched; PDF-based Länder store the extracted text,
which needs pdftotext (poppler) on the PATH.
"""

import sys
from pathlib import Path

from btd.laender import LAENDER, LAENDER_BY_SLUG

DEST = Path(__file__).resolve().parent.parent / "data" / "landtage"


def main(slugs: list[str]) -> None:
    unknown = [slug for slug in slugs if slug not in LAENDER_BY_SLUG]
    if unknown:
        sys.exit(f"unknown Land: {', '.join(unknown)} (known: {', '.join(LAENDER_BY_SLUG)})")
    laender = [LAENDER_BY_SLUG[slug] for slug in slugs] if slugs else [land for land in LAENDER if land.available]
    for land in laender:
        if not land.available:
            sys.exit(f"{land.name}: no adapter yet")
        for wp in land.wahlperioden:
            fetched = land.download(DEST / land.slug, wp)
            print(f"{land.name} WP {wp}: {fetched} new")


if __name__ == "__main__":
    main(sys.argv[1:])
