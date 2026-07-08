"""Thin 10-K section parser — HTML → canonical Item sections.

Thin scope (spot-check, log failures, do NOT chase accuracy): normalize the
filing HTML to plain text, locate the body's ``Item N.`` headers, and slice the
text into non-overlapping sections between consecutive headers. A 10-K's table of
contents lists every item once before the body repeats them, so the body run is
found where the item ordinal first resets (the TOC's last item → the body's Item
1); a filing with no TOC has no reset and every header is a body header (the
"header-regex fallback").

``char_start`` / ``char_end`` index into the FILING's normalized text (matching
the ``sections`` table spans, CONTRACT §3), and ``text`` is exactly that slice.
NB: Track B's ``Chunk`` offsets are *section*-relative (CONTRACT §2) — a different
origin the chunker rebases to when it splits a section; these are not the same.
"""

from __future__ import annotations

import re
import warnings
from dataclasses import dataclass

from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning

# 10-K item ordinals (letters are sub-items) — used to detect the TOC → body
# reset. Modern filings embed inline XBRL and are XHTML, but the lenient HTML
# parser extracts their text fine.
_ORDINAL = {
    "1": 1.0, "1A": 1.1, "1B": 1.2, "1C": 1.3,
    "2": 2.0, "3": 3.0, "4": 4.0, "5": 5.0, "6": 6.0,
    "7": 7.0, "7A": 7.1, "8": 8.0,
    "9": 9.0, "9A": 9.1, "9B": 9.2, "9C": 9.3,
    "10": 10.0, "11": 11.0, "12": 12.0, "13": 13.0,
    "14": 14.0, "15": 15.0, "16": 16.0,
}  # fmt: skip
# Longer/letter variants first so the alternation prefers "1A" over "1".
_ITEM_TOKENS = sorted(_ORDINAL, key=len, reverse=True)
# "Item 1A. Risk Factors" — case-insensitive "item", a period, then a Title-cased
# heading. The trailing capital filters prose ("see item 1a ...") and reserved
# items ("Item 6. [Reserved]").
_ITEM_HEADER = re.compile(
    r"\b[Ii][Tt][Ee][Mm]\s+(" + "|".join(_ITEM_TOKENS) + r")\.\s+[A-Z]"
)


@dataclass(frozen=True, slots=True)
class ParsedSection:
    """One canonical Item section (CONTRACT_DAY1.md §3 ``sections`` shape)."""

    section_key: str
    title: str
    char_start: int
    char_end: int
    text: str


def normalize_filing_html(html: str) -> str:
    """HTML → normalized plain text: drop inline-XBRL hidden data, collapse space."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(html, "lxml")
    for hidden in soup.find_all("ix:hidden"):
        hidden.decompose()
    text = soup.get_text("\n")
    text = re.sub(r"[ \t ]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def parse_sections(html: str) -> list[ParsedSection]:
    """Parse a 10-K's HTML into non-overlapping canonical Item sections."""
    text = normalize_filing_html(html)
    matches = [(m.start(), m.group(1).upper()) for m in _ITEM_HEADER.finditer(text)]
    starts = _body_item_starts(matches)
    if not starts:
        raise ValueError("no Item sections found in filing HTML — parser failed")

    sections: list[ParsedSection] = []
    for i, (start, item) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else len(text)
        body = text[start:end]
        sections.append(
            ParsedSection(
                section_key=f"item_{item.lower()}",
                title=" ".join(body[:120].split()),
                char_start=start,
                char_end=end,
                text=body,
            )
        )
    return sections


def _body_item_starts(matches: list[tuple[int, str]]) -> list[tuple[int, str]]:
    """Return the body run of item headers, skipping the table of contents.

    The TOC lists items in ascending order, then the body repeats them, so the
    body begins where the ordinal first drops or repeats. With no TOC there is no
    reset and every match is a body header.
    """
    body_start = 0
    for i in range(1, len(matches)):
        if _ORDINAL[matches[i][1]] <= _ORDINAL[matches[i - 1][1]]:
            body_start = i
            break
    return matches[body_start:]
