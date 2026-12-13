"""SEC filing section parser — HTML → canonical Item sections.

Quarterly filings scope each Item to Part I or Part II.

Thin scope (spot-check, log failures, do NOT chase accuracy): normalize the
filing HTML to plain text, locate the body's ``Item N.`` headers, and slice the
text into non-overlapping sections between consecutive headers. The parser uses
item order to find a 10-K's body and tries linked contents when that order is
ambiguous.

``char_start`` / ``char_end`` index into the FILING's normalized text (matching
the ``sections`` table spans, CONTRACT §3), and ``text`` is exactly that slice.
NB: Track B's ``Chunk`` offsets are *section*-relative (CONTRACT §2) — a different
origin the chunker rebases to when it splits a section; these are not the same.
"""

from __future__ import annotations

import re
import warnings
from collections import Counter
from dataclasses import dataclass

import structlog
from bs4 import BeautifulSoup, XMLParsedAsHTMLWarning
from bs4.element import NavigableString, Tag

_log = structlog.get_logger(__name__)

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
# Reserve line-start matching for structural headings. Inline HTML can introduce
# indentation or split the item number, delimiter and title across text lines.
_ITEM_DELIMITER = r"[.:\-–—]"
_ITEM_HEADER = re.compile(
    r"(?m)^[ \t]*[Ii][Tt][Ee][Mm]\s+("
    + "|".join(_ITEM_TOKENS)
    + rf")\s*{_ITEM_DELIMITER}\s+([A-Z][^\n]*)"
)
_REPORT_REFERENCE = re.compile(r"\s+of this (?:annual |quarterly )?report\b", re.I)
_DETACHED_PERIOD = re.compile(r"\s+\.[ \t]*(?=\n|$)")


def _item_headers(
    text: str, start: int = 0, end: int | None = None
) -> list[re.Match[str]]:
    stop = len(text) if end is None else end
    return [
        match
        for match in _ITEM_HEADER.finditer(text, start, stop)
        if not _REPORT_REFERENCE.match(text, match.end(), stop)
        # An inline reference can print “Item 1A: Risk Factors” followed by a
        # period in the next HTML node. Annual body headings in this layout
        # use a period after the item number.
        and not (
            text[match.end(1) : match.start(2)].strip() == ":"
            and _DETACHED_PERIOD.match(text, match.end(), stop)
        )
    ]


@dataclass(frozen=True, slots=True)
class ParsedSection:
    """One canonical Item section (CONTRACT_DAY1.md §3 ``sections`` shape)."""

    section_key: str
    title: str
    char_start: int
    char_end: int
    text: str


def _filing_soup(html: str) -> BeautifulSoup:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(html, "lxml")
    for hidden in soup.find_all("ix:hidden"):
        hidden.decompose()
    return soup


def _normalized_text(soup: BeautifulSoup) -> str:
    text = re.sub(r"[ \t ]+", " ", soup.get_text("\n"))
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def normalize_filing_html(html: str) -> str:
    """Extract visible text with stable offsets shared by both parse strategies."""
    return _normalized_text(_filing_soup(html))


_TOC_ITEM = re.compile(r"^Item\s*([0-9]+[A-Z]?)\s*[.:–—-]", re.I)
_ANCHOR_MARKER = re.compile(r"\ue000[0-9]+\ue001\n")


