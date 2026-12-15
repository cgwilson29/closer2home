"""Keep-gated Q&A about the kept trial only (Phase 4).

Hard rules from ARCHITECTURE.md section 4:
  - refuse before a keep: questions are answered only after exactly one trial is kept
  - citations required: every answer must cite its sources ([trial] or [profile:<field>])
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
    """A question arrived before exactly one trial was kept."""


class QaGuardError(RuntimeError):
    """An answer violated the citation/eligibility guards after one correction attempt."""


@dataclass(frozen=True)
class KeptTrial:
    nct_id: str
    title: str
    eligibility_text: str


# Phrases that assert eligibility - blocked deterministically in answer text.
_ELIGIBILITY_CLAIM_PATTERNS = (
    r"\byou qualify\b",
    r"\byou are eligible\b",
    r"\byou're eligible\b",
    r"\byou will be accepted\b",
    r"\bguaranteed (access|enrollment)\b",
    r"\byou meet (all )?(the )?criteria\b",
)

_CITATION_RE = re.compile(r"\[trial\]|\[profile:[a-z_]+\]")


def require_single_keep(kept_nct_ids: list[str]) -> str:
    """The keep gate: exactly one kept trial unlocks Q&A. Zero or many -> refuse."""
    unique = sorted(set(kept_nct_ids))
    if not unique:
        raise KeepGateError(
            "no trial has been kept yet - Q&A is closed until a clinician keeps exactly one trial"
        )
    if len(unique) > 1:
        raise KeepGateError(
            f"{len(unique)} trials are kept - Q&A requires exactly one; resolve the selection first"
        )
    return unique[0]


def contains_eligibility_claim(text: str) -> list[str]:
    """Deterministic scan for eligibility-assertion phrases (case-insensitive)."""
    low = text.lower()
    return [p for p in _ELIGIBILITY_CLAIM_PATTERNS if re.search(p, low)]


def build_qa_prompt(kept: KeptTrial, question: str, profile_text: str) -> str:
    """The Q&A contract: answer only from the kept trial's text and the patient profile;
    cite sources inline; never assert eligibility."""
    return (
        "You are a patient information assistant for ONE clinical trial that a clinician has\n"
        "kept for this patient. Answer the question using ONLY the sources below.\n\n"
        "Rules:\n"
        "- Cite your sources inline: [trial] for anything from the trial text, "
        "[profile:<field>] for anything from the patient profile (e.g., [profile:age]).\n"
        '- Never say or imply the patient qualifies, is eligible, or will be accepted.\n'
        "- If the sources do not answer the question, say so plainly and note that the "
        "trial site and doctor decide.\n"
        "- Keep it short and plain; no medical jargon without a brief definition.\n\n"
        f"Kept trial: {kept.nct_id} - {kept.title}\n"
        '"""\n' + (kept.eligibility_text or "").strip() + '\n"""\n\n'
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
        return "no citations ([trial] or [profile:<field>])"
    return None


def answer_question(
    kept_nct_ids: list[str],
    question: str,
    kept_trial: KeptTrial,
    profile_text: str,
    client: QaClient,
) -> str:
    """Gate first (deterministic refusal), then answer via the client, then guard.

    A violating answer gets exactly one correction attempt; a second violation raises
    QaGuardError - violations are never shipped.
    """
    nct = require_single_keep(kept_nct_ids)          # the gate fires before any network
    if kept_trial.nct_id != nct:
        raise ValueError(
            f"question targets {kept_trial.nct_id} but the kept trial is {nct}"
        )
    prompt = build_qa_prompt(kept_trial, question, profile_text)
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
