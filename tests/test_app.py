"""Smoke tests for the Streamlit app: no API key needed."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from ba_copilot import generator
from ba_copilot.schema import Analysis

APP = str(Path(__file__).resolve().parent.parent / "app.py")
SAMPLE = Analysis.model_validate_json((Path(__file__).parent / "fixtures" / "sample_analysis.json").read_text())


def test_examples_mode_renders_every_case():
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    requirement = at.sidebar.selectbox[0]
    for case_id in requirement.options:
        requirement.set_value(case_id).run()
        assert not at.exception, case_id


def test_live_mode_with_fake_model(monkeypatch):
    seen = {}

    def fake_analyse(requirement, prompt_version=None, api_key=None, **kw):
        seen["key"] = api_key
        return SAMPLE

    monkeypatch.setattr(generator, "analyse", fake_analyse)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.sidebar.radio[0].set_value("Try your own").run()
    at.text_input[0].set_value("test-key").run()
    at.button[0].click().run()
    assert not at.exception
    assert seen["key"] == "test-key"
    assert any("User stories" in m.value for m in at.markdown)


def test_live_mode_reports_busy_provider(monkeypatch):
    def busy(*a, **kw):
        raise generator.ProviderBusy("busy")

    monkeypatch.setattr(generator, "analyse", busy)
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.sidebar.radio[0].set_value("Try your own").run()
    at.text_input[0].set_value("test-key").run()
    at.button[0].click().run()
    assert any("overloaded" in e.value for e in at.error)
