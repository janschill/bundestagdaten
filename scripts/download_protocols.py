"""Download Bundestag plenary protocols from the open data portal.

WP19+ come as individual structured XMLs (data/protocols/), listed per term
behind an AJAX endpoint. WP1-18 exist only as one ZIP of plain-text XMLs per
term (data/archives/pp<NN>.zip); they are parsed straight from the archive.
"""

import json
import re
import sys
import time
from pathlib import Path

import requests

LIST_IDS = {
    21: "1058442-1058442",
    20: "866354-866354",
    19: "543410-543410",
}
ARCHIVE_LIST_ID = "488214-488214"  # pp01.zip … pp19.zip, one per term
BASE = "https://www.bundestag.de"
DATA_DIR = Path(__file__).resolve().parent.parent / "data" / "protocols"
ARCHIVE_DIR = Path(__file__).resolve().parent.parent / "data" / "archives"
REFRESH_RECENT = 30  # newest protocols of the running term, re-fetched every run (~45 MB)
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "de-DE,de;q=0.9",
}


def list_protocol_urls(term: int) -> list[str]:
    """Page through the filterlist endpoint until it returns an empty page.

    August 2026 markup: 10 items per page, each linked twice (icon + title
    anchor), no data-hits/data-nextoffset attributes anymore. The offset
    parameter counts items, so advance by unique URLs per page.
    """
    urls: list[str] = []
    offset = 0
    session = requests.Session()
    session.headers.update(HEADERS)
    while True:
        resp = session.get(
            f"{BASE}/ajax/filterlist/de/services/opendata/{LIST_IDS[term]}",
            params={"noFilterSet": "true", "offset": offset},
            timeout=30,
        )
        resp.raise_for_status()
        page = list(dict.fromkeys(
            re.findall(r'href="(https://www\.bundestag\.de/resource/blob/\d+/\d+\.xml)"', resp.text)
        ))
        if not page:
            if offset == 0:
                raise RuntimeError(f"no protocol links at offset 0: {resp.text[:500]!r}")
            return list(dict.fromkeys(urls))
        urls.extend(page)
        offset += len(page)


def fetch(url: str) -> bytes:
    for attempt in range(4):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=60)
            resp.raise_for_status()
            return resp.content
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(2**attempt)
    raise AssertionError("unreachable")


def list_archive_urls() -> dict[int, str]:
    """Map term -> ZIP URL from the historical-archives list."""
    urls: dict[int, str] = {}
    offset = 0
    while True:
        resp = requests.get(
            f"{BASE}/ajax/filterlist/de/services/opendata/{ARCHIVE_LIST_ID}",
            params={"noFilterSet": "true", "offset": offset},
            headers=HEADERS,
            timeout=30,
        )
        resp.raise_for_status()
        page = {
            int(m.group(2)): m.group(1)
            for m in re.finditer(r'href="(https://www\.bundestag\.de/resource/blob/\d+/pp(\d+)\.zip)"', resp.text)
        }
        new = {term: url for term, url in page.items() if term not in urls}
        if not new:
            return urls
        urls.update(new)
        offset += len(page)


def download(term: int) -> None:
    if term >= 19:
        download_term(term)
        return
    target = ARCHIVE_DIR / f"pp{term:02d}.zip"
    if target.exists():
        return
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
    content = fetch(list_archive_urls()[term])
    target.write_bytes(content)
    print(f"WP{term}: downloaded {target.name} ({len(content) // 1024 // 1024} MB)")


def download_term(term: int) -> None:
    """Fetch new protocols and re-fetch those the Bundestag has re-published.

    Protocols get corrected after their first release, sometimes substantially:
    in December 2026 sittings 105 and 108 of WP21 had gained whole debates
    (28 and 50 speeches) over the copies cached in CI. Whether a correction gets a
    new blob URL is undocumented, so both cases are covered: a changed URL (the
    manifest data/protocols/urls.json) triggers a re-fetch, and the newest
    sittings of the running term are re-fetched on every run regardless.
    """
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    manifest_path = DATA_DIR / "urls.json"
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else {}
    urls = list_protocol_urls(term)
    print(f"WP{term}: {len(urls)} protocols listed")
    names = sorted(url.rsplit("/", 1)[-1] for url in urls)
    recent = set(names[-REFRESH_RECENT:]) if term == max(LIST_IDS) else set()
    for url in urls:
        name = url.rsplit("/", 1)[-1]
        target = DATA_DIR / name
        if target.exists() and manifest.get(name) == url and name not in recent:
            continue
        content = fetch(url)
        if not target.exists() or target.read_bytes() != content:
            target.write_bytes(content)
            print(f"  downloaded {name} ({len(content) // 1024} KB)")
        manifest[name] = url
    manifest_path.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n")


if __name__ == "__main__":
    for term in [int(arg) for arg in sys.argv[1:]] or [21]:
        download(term)
