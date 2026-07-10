"""The answer_v1 prompt: versioned package data, hashed for traceability."""

from __future__ import annotations

from agents.prompting import load_prompt, prompt_hash


def test_answer_prompt_pins_citation_abstain_and_injection_rules() -> None:
    prompt = load_prompt("answer_v1")

    assert "INSUFFICIENT_EVIDENCE" in prompt
    assert "<context>" in prompt  # untrusted-data framing names the block
    assert "verbatim" in prompt  # numbers copied, never computed


def test_prompt_hash_is_a_stable_short_hex_digest() -> None:
    first = prompt_hash("abc")

    assert first == prompt_hash("abc")
    assert first != prompt_hash("abd")
    assert len(first) == 12
    assert all(c in "0123456789abcdef" for c in first)
