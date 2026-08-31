"""
SHA-256 hashing utilities for provenance.

IMPORTANT (spec section 18): a hash here proves the recorded evidence
has not been silently altered since it was captured. It does NOT prove
the source document is factually accurate, that the chunk's content is
"true," or that the LLM's answer correctly represents the source. It
is tamper-evidence, not truth-verification -- don't let any caller of
this module (or any future frontend text) imply otherwise.
"""

import hashlib


def sha256_hex(text: str) -> str:
    """Returns the hex-encoded SHA-256 digest of `text` (UTF-8 encoded)."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compute_record_hash(
    request_id: str,
    query_hash: str,
    answer_hash: str,
    source_evidence_json: str,
    previous_record_hash: str | None,
) -> str:
    """
    Computes this record's position in the hash chain: a hash over
    this record's own content PLUS the previous record's hash. This is
    what makes the chain tamper-evident -- changing any earlier
    record's content changes that record's hash, which changes every
    subsequent record's hash, all the way to the most recent one.

    previous_record_hash of None (the very first record ever) is
    represented as the literal string "GENESIS" in the hashed input,
    so genesis records are still deterministically hashable and
    distinguishable from a chain that was tampered with to remove its
    first record.
    """
    chain_input = "|".join([
        request_id,
        query_hash,
        answer_hash,
        source_evidence_json,
        previous_record_hash or "GENESIS",
    ])
    return sha256_hex(chain_input)