"""Landtag von Sachsen-Anhalt: Stenografische Berichte (PDF) from PADOKA.

The PDFs are two-column A4. Plain pdftotext reads them in horizontal bands,
splicing left and right columns, so `extract_text` crops each column
separately and interleaves them page by page. `parse_protocol` then turns
that text into the same Speech / KommentarEvent records the Bundestag parser
produces, so the whole export pipeline applies unchanged.

Notation differs from the Bundestag: segments are separated by " - ", named
sources read "Guido Kosmehl, FDP: …" or "Zuruf von Guido Heuer, CDU", and
"Zustimmung" (agreement, e.g. desk-knocking) is protocolled separately from
"Beifall". It is kept as its own kind and not counted as applause.
"""

import re
import subprocess
import sys
import tempfile
from pathlib import Path

import requests

from btd.parse import KommentarEvent, Speech

BASE_URL = "https://padoka.landtag.sachsen-anhalt.de/files/plenum"

PAGE_WIDTH, COLUMN_SPLIT = 595, 297
CROP_TOP, CROP_BOTTOM = 60, 820  # drops the running header and page number

PARTY_PATTERNS = [
    (re.compile(r"\bAfD\b"), "AfD"),
    (re.compile(r"\bCDU\b"), "CDU"),
    (re.compile(r"\bSPD\b"), "SPD"),
    (re.compile(r"\bFDP\b"), "FDP"),
    (re.compile(r"BÜNDNIS 90/DIE GRÜNEN|\bGRÜNEN?\b|\bGrünen?\b"), "Grüne"),
    (re.compile(r"\b(?:Die |DIE )?(?:Linken?|LINKEN?)\b"), "Linke"),
    (re.compile(r"\bBSW\b"), "BSW"),
    (re.compile(r"\bfraktionslos\w*\b"), "fraktionslos"),
]
PARTY_NAMES = r"AfD|CDU|SPD|FDP|GRÜNE|BÜNDNIS 90/DIE GRÜNEN|Die Linke|DIE LINKE|BSW|fraktionslos"
GOVERNMENT_ROLE = re.compile(r"minister|staatssekretär", re.IGNORECASE)
RAPPORTEUR_ROLE = re.compile(r"^Berichterstatter(?:in)?$")
GOVERNMENT_TITLE = r"(?:Minister|Ministerin|Ministerpräsident|Ministerpräsidentin)"

KINDS = {
    "Beifall": "beifall",
    "Zustimmung": "zustimmung",
    "Zuruf": "zuruf",
    "Zurufe": "zuruf",
    "Lachen": "lachen",
    "Heiterkeit": "heiterkeit",
    "Unruhe": "unruhe",
    "Widerspruch": "widerspruch",
    "Oh": "oh",
}
MODIFIERS = {
    "Lebhafter",
    "Lebhafte",
    "Starker",
    "Starke",
    "Anhaltender",
    "Anhaltende",
    "Erneuter",
    "Großer",
    "Große",
    "Weitere",
    "Weiterer",
    "Weiter",
    "Mehrere",
    "Rhythmische",
}
KIND_WORDS = "|".join(sorted(set(KINDS) | MODIFIERS, key=len, reverse=True))
# words that end the kind list and start the attribution: "Beifall und Zustimmung | bei der CDU"
ATTRIBUTION_START = {"bei", "von", "im", "aus"}

# "100. Sitzung, Donnerstag, 13.11.2025"; early and odd issues drop the weekday,
# a comma or a dot ("1. Sitzung, 06.07.2021", "40. Sitzung, Donnerstag, 27.042023")
SITTING_RE = re.compile(r"(\d+)\.\s*Sitzung,?\s*(?:[A-Za-z]+,?\s*)?(\d{1,2})\.(\d{1,2})\.?(\d{4})")
BEGIN_RE = re.compile(r"^Beginn:\s*\d")
CHAIR_RE = re.compile(r"^(?:Alters)?(?:Vize)?[Pp]räsident(?:in)?\s[^():]{3,60}:$")
SPEAKER_RE = re.compile(r"^(?P<name>[A-ZÄÖÜ][^():]{2,60}?)(?:\s\((?P<place>[^()]+)\))?\s\((?P<role>[^()]+)\):$")

