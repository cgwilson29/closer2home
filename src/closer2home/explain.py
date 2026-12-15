"""Plain-language explanation of match results (Phase 4, owner-reviewed December 15).

Hard rule from ARCHITECTURE.md section 4 as revised by the owner's P4 review: patient-facing
simplification targets the Flesch-Kincaid **grade 6-8 band**. The check is deterministic -
FK grade level computed in pure Python from the text itself.

Rewrite-loop semantics (deliberate design, flagged for owner visibility):
  - correction fires only when the draft measures ABOVE the band; simplification is the
    approved direction
  - a below-band result is reported honestly (`in_band=False`) and never "fixed" by forcing
    complexity upward - that would be gaming the metric, not patient education
  - empty output fails loud (an empty string must not pass as readable)
  - simplification may not remove uncertainty: rewrite prompts explicitly forbid dropping
    caveats to hit the band

The chat client is injectable (the intake/labeling pattern): every rule is testable with
fakes and zero network. Readability uses classic heuristics (vowel-group syllables,
sentence splitting on .!?); they are documented approximations, not linguistics.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from .kernel import Finding

TARGET_GRADE_MIN = 6.0
TARGET_GRADE_MAX = 8.0
MAX_REWRITES = 2
_MAX_FINDING_LINES = 20


class ExplainClient(Protocol):
    """Anything that turns a prompt into a model response string."""

    def __call__(self, prompt: str) -> str: ...


@dataclass(frozen=True)
class Readability:
    grade: float          # Flesch-Kincaid grade level (heuristic)
    words: int
    sentences: int
    syllables: int


def count_syllables(word: str) -> int:
    """Classic vowel-group heuristic with a silent-e adjustment; min 1 per word."""
    w = re.sub(r"[^a-z]", "", word.lower())
    if not w:
        return 0
    if w.endswith("e") and len(w) > 2 and not w.endswith(("le", "ee")):
        w = w[:-1]
    groups = re.findall(r"[aeiouy]+", w)
    return max(len(groups), 1)


def readability(text: str) -> Readability:
    """Flesch-Kincaid grade level of `text`, computed deterministically."""
    words = re.findall(r"[A-Za-z][A-Za-z'-]*", text)
    sentences = [s for s in re.split(r"[.!?]+", text) if s.strip()]
    n_words = len(words)
    if n_words == 0:
        return Readability(grade=0.0, words=0, sentences=0, syllables=0)
    n_sentences = max(len(sentences), 1)
    syllables = sum(count_syllables(w) for w in words)
    grade = 0.39 * (n_words / n_sentences) + 11.8 * (syllables / n_words) - 15.59
    return Readability(grade=round(grade, 2), words=n_words, sentences=len(sentences), syllables=syllables)


@dataclass(frozen=True)
class Explanation:
    text: str
    readability: Readability
    rewrites_used: int
    in_band: bool         # TARGET_GRADE_MIN <= grade <= TARGET_GRADE_MAX


def _render_findings(findings: list[Finding]) -> str:
    lines = []
    for f in findings[:_MAX_FINDING_LINES]:
        lines.append(f"- [{f.status}] {f.criterion_id} - {f.reason}")
    if len(findings) > _MAX_FINDING_LINES:
        lines.append(f"- ...(+{len(findings) - _MAX_FINDING_LINES} more)")
    return "\n".join(lines) or "- (no labeled criteria)"


def build_explanation_prompt(
    trial_title: str,
    findings: list[Finding],
    profile_text: str,
    *,
    target_grade_min: float = TARGET_GRADE_MIN,
    target_grade_max: float = TARGET_GRADE_MAX,
) -> str:
    """The explanation contract. Verdict counts and notable findings are rendered in;
    the model may not add facts that are not listed."""
    from .labeling import summarize_findings  # local import avoids a cycle at module load

    summary = summarize_findings(findings)
    return (
        "You are a patient educator for a clinical trial matching tool. Explain the match\n"
        f"result below in plain language (target reading grade {target_grade_min:g}-{target_grade_max:g}).\n\n"
        "Rules:\n"
        "- Short sentences, common words. Define any medical term you must use, briefly.\n"
        "- Be honest about uncertainty: say what is unknown and why, plainly.\n"
        '- Never claim the patient qualifies or will be accepted.\n'
        '- Do not add facts that are not listed below.\n'
        '- End with exactly this sentence: "The trial site and your doctor make the final decision."\n\n'
        f"Trial: {trial_title}\n"
        f"Match summary: met={summary['met']} not_met={summary['not_met']} "
        f"uncertain={summary['uncertain']} of {summary['total']} labeled criteria\n"
        "Notable findings:\n"
        f"{_render_findings(findings)}\n\n"
        "Patient profile (stated facts only):\n"
        f"{profile_text}\n\n"
        "Write the explanation now."
    )


def explain_match(
    trial_title: str,
    findings: list[Finding],
    profile_text: str,
    client: ExplainClient,
    *,
    target_grade_min: float = TARGET_GRADE_MIN,
    target_grade_max: float = TARGET_GRADE_MAX,
    max_rewrites: int = MAX_REWRITES,
) -> Explanation:
    """Generate, measure, and (bounded) rewrite while the draft measures ABOVE the band.

    Below-band outcomes are returned honestly flagged; complexity is never forced upward.
    The outcome always carries its measured readability.
    """
    prompt = build_explanation_prompt(
        trial_title, findings, profile_text,
        target_grade_min=target_grade_min, target_grade_max=target_grade_max,
    )
    text = client(prompt).strip()
    if not text:
        raise ValueError("explanation model returned empty text")
    measure = readability(text)
    used = 0
    while measure.grade > target_grade_max and used < max_rewrites:
        prompt += (
            f"\n\nCORRECTION REQUIRED: your draft measured grade {measure.grade} "
            f"(target band {target_grade_min:g}-{target_grade_max:g}). Rewrite in simpler words - "
            "shorter sentences, common words. Simplification must NOT remove uncertainty or caveats."
        )
        text = client(prompt).strip()
        if not text:
            raise ValueError("explanation model returned empty text on rewrite")
        measure = readability(text)
        used += 1
    return Explanation(
        text=text,
        readability=measure,
        rewrites_used=used,
        in_band=target_grade_min <= measure.grade <= target_grade_max,
    )
