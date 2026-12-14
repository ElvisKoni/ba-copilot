"""Model-graded content checks.

Keyword checks miss the same idea written in other words ("exceeding the full payoff"
instead of "exceeds the outstanding balance"). Here a model reads the analysis and
decides each expectation. It must name the ID of the item that satisfies it, and the
code accepts a pass only if that ID exists in one of the sections the expectation
allows, so the judge cannot pass something it did not point to.
"""

import json
import os

from pydantic import BaseModel, Field

from .schema import Analysis, _inline_refs

JUDGE_PROMPT = """You grade the output of a business analysis tool against a checklist written by an experienced banking Business Analyst.

For each expectation, decide whether at least one item in the allowed sections clearly satisfies it.
- Different wording counts when the meaning is the same.
- A vague or passing mention does not count. The item must actually do what the expectation describes: ask that question, state that risk, or test that scenario.
- Only items in the expectation's allowed sections count.
- If it passes, give the ID of the single best item as evidence_id. If it fails, leave evidence_id empty.
- Keep each reason to one short sentence.

Return one result for every expectation, using its ID."""


class Verdict(BaseModel):
    id: str = Field(description="The expectation ID, e.g. E3")
    passed: bool
    evidence_id: str = Field(description="ID of the item that satisfies it, or empty if not passed")
    reason: str


class JudgeOutput(BaseModel):
    results: list[Verdict]


def judge_model() -> str:
    from .generator import current_model

    return os.getenv("JUDGE_MODEL", current_model())


def item_sections(a: Analysis) -> dict[str, tuple[str, str]]:
    """Map every item ID to (section, readable text)."""
    items: dict[str, tuple[str, str]] = {}
    for r in a.business_rules:
        items[r.id] = ("business_rules", r.rule)
    for q in a.open_questions:
        items[q.id] = ("open_questions", f"{q.question} (Why: {q.why_it_matters})")
    for r in a.risks:
        items[r.id] = ("risks", f"[{r.type}] {r.description}")
    for s in a.stories:
        items[s.id] = ("stories", f"As a {s.as_a}, I want {s.i_want}, so that {s.so_that}")
        for ac in s.acceptance_criteria:
            items[ac.id] = ("acceptance_criteria", f"Given {ac.given}, when {ac.when}, then {ac.then}")
    for t in a.uat_cases:
        items[t.id] = ("uat_cases", f"[{t.type}] {t.title}. Preconditions: {t.preconditions}. "
                                    f"Steps: {' / '.join(t.steps)}. Expected: {t.expected_result}")
    return items


def _render(a: Analysis, expectations: list[dict]) -> str:
    items = item_sections(a)
    by_section: dict[str, list[str]] = {}
    for item_id, (section, text) in items.items():
        by_section.setdefault(section, []).append(f"{item_id}: {text}")
    analysis_text = "\n\n".join(f"## {sec}\n" + "\n".join(lines) for sec, lines in by_section.items())
    checklist = "\n".join(
        f"{e['id']}: {e['description']} (allowed sections: {', '.join(e['sections'])})" for e in expectations
    )
    return f"<analysis>\n{analysis_text}\n</analysis>\n\n<checklist>\n{checklist}\n</checklist>"


def _expand_sections(sections: list[str]) -> set[str]:
    all_sections = {"business_rules", "open_questions", "risks", "stories", "acceptance_criteria", "uat_cases"}
    return all_sections if "any" in sections else set(sections)


def validate(a: Analysis, expectations: list[dict], raw: JudgeOutput) -> list[tuple[str, bool, str]]:
    """Turn the judge's answer into (name, passed, detail), accepting only verifiable passes."""
    items = item_sections(a)
    verdicts = {v.id: v for v in raw.results}
    results = []
    for e in expectations:
        name = f'{e["id"]}: {e["description"]}'
        v = verdicts.get(e["id"])
        if v is None:
            results.append((name, False, "judge gave no verdict"))
        elif not v.passed:
            results.append((name, False, v.reason))
        elif v.evidence_id not in items:
            results.append((name, False, f"judge cited {v.evidence_id or 'nothing'}, which does not exist"))
        elif items[v.evidence_id][0] not in _expand_sections(e["sections"]):
            results.append((name, False, f"judge cited {v.evidence_id}, outside the allowed sections"))
        else:
            results.append((name, True, f"{v.evidence_id}: {v.reason}"))
    return results


def judge(a: Analysis, expectations: list[dict], *, model: str | None = None) -> JudgeOutput:
    from .generator import complete_json

    return complete_json(
        JUDGE_PROMPT, _render(a, expectations), JudgeOutput, _inline_refs(JudgeOutput.model_json_schema()),
        tool_name="submit_verdicts", model=model or judge_model(),
    )


def load_or_judge(a: Analysis, expectations: list[dict], cache_file, *, model: str | None = None) -> JudgeOutput:
    """Judge once and keep the answer, so re-scoring never calls the API again."""
    if cache_file.exists():
        return JudgeOutput.model_validate_json(cache_file.read_text(encoding="utf-8"))
    raw = judge(a, expectations, model=model)
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(raw.model_dump(), indent=2), encoding="utf-8")
    return raw
