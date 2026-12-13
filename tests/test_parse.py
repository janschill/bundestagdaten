from pathlib import Path

import pytest

from btd.parse import canonical_party, parse_protocol


@pytest.mark.parametrize(
    ("label", "expected"),
    [
        ("BÜNDNIS 90/DIE GRÜNEN", "Grüne"),
        ("BÜNDNIS 90/DIE\n                    GRÜNEN", "Grüne"),
        ("BÜNDNIS\xa090/DIE GRÜNEN", "Grüne"),
        ("Die Linke", "Linke"),
        ("Bundesminister\n                                    BMG", "Bundesminister BMG"),
        ("Staatsminister  BK", "Staatsminister BK"),
    ],
)
def test_canonical_party_normalizes_whitespace(label: str, expected: str) -> None:
    assert canonical_party(label) == expected


PROTOCOL = """<?xml version="1.0" encoding="UTF-8"?>
<dbtplenarprotokoll wahlperiode="19" sitzung-nr="14" sitzung-datum="21.02.2018">
  <sitzungsverlauf><tagesordnungspunkt top-id="TOP 1">
    <rede id="r1">
      <p klasse="redner"><redner id="1"><name><vorname>Angela</vorname><nachname>Merkel</nachname>
        <rolle><rolle_lang>Bundeskanzlerin</rolle_lang></rolle></name></redner>Angela Merkel:</p>
      <p>Herr Präsident!</p>
    </rede>
    <rede id="r2">
      <p klasse="redner"><redner id="2"><name><vorname>Katrin</vorname><nachname>Göring-Eckardt</nachname>
        <fraktion>BÜNDNIS 90/DIE
                    GRÜNEN</fraktion></name></redner>Katrin Göring-Eckardt:</p>
      <p>Meine Damen und Herren!</p>
    </rede>
  </tagesordnungspunkt></sitzungsverlauf>
</dbtplenarprotokoll>
"""


def test_parse_protocol_labels_long_roles_and_wrapped_fraktionen(tmp_path: Path) -> None:
    path = tmp_path / "19014.xml"
    path.write_text(PROTOCOL, encoding="utf-8")
    speeches, _ = parse_protocol(path)
    assert [(s.speaker, s.party, s.is_government) for s in speeches] == [
        ("Angela Merkel", "Bundeskanzlerin", True),
        ("Katrin Göring-Eckardt", "Grüne", False),
    ]
