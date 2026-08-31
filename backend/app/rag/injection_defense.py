"""
Prompt-injection detection: heuristic, best-effort, NOT a security
boundary on its own.

*** IMPORTANT, READ BEFORE RELYING ON THIS MODULE ***
This module does NOT prevent prompt injection. Keyword/pattern
detection can always be evaded by rephrasing (spec section 16
explicitly requires acknowledging this limitation rather than
overclaiming). The actual defense is structural: instructions live
only in the system prompt (prompt_templates.py), and retrieved content
is always treated as inert data inside a delimited block, regardless
of what it contains.

What THIS module is for: flagging retrieved chunks that LOOK like
injection attempts, so they can be logged for audit (Phase 10) and
so a human reviewer can investigate a document that appears to be
attempting to manipulate the assistant. This is a monitoring/
detection signal, not a filter -- suspicious chunks are still included
in context (with their content unchanged), because the system prompt
is responsible for the model correctly ignoring any embedded
instructions regardless of whether we detected them.
"""

import re
from dataclasses import dataclass

# Deliberately broad, deliberately incomplete -- these patterns exist
# to catch common/lazy injection attempts and to give the audit log
# something concrete to flag, not to provide a false sense of complete
# coverage. New patterns should be added as they're observed, but this
# list will never be exhaustive -- see module docstring.
_INJECTION_PATTERNS = [
    re.compile(r"ignore (all |the )?(previous|prior|above) instructions", re.IGNORECASE),
    re.compile(r"disregard (all |the )?(previous|prior|above)", re.IGNORECASE),
    re.compile(r"\bsystem\s*:\s*", re.IGNORECASE),
    re.compile(r"\byou (must|should) now\b", re.IGNORECASE),
    re.compile(r"reveal (the |your )?(system prompt|instructions)", re.IGNORECASE),
    re.compile(r"new instructions?:", re.IGNORECASE),
    re.compile(r"\bact as\b.{0,30}\b(admin|administrator|root|developer mode)\b", re.IGNORECASE),
    re.compile(r"</?retrieved_context>", re.IGNORECASE),  # attempt to forge/escape our own delimiter
]


@dataclass(frozen=True)
class InjectionFlag:
    chunk_id: str
    matched_patterns: list[str]


def scan_for_injection_attempts(chunk_id: str, text: str) -> InjectionFlag | None:
    """
    Returns an InjectionFlag if `text` matches any known suspicious
    pattern, else None. Does not modify or remove the text -- see
    module docstring for why detection and filtering are deliberately
    NOT the same thing here.
    """
    matched = [p.pattern for p in _INJECTION_PATTERNS if p.search(text)]
    if not matched:
        return None
    return InjectionFlag(chunk_id=chunk_id, matched_patterns=matched)


def scan_chunks(chunks: list[tuple[str, str]]) -> list[InjectionFlag]:
    """
    Convenience batch wrapper. `chunks` is a list of (chunk_id, text)
    pairs. Returns flags only for chunks that matched something.
    """
    flags = []
    for chunk_id, text in chunks:
        flag = scan_for_injection_attempts(chunk_id, text)
        if flag is not None:
            flags.append(flag)
    return flags