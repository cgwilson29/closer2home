"""Keep-gated Q&A about the clinician-kept trials (Phase 4, owner-reviewed December 15).

Hard rules from ARCHITECTURE.md section 4 as revised by the owner's P4 review:
  - refuse outside one-to-three keeps: questions are answered only after a clinician has
    kept between one and three matching trials (was "exactly one" before the review)
  - citations required: every answer must cite its sources ([trial:<nct_id>], [trial], or
    [profile:<field>])
  - block "you qualify" claims: eligibility determinations are never asserted

The gate and the guards are deterministic pure functions checked around an injectable
chat client, so every rule is testable with fakes and zero network. A violating answer
gets exactly one bounded correction attempt; if it still violates, the call raises -
a violation is never shipped.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol


class QaClient(Protocol):
    """Anything that turns a prompt into a model response string."""

    def __call__(self, prompt: str) -> str: ...


class KeepGateError(RuntimeError):
    """A question arrived outside the one-to-three kept-trial window."""


class QaGuardError(RuntimeError):
    """An answer violated the citation/eligibility guards after one correction attempt."""


@dataclass(frozen=True)
class KeptTrial:
    nct_id: str
    title: str
    eligibility_text: str


MAX_KEPT_TRIALS = 3

# Phrases that assert eligibility - blocked deterministically in answer text.
_ELIGIBILITY_CLAIM_PATTERNS = (
    r"\byou qualify\b",
    r"\byou are eligible\b",
    r"\byou're eligible\b",
    r"\byou will be accepted\b",
    r"\bguaranteed (access|enrollment)\b",
    r"\byou meet (all )?(the )?criteria\b",
)

_CITATION_RE = re.compile(r"\[trial(:[A-Za-z0-9]+)?\]|\[profile:[a-z_]+\]")


def require_kept_selection(kept_nct_ids: list[str]) -> list[str]:
    """The keep gate: one to three kept trials unlock Q&A. Zero or more than three -> refuse."""
    unique = sorted(set(kept_nct_ids))
    if not unique:
        raise KeepGateError(
            "no trial has been kept yet - Q&A is closed until a clinician keeps one to three trials"
        )
    if len(unique) > MAX_KEPT_TRIALS:
        raise KeepGateError(
            f"{len(unique)} trials are kept - Q&A opens for one to {MAX_KEPT_TRIALS}; "
            "resolve the selection first"
        )
    return unique


def contains_eligibility_claim(text: str) -> list[str]:
    """Deterministic scan for eligibility-assertion phrases (case-insensitive)."""
    low = text.lower()
    return [p for p in _ELIGIBILITY_CLAIM_PATTERNS if re.search(p, low)]


def build_qa_prompt(kept_trials: list[KeptTrial], question: str, profile_text: str) -> str:
    """The Q&A contract: answer only from the kept trials' text and the patient profile;
    cite sources inline; never assert eligibility."""
    trials_block = "\n\n".join(
        f"Kept trial {i + 1}: {t.nct_id} - {t.title}\n"
        '"""\n' + (t.eligibility_text or "").strip() + '\n"""'
        for i, t in enumerate(kept_trials)
    )
    return (
        "You are a patient information assistant for the clinical trial(s) a clinician has\n"
        "kept for this patient. Answer the question using ONLY the sources below.\n\n"
        "Rules:\n"
        "- Cite your sources inline: [trial:<nct_id>] for a specific kept trial (or [trial]\n"
        "  when referring to the selection generally), [profile:<field>] for anything from\n"
        "  the patient profile (e.g., [profile:age]).\n"
        '- Never say or imply the patient qualifies, is eligible, or will be accepted.\n'
        "- If the sources do not answer the question, say so plainly and note that the "
        "trial site and doctor decide.\n"
        "- Keep it short and plain; no medical jargon without a brief definition.\n\n"
        f"{trials_block}\n\n"
        "Patient profile (stated facts only):\n"
        f"{profile_text}\n\n"
        f"Question: {question.strip()}\n\n"
        "Answer now, with citations."
    )


def _guard_violation(text: str) -> str | None:
    """Deterministic post-checks; returns the first violation found, else None."""
    if not text.strip():
        return "empty answer"
    claims = contains_eligibility_claim(text)
    if claims:
        return f"eligibility-assertion phrases present ({', '.join(claims)})"
    if not _CITATION_RE.search(text):
        return "no citations ([trial:<nct_id>], [trial], or [profile:<field>])"
    return None


def answer_question(
    kept_trials: list[KeptTrial],
    question: str,
    profile_text: str,
    client: QaClient,
) -> str:
    """Gate first (deterministic refusal), then answer via the client, then guard.

    A violating answer gets exactly one correction attempt; a second violation raises
    QaGuardError - violations are never shipped.
    """
    require_kept_selection([t.nct_id for t in kept_trials])  # gate fires before any network
    prompt = build_qa_prompt(kept_trials, question, profile_text)
    answer = client(prompt).strip()
    violation = _guard_violation(answer)
    if violation:
        stricter = (
            prompt
            + "\n\nCORRECTION REQUIRED: your previous answer violated the rules: "
            + violation
            + ". Answer again following every rule, with citations and no eligibility claims."
        )
        answer = client(stricter).strip()
        still = _guard_violation(answer)
        if still:
            raise QaGuardError(f"answer still violates guards after one correction attempt: {still}")
    return answer
