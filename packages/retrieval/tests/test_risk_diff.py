from collections.abc import Sequence

from retrieval.risk_diff import compare_risks


class SimilarEmbedder:
    """Return equal embeddings to exercise the lexical guard and greedy ties."""

    dimension = 1

    def embed_documents(self, texts: Sequence[str]) -> list[list[float]]:
        return [[1.0] for _ in texts]

    def embed_query(self, text: str) -> list[float]:
        return [1.0]


def test_diff_aligns_changes_and_preserves_unicode_offsets() -> None:
    previous = (
        "Item 1A.\nCore risk remains.\n"
        "📄 Our supply operations depend on providers in Europe.\n"
        "Capital leases continue.\n"
    )
    current = (
        "Item 1A.\n"
        "  📄 Our supply operations depend on providers in Europe and Asia.\n"
        "Core risk remains.\n"
        "Climate insurance is expensive.\n"
    )

    changes = compare_risks(previous, current, SimilarEmbedder())

    assert [change.kind for change in changes] == ["changed", "added", "removed"]
    for change in changes:
        for source, passage in [(previous, change.previous), (current, change.current)]:
            if passage is not None:
                assert source[passage.start : passage.end] == passage.text


def test_diff_pairs_identical_passages_one_to_one() -> None:
    changes = compare_risks(
        "Heading\nDuplicate\nDuplicate", "Duplicate\nHeading", SimilarEmbedder()
    )

    assert len(changes) == 1
    assert changes[0].kind == "removed"
    assert changes[0].previous is not None
    assert changes[0].previous.start == len("Heading\nDuplicate\n")
