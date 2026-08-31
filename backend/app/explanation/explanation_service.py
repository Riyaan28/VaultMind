"""
Explanation service: turns the structured facts already produced by
PolicyEngine (Phase 3), retrieve() (Phase 5), and generate_answer()
(Phase 8) into plain-language explanations of why the system answered
or refused the way it did.

DELIBERATELY NOT an LLM call. See Sub-phase 11.1's RECOMMENDED CHANGE:
an LLM asked to explain a security decision after the fact could
generate a plausible-sounding but INCORRECT explanation that doesn't
match what PolicyEngine actually did. Every sentence this module
produces is templated directly from a real PolicyDecision.reason,
DeniedCandidate.reason, or AnswerStatus -- if you can't point to the
exact structured fact behind a sentence here, don't add that sentence.
"""

from dataclasses import dataclass

from app.rag.generation_service import AnswerStatus
from app.retrieval.retrieval_service import DeniedCandidate
from app.rag.context_builder import SourceRef


@dataclass(frozen=True)
class ExplanationEntry:
    """One human-readable line explaining a single retrieval outcome (one source used, or one source denied)."""
    summary: str
    detail: str


@dataclass(frozen=True)
class Explanation:
    overall_summary: str
    used_sources: list[ExplanationEntry]
    denied_sources: list[ExplanationEntry]


def _explain_used_source(source: SourceRef) -> ExplanationEntry:
    return ExplanationEntry(
        summary=f'Used "{source.document_title}" (relevance score {source.score:.2f})',
        detail=(
            f'This document was retrieved as relevant to your question and you are '
            f'authorized to access it, so it was included in the answer.'
        ),
    )


def _explain_denied_source(denied: DeniedCandidate) -> ExplanationEntry:
    return ExplanationEntry(
        summary=f"A relevant document was found but excluded (not authorized)",
        detail=(
            f"A document matching your query (relevance score {denied.score:.2f}) was "
            f"found but was not included in the answer. Reason: {denied.reason}"
        ),
    )


def explain(
    status: AnswerStatus,
    used_sources: list[SourceRef],
    denied_sources: list[DeniedCandidate],
) -> Explanation:
    """
    Builds a full Explanation from the real outcome of a chat request.
    Every field here is derived directly from data already computed by
    retrieve()/generate_answer() -- nothing here re-evaluates or
    re-derives an authorization decision; it only narrates one that
    already happened.
    """
    used_entries = [_explain_used_source(c) for c in used_sources]
    denied_entries = [_explain_denied_source(d) for d in denied_sources]

    if status == AnswerStatus.ANSWERED:
        overall = (
            f"Answered using {len(used_sources)} authorized document(s)."
            + (f" {len(denied_sources)} additional relevant document(s) were found but excluded because you are not authorized to access them." if denied_sources else "")
        )
    elif status == AnswerStatus.REFUSED_NO_CONTEXT:
        if denied_sources:
            overall = (
                f"Refused: no authorized documents were found. "
                f"{len(denied_sources)} document(s) relevant to your query exist but you are not authorized to access them."
            )
        else:
            overall = "Refused: no documents relevant to your query were found in the system at all."
    elif status == AnswerStatus.REFUSED_BY_MODEL:
        overall = (
            f"The system found {len(used_sources) + len(denied_sources)} candidate document(s), "
            f"but the AI model determined the authorized content did not contain enough "
            f"information to answer confidently, and refused rather than guess."
        )
    elif status == AnswerStatus.LLM_UNAVAILABLE:
        overall = (
            f"{len(used_sources)} authorized document(s) were found and would have been used, "
            f"but the AI model backend was unreachable, so no answer could be generated."
        )
    else:  # pragma: no cover -- exhaustive over AnswerStatus, defensive fallback
        overall = "Outcome could not be explained (unrecognized status)."

    return Explanation(
        overall_summary=overall,
        used_sources=used_entries,
        denied_sources=denied_entries,
    )