def _linked_body_starts(soup: BeautifulSoup, text: str) -> list[tuple[int, str]]:
    """Recover an ordered annual item run from a complete linked contents table."""
    if "\ue000" in text:
        return []
    for table in soup.find_all("table"):
        targets: dict[str, Tag] = {}
        for row in table.find_all("tr"):
            if row.find_parent("table") is not table:
                continue
            caption = row.get_text(" ", strip=True)
            match = _TOC_ITEM.match(caption)
            if match is None or "[reserved]" in caption.casefold():
                continue
            token = match[1].upper()
            if token not in _ORDINAL:
                continue
            for link in row.find_all("a", href=re.compile(r"^#[^#]+$")):
                href = link.get("href")
                if isinstance(href, str):
                    target = soup.find(id=href[1:]) or soup.find(
                        None, attrs={"name": href[1:]}
                    )
                    if target is not None:
                        targets.setdefault(token, target)
                        break
        keys = list(targets)
        if (
            len(keys) < 3
            or keys[0] != "1"
            or keys != sorted(keys, key=_ORDINAL.__getitem__)
        ):
            continue
        markers = [NavigableString(f"\ue000{i}\ue001") for i in range(len(keys) + 1)]
        table.insert_after(markers[0])
        for node, marker in zip(targets.values(), markers[1:], strict=True):
            node.insert_before(marker)
        marked = _normalized_text(soup)
        for marker in markers:
            marker.extract()
        matches = list(_ANCHOR_MARKER.finditer(marked))
        if [m[0].strip() for m in matches] != markers or _ANCHOR_MARKER.sub(
            "", marked
        ) != text:
            continue
        removed = len(matches[0][0])
        result: list[tuple[int, str]] = []
        for token, marker_match in zip(keys, matches[1:], strict=True):
            offset = marker_match.start() - removed
            removed += len(marker_match[0])
            headers = _item_headers(text, offset, min(len(text), offset + 240))
            if not headers or headers[0][1].upper() != token:
                break
            result.append((headers[0].start(), token))
        if len(result) == len(keys):
            body_tokens = {m[1].upper() for m in _item_headers(text, result[0][0])}
            if body_tokens <= targets.keys():
                return result
    return []


# Inline tags can split a word across normalized lines (e.g. FINANCI / AL).
# A page's running "PART I / Item 1" label has no dotted item heading.
_QUARTER_CAPTIONS = "|".join(
    r"\s*".join(caption) for caption in ("financialinformation", "otherinformation")
)
_QUARTER_PART = re.compile(
    rf"(?im)^[ \t]*part[ \t]+(ii|i)\b[\s.\-–—:]*"
    rf"(?:{_QUARTER_CAPTIONS})?(?=[\s:\u200b]*item\s+\d+[a-z]?\s*{_ITEM_DELIMITER})"
)


def _quarter_sections(text: str) -> list[ParsedSection]:
    # The contents table precedes the body. Only accept a complete final pair.
    parts = list(_QUARTER_PART.finditer(text))
    if [m[1].lower() for m in parts[-2:]] != ["i", "ii"]:
        raise ValueError("expected a 10-Q body with Part I and Part II")
    first, second = parts[-2:]
    sections: list[ParsedSection] = []
    for part, end in ((first, second.start()), (second, len(text))):
        numeral = part[1].lower()
        items = _item_headers(text, part.end(), end)
        tokens = [
            "4"
            if numeral == "i"
            and m[1] == "9A"
            and m[2].casefold().strip() == "controls and procedures"
            else m[1].upper()
            for m in items
        ]
        allowed = (
            ["1", "2", "3", "4"]
            if numeral == "i"
            else ["1", "1A", "2", "3", "4", "5", "6"]
        )
        if not tokens or tokens != [t for t in allowed if t in tokens]:
            raise ValueError(f"ambiguous item order in 10-Q Part {numeral}: {tokens}")
        if numeral == "i" and tokens[0] != "1":
            raise ValueError("missing 10-Q financial statements Item 1")
        for i, item in enumerate(items):
            start = item.start()
            stop = items[i + 1].start() if i + 1 < len(items) else end
            body = text[start:stop]
            sections.append(
                ParsedSection(
                    f"part_{numeral}_item_{tokens[i].lower()}",
                    " ".join(body[:120].split()),
                    start,
                    stop,
                    body,
                )
            )
    return sections


