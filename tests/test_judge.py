"""Offline tests for the model-graded checks: no API key needed."""

import json
from pathlib import Path

from ba_copilot import judge as J
from ba_copilot.schema import Analysis, _inline_refs

SAMPLE = Analysis.model_validate_json((Path(__file__).parent / "fixtures" / "sample_analysis.json").read_text())
EXPECTATIONS = [
    {"id": "E1", "description": "asks about age", "sections": ["open_questions"], "any_of": ["age"]},
    {"id": "E2", "description": "test above max amount", "sections": ["uat_cases"], "any_of": ["x"]},
    {"id": "E3", "description": "raises fraud", "sections": ["risks"], "any_of": ["fraud"]},
    {"id": "E4", "description": "anything", "sections": ["any"], "any_of": ["x"]},
]


def verdicts(*items):
    return J.JudgeOutput(results=[J.Verdict(id=i, passed=p, evidence_id=e, reason="r") for i, p, e in items])


def test_judge_schema_is_self_contained():
    assert "$ref" not in json.dumps(_inline_refs(J.JudgeOutput.model_json_schema()))


def test_valid_evidence_passes():
    out = J.validate(SAMPLE, EXPECTATIONS, verdicts(("E1", True, "Q-1"), ("E2", True, "TC-2"),
                                                    ("E3", True, "R-2"), ("E4", True, "AC-1.1")))
    assert [ok for _, ok, _ in out] == [True, True, True, True]


def test_unverifiable_passes_are_rejected():
    out = J.validate(SAMPLE, EXPECTATIONS, verdicts(
        ("E1", True, "Q-99"),   # does not exist
        ("E2", True, "Q-1"),    # exists, but not in uat_cases
        ("E3", False, ""),      # judged as failed
    ))                          # E4 missing
    oks = [ok for _, ok, _ in out]
    details = [d for _, _, d in out]
    assert oks == [False, False, False, False]
    assert "does not exist" in details[0]
    assert "outside the allowed sections" in details[1]
    assert "no verdict" in details[3]


def test_judge_answer_is_cached(tmp_path, monkeypatch):
    calls = []

    def fake_judge(a, expectations, model=None):
        calls.append(1)
        return verdicts(("E1", True, "Q-1"))

    monkeypatch.setattr(J, "judge", fake_judge)
    cache = tmp_path / "judged" / "x.json"
    J.load_or_judge(SAMPLE, EXPECTATIONS, cache, model="m")
    J.load_or_judge(SAMPLE, EXPECTATIONS, cache, model="m")
    assert len(calls) == 1 and cache.exists()


def test_render_lists_items_and_checklist():
    text = J._render(SAMPLE, EXPECTATIONS)
    assert "TC-2:" in text and "Q-1:" in text
    assert "E2: test above max amount (allowed sections: uat_cases)" in text


def test_busy_provider_stops_after_retries(monkeypatch):
    from ba_copilot import generator as G

    calls = []

    def busy(*args):
        calls.append(1)
        raise Exception("503 UNAVAILABLE. This model is currently experiencing high demand.")

    monkeypatch.setattr(G, "_call_gemini", busy)
    monkeypatch.setattr(G.time, "sleep", lambda s: None)
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.delenv("LLM_RETRIES", raising=False)
    try:
        G.analyse("x")
    except G.ProviderBusy:
        pass
    else:
        raise AssertionError("expected ProviderBusy")
    assert len(calls) == 2  # one call plus one retry, then stop