PERSON = r"[A-ZÄÖÜ][^:,()]{2,60}(?:\s\([^()]+\))?"
# the start of a new segment inside a reaction, after " - "
SEGMENT_LEAD = (
    rf"(?:{KIND_WORDS})(?!\w)"
    rf"|{PERSON},\s(?:{PARTY_NAMES})(?::|,\s[a-zäöü])"
    rf"|{GOVERNMENT_TITLE}\s[^:,]{{2,60}}(?::|,\s[a-zäöü])"
)
SEGMENT_SPLIT = re.compile(rf"\s-\s(?={SEGMENT_LEAD})")
# a " -" separator at a line end is lost in text extraction (pdftotext joins it
# like a hyphenated word): "Oh! bei der CDU -⏎Tobias Rausch, AfD: …" arrives as
# "Oh! bei der CDU Tobias Rausch, AfD: …"
MISSING_SEPARATOR = re.compile(rf"\b(AfD|CDU|SPD|FDP|GRÜNEN|LINKEN|Linken|BSW)\s(?={PERSON},\s(?:{PARTY_NAMES}):)")
REACTION_START = re.compile(rf"\((?:{SEGMENT_LEAD})")
# a broken-off sentence ("… Fördermittel - -") loses its last dash in extraction
# and is joined with the reaction that follows: "… Fördermittel - (Unruhe)"
INLINE_REACTION = re.compile(rf"^(?P<text>.*-)\s(?P<reaction>\((?:{SEGMENT_LEAD}).*)$")
QUOTED_RE = re.compile(rf"^(?P<name>{PERSON}),\s(?P<party>{PARTY_NAMES}):\s*(?P<quote>.*)$", re.DOTALL)
GOVERNMENT_QUOTED_RE = re.compile(rf"^(?P<name>{GOVERNMENT_TITLE}\s[^:]{{2,60}}):\s*(?P<quote>.*)$", re.DOTALL)
# "Guido Kosmehl, FDP, lacht" / "Minister Rainer Robra, lacht"
GESTURE_RE = re.compile(rf"^(?P<name>{PERSON})(?:,\s(?P<party>{PARTY_NAMES}))?,\s(?P<action>[a-zäöü].*)$", re.DOTALL)
NAMED_SOURCE_RE = re.compile(rf"von\s(?P<name>{PERSON}),\s(?P<party>{PARTY_NAMES})")


def protocol_url(wahlperiode: int, sitzung: int) -> str:
    return f"{BASE_URL}/wp{wahlperiode}/{sitzung:03d}stzg.pdf"