def parse_sections(html: str, *, form_type: str = "10-K") -> list[ParsedSection]:
    """Extract canonical sections with offsets into the normalized filing text."""
    soup = _filing_soup(html)
    text = _normalized_text(soup)
    if form_type == "10-Q":
        return _quarter_sections(text)
    if form_type != "10-K":
        raise ValueError(f"Unsupported filing form: {form_type}")
    try:
        return _annual_sections(text)
    except ValueError:
        linked_starts = _linked_body_starts(soup, text)
        if not linked_starts:
            raise
        return _annual_sections(text, linked_starts)


def _annual_sections(
    text: str, starts: list[tuple[int, str]] | None = None
) -> list[ParsedSection]:
    # Only a header that STARTS its line is a real section boundary. The same
    # "Item 1A." string mid-sentence (a cross-reference) or in a running page
    # header also matches _ITEM_HEADER but is not a section start; this one signal
    # separates the ~22 true headers from the false matches that otherwise spawn
    # duplicate, non-monotonic section_keys (NVDA's 10-K had 50 matches, 22 real).
    if starts is None:
        matches = [(m.start(), m.group(1).upper()) for m in _item_headers(text)]
        starts = _body_item_starts(matches)
    if not starts:
        raise ValueError("no Item sections found in filing HTML — parser failed")

    # Collapse any duplicate key inside the body run to its LAST occurrence, so a
    # header reprinted before the section proper (a "Risk Factors Summary"
    # restating "Item 1A." ahead of the real block) resolves to the real body and
    # the preamble is absorbed by the previous section. The TOC skip already
    # removes the TOC copies, so on the pinned universe this never fires — it is
    # logged when it does. Result: one span per section_key, which is what
    # persistence's (filing_id, section_key) uniqueness expects.
    last_start_by_key = {key: start for start, key in starts}
    if len(last_start_by_key) != len(starts):
        counts = Counter(key for _, key in starts)
        _log.info(
            "duplicate_item_headers_collapsed",
            keys=sorted(k for k, n in counts.items() if n > 1),
        )
    ordered = sorted((start, key) for key, start in last_start_by_key.items())

    sections: list[ParsedSection] = []
    for i, (start, item) in enumerate(ordered):
        end = ordered[i + 1][0] if i + 1 < len(ordered) else len(text)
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
    _validate_sections(sections)
    return sections


def _validate_sections(sections: list[ParsedSection]) -> None:
    """Fail closed unless the sections are a clean cover: starts at Item 1, one
    span per key, strictly increasing item ordinals, contiguous and
    non-overlapping. A violation means header detection was fooled; aborting the
    ingest is safer than persisting a mangled or lossy sectioning (the failure
    mode this parser fixes, where ON CONFLICT DO NOTHING silently dropped the
    large real blocks).
    """
    keys = [s.section_key for s in sections]
    if len(keys) != len(set(keys)):
        raise ValueError(f"duplicate section keys after parse: {keys}")
    # Every 10-K body opens with Item 1 (it is the form). Anything else means the
    # TOC/body boundary was misidentified — e.g. a filing with no TOC where a
    # late line-start cross-reference's ordinal drop was taken for the TOC→body
    # reset, silently discarding every item before it.
    if sections and sections[0].section_key != "item_1":
        raise ValueError(
            f"body does not start at Item 1: {sections[0].section_key} — "
            "the TOC/body boundary was likely misidentified"
        )
    for earlier, later in zip(sections, sections[1:], strict=False):
        # Contiguity holds by construction for parse_sections' own output (spans
        # are sliced between consecutive starts); the check guards other callers
        # and any future reordering of the dedup step.
        if earlier.char_end != later.char_start:
            raise ValueError("parsed sections are not contiguous / non-overlapping")
        earlier_ord = _ORDINAL[earlier.section_key.removeprefix("item_").upper()]
        later_ord = _ORDINAL[later.section_key.removeprefix("item_").upper()]
        if later_ord <= earlier_ord:
            raise ValueError(
                f"non-monotonic section order: {earlier.section_key} → "
                f"{later.section_key}"
            )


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
