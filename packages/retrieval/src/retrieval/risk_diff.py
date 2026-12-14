"""Align normalized Item 1A passages while preserving source offsets."""

from __future__ import annotations

import re
from collections import defaultdict, deque
from dataclasses import dataclass
from math import dist
from typing import Literal

from common.retrieval_types import Embedder

_WORD = re.compile(r"[^\W_]+")
_MIN_OVERLAP = 0.42
_MIN_SIMILARITY = 0.86


@dataclass(frozen=True, slots=True)
class Passage:
    text: str
    start: int
    end: int


@dataclass(frozen=True, slots=True)
class RiskChange:
    kind: Literal["added", "removed", "changed"]
    previous: Passage | None
    current: Passage | None


def _passages(text: str) -> list[Passage]:
    passages = []
    offset = 0
    for line in text.splitlines(keepends=True):
        content = line.strip()
        if content:
            start = offset + len(line) - len(line.lstrip())
            passages.append(Passage(content, start, start + len(content)))
        offset += len(line)
    return passages


def _unmatched(
    previous: list[Passage], current: list[Passage]
) -> tuple[list[Passage], list[Passage]]:
    positions: dict[str, deque[int]] = defaultdict(deque)
    for index, passage in enumerate(previous):
        positions[" ".join(passage.text.split())].append(index)

    matched_previous: set[int] = set()
    added: list[Passage] = []
    for passage in current:
        options = positions.get(" ".join(passage.text.split()))
        if options:
            matched_previous.add(options.popleft())
        else:
            added.append(passage)

    removed = [
        passage
        for index, passage in enumerate(previous)
        if index not in matched_previous
    ]
    return removed, added


def _candidate_pairs(
    removed: list[Passage], added: list[Passage], embedder: Embedder
) -> list[tuple[float, int, int]]:
    if not removed or not added:
        return []
    texts = [entry.text for entry in removed + added]
    terms = [set(_WORD.findall(part.casefold())) for part in texts]
    vectors = embedder.embed_documents(texts)
    edge_scores = []
    for before in range(len(removed)):
        for after in range(len(added)):
            current_index = len(removed) + after
            union = terms[before] | terms[current_index]
            if not union:
                continue
            lexical = len(terms[before] & terms[current_index]) / len(union)
            if lexical < _MIN_OVERLAP:
                continue
            # The embedder supplies unit vectors. Cosine equals 1 - squared distance/2.
            semantic = 1 - dist(vectors[before], vectors[current_index]) ** 2 / 2
            if semantic >= _MIN_SIMILARITY:
                edge_scores.append(((lexical + semantic) / 2, before, after))
    return sorted(edge_scores, key=lambda edge: (-edge[0], edge[1], edge[2]))


def compare_risks(previous: str, current: str, embedder: Embedder) -> list[RiskChange]:
    """Greedily align changes after matching equal passages anywhere in the section."""
    removed, added = _unmatched(_passages(previous), _passages(current))
    matched_before: set[int] = set()
    matched_after: dict[int, int] = {}
    for _, before, after in _candidate_pairs(removed, added, embedder):
        if before not in matched_before and after not in matched_after:
            matched_before.add(before)
            matched_after[after] = before

    changes = [
        RiskChange("changed", removed[matched_after[index]], passage)
        if index in matched_after
        else RiskChange("added", None, passage)
        for index, passage in enumerate(added)
    ]
    changes.extend(
        RiskChange("removed", passage, None)
        for index, passage in enumerate(removed)
        if index not in matched_before
    )
    return changes