def extract_text(pdf: Path) -> str:
    """Column-ordered text of a protocol PDF; pages separated by form feeds."""
    columns = []
    for x, width in ((0, COLUMN_SPLIT), (COLUMN_SPLIT, PAGE_WIDTH - COLUMN_SPLIT)):
        result = subprocess.run(
            [
                "pdftotext",
                "-x",
                str(x),
                "-y",
                str(CROP_TOP),
                "-W",
                str(width),
                "-H",
                str(CROP_BOTTOM - CROP_TOP),
                str(pdf),
                "-",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        columns.append(result.stdout.split("\f"))
    return "\f".join(f"{left}\n{right}" for left, right in zip(*columns))


def download(dest: Path, wahlperiode: int, max_misses: int = 3) -> int:
    """Fetch missing protocols of one Wahlperiode as extracted text; returns how many were new.

    Sittings are numbered consecutively; probing stops after `max_misses`
    consecutive missing numbers (a protocol can lag a day behind the next one).
    """
    out = dest / f"wp{wahlperiode}"
    out.mkdir(parents=True, exist_ok=True)
    fetched, misses, sitzung = 0, 0, 0
    with requests.Session() as session, tempfile.TemporaryDirectory() as tmp:
        while misses < max_misses:
            sitzung += 1
            target = out / f"{sitzung:03d}.txt"
            if target.exists():
                misses = 0
                continue
            response = session.get(protocol_url(wahlperiode, sitzung), timeout=60)
            if response.status_code == 404:
                misses += 1
                continue
            response.raise_for_status()
            misses = 0
            pdf = Path(tmp) / "protocol.pdf"
            pdf.write_bytes(response.content)
            target.write_text(extract_text(pdf), encoding="utf-8")
            fetched += 1
            print(f"wp{wahlperiode}/{sitzung:03d}: {len(response.content) // 1024} KB")
    return fetched


def canonical_parties(text: str) -> list[str]:
    return [canonical for pattern, canonical in PARTY_PATTERNS if pattern.search(text)]


def _segment_kinds(segment: str) -> list[str]:
    """Kinds named before the attribution: "Lachen und Zustimmung bei der CDU" → both."""
    kinds = []
    for word in segment.split():
        word = word.rstrip(":,!")
        if word in ATTRIBUTION_START:
            break
        kind = KINDS.get(word)
        if kind and kind not in kinds:
            kinds.append(kind)
    return kinds


def parse_reaction(text: str, rede_id: str) -> list[KommentarEvent]:
    """Split one parenthesized reaction into attributed events."""
    body = text.strip()
    if body.startswith("(") and body.endswith(")"):
        body = body[1:-1]
    events = []
    for segment in SEGMENT_SPLIT.split(MISSING_SEPARATOR.sub(r"\1 - ", body.strip())):
        segment = segment.strip()
        if not segment:
            continue
        first_word = segment.split()[0].rstrip(":,!")
        if first_word in KINDS or first_word in MODIFIERS:
            events.extend(_kind_events(segment, rede_id))
            continue
        gesture = GESTURE_RE.match(segment)
        if gesture and (gesture.group("party") or GOVERNMENT_ROLE.search(gesture.group("name"))):
            action = gesture.group("action")
            kind = "lachen" if "lach" in action else "beifall" if re.search(r"klatsch|applaud", action) else "geste"
            party = (canonical_parties(gesture.group("party") or "") or ["Regierung"])[0]
            events.append(KommentarEvent(rede_id, kind, party, gesture.group("name").strip(), True, "", segment))
            continue
        quoted = QUOTED_RE.match(segment) or GOVERNMENT_QUOTED_RE.match(segment)
        if quoted:
            party = (canonical_parties(quoted.groupdict().get("party") or "") or ["Regierung"])[0]
            name, quote = quoted.group("name").strip(), quoted.group("quote").strip()
            events.append(KommentarEvent(rede_id, "zuruf", party, name, True, quote, segment))
            continue
        events.append(KommentarEvent(rede_id, "other", "", "", False, "", segment))
    return events


def _kind_events(segment: str, rede_id: str) -> list[KommentarEvent]:
    attribution, _, quote = segment.partition(":")
    quote = quote.strip()
    events = []
    for kind in _segment_kinds(attribution):
        named = list(NAMED_SOURCE_RE.finditer(attribution))
        for source in named:
            party = canonical_parties(source.group("party"))[0]
            events.append(KommentarEvent(rede_id, kind, party, source.group("name").strip(), True, quote, segment))
        rest = NAMED_SOURCE_RE.sub("", attribution)
        # "im ganzen Hause" names no fraktion; like the Bundestag parser, it stays unattributed
        parties = [] if "ganzen Hause" in rest else canonical_parties(rest)
        # quotes are kept only with a named interjector, as in the Bundestag data
        if not parties and not named:
            events.append(KommentarEvent(rede_id, kind, "", "", False, "", segment))
        for party in parties:
            events.append(KommentarEvent(rede_id, kind, party, "", False, "", segment))
    return events


def _speaker_header(lines: list[str], start: int) -> tuple[re.Match[str] | None, int]:
    """Match a speaker header at `start`, which may wrap over up to three lines."""
    if not lines[start][:1].isupper():
        return None, 0
    for span in (1, 2, 3):
        candidate = " ".join(lines[start : start + span])
        if candidate.endswith("):"):
            return SPEAKER_RE.match(candidate), span
        if candidate[-1:] in ":.?!-":  # a sentence (or a broken-off "- -") ends here
            break
    return None, 0


def _reaction_at(lines: list[str], start: int) -> tuple[str, int]:
    """A reaction paragraph starting at `start`: returns (text, lines consumed) or ("", 0)."""
    if not REACTION_START.match(lines[start]):
        return "", 0
    text, end = lines[start], start
    while text.count("(") > text.count(")") and end + 1 < len(lines) and end - start < 8:
        end += 1
        text += " " + lines[end]
    if text.count("(") == text.count(")") and text.endswith(")"):
        return text, end - start + 1
    return "", 0


def parse_protocol(text: str, wahlperiode: int) -> tuple[list[Speech], list[KommentarEvent]]:
    """Speeches and reaction events of one sitting.

    A Rede is one speaker's contribution to the debate: turns of the same
    speaker separated only by the chair (granting a question, reminding of
    time) are merged, matching how the table of contents counts them.
    Reactions printed during chair turns are dropped, as in the Bundestag data.
    """
    sitting = SITTING_RE.search(text)
    if sitting is None:
        raise ValueError("no sitting number and date found")
    sitzung = int(sitting.group(1))
    date = f"{int(sitting.group(2)):02d}.{int(sitting.group(3)):02d}.{sitting.group(4)}"

    lines = []
    for line in text.replace("\f", "\n").splitlines():
        inline = INLINE_REACTION.match(line.strip())
        lines.extend([inline.group("text"), inline.group("reaction")] if inline else [line.strip()])
    lines = [line for line in lines if line]
    begin = next((i for i, line in enumerate(lines) if BEGIN_RE.match(line)), None)
    if begin is None:
        raise ValueError("no 'Beginn:' line found")

    speeches: list[Speech] = []
    events: list[KommentarEvent] = []
    current: Speech | None = None  # the speech text and reactions currently belong to
    previous: Speech | None = None  # last speech, to merge turns interrupted only by the chair
    i = begin + 1
    while i < len(lines):
        line = lines[i]
        if line.startswith("Schluss:"):
            break
        reaction, consumed = _reaction_at(lines, i)
        if consumed:
            if current is not None:
                events.extend(parse_reaction(reaction, current.rede_id))
            i += consumed
            continue
        if CHAIR_RE.match(line):
            current = None
            i += 1
            continue
        header, consumed = _speaker_header(lines, i)
        if header:
            role = header.group("role")
            is_party = re.fullmatch(PARTY_NAMES, role) is not None
            is_rapporteur = RAPPORTEUR_ROLE.match(role) is not None
            if is_party or is_rapporteur or GOVERNMENT_ROLE.search(role):
                name = header.group("name").strip()
                party = canonical_parties(role)[0] if is_party else "" if is_rapporteur else role
                if previous is not None and previous.speaker == name and previous.party == party:
                    current = previous
                else:
                    current = Speech(
                        rede_id=f"st-{wahlperiode}-{sitzung:03d}-{len(speeches) + 1:03d}",
                        sitzung=sitzung,
                        wahlperiode=wahlperiode,
                        date=date,
                        top="",
                        speaker_id=name,
                        speaker=name,
                        party=party,
                        is_government=not is_party and not is_rapporteur,
                        words=0,
                    )
                    speeches.append(current)
                previous = current
                i += consumed
                continue
        if current is not None:
            current.words += len(line.split())
        i += 1
    return speeches, events


def reconcile_names(speeches: list[Speech], events: list[KommentarEvent]) -> None:
    """Fix names across a Wahlperiode, in place.

    pdftotext drops the hyphen of a double name broken at a line end
    ("Hietel-Heuer" → "HietelHeuer"); the hyphenated spelling seen elsewhere
    wins. Rapporteurs speak without a fraktion; it comes from their other
    speeches or attributed interjections.
    """
    names = {s.speaker for s in speeches} | {e.person for e in events if e.person}
    hyphenated = {name.replace("-", ""): name for name in names if "-" in name}

    def fix(name: str) -> str:
        return hyphenated.get(name, name) if name and "-" not in name else name

    for speech in speeches:
        speech.speaker = speech.speaker_id = fix(speech.speaker)
    for event in events:
        event.person = fix(event.person)

    fraktionen = {canonical for _, canonical in PARTY_PATTERNS}
    party_by_name = {e.person: e.party for e in events if e.person and e.party in fraktionen}
    party_by_name |= {s.speaker: s.party for s in speeches if s.party in fraktionen}
    for speech in speeches:
        if not speech.party:
            speech.party = party_by_name.get(speech.speaker, "")


def load_term(data_dir: Path, wahlperiode: int) -> tuple[list[Speech], list[KommentarEvent]]:
    """Parse every downloaded protocol of one Wahlperiode.

    A sitting whose layout the parser does not recognize is skipped with a
    warning, so one odd PDF cannot block the whole site update.
    """
    speeches: list[Speech] = []
    events: list[KommentarEvent] = []
    for path in sorted((data_dir / f"wp{wahlperiode}").glob("*.txt")):
        try:
            s, e = parse_protocol(path.read_text(encoding="utf-8"), wahlperiode)
        except ValueError as err:
            print(f"warning: skipping Sachsen-Anhalt wp{wahlperiode}/{path.name}: {err}", file=sys.stderr)
            continue
        speeches.extend(s)
        events.extend(e)
    reconcile_names(speeches, events)
    return speeches, events
