"""Web interface for the Lending BA Assistant.

    streamlit run app.py

"Examples" shows saved outputs and their scores, so it needs no API key.
"Try your own" calls Gemini with a key the visitor pastes; the key is used for that
request only and is never stored.
"""

import json
import re
import tempfile
from html import escape
from pathlib import Path

import streamlit as st

from ba_copilot.checks import content_checks, structural_checks
from ba_copilot.export import to_jira_csv
from ba_copilot.schema import Analysis

ROOT = Path(__file__).resolve().parent
EVALS = ROOT / "evals"
REPO_URL = "https://github.com/ElvisKoni/lending-ba-assistant"

st.set_page_config(page_title="Lending BA Assistant", page_icon="🏦", layout="wide")

# Ledger green for structure, amber for anything that still needs an answer,
# green and red only for pass and miss.
CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Sans:wght@400;500;600;700&family=Source+Serif+4:opsz,wght@8..60,400;8..60,600&display=swap');
:root {
  --ledger: #0E4A43; --ledger-soft: #E3EEEC; --ink: #17262A; --muted: #5B6B6E;
  --paper: #F6F8F7; --line: #D5DEDC; --amber: #B7791F; --amber-soft: #FBF1DC;
  --pass: #2D7A4B; --miss: #B03A3A;
}
html, body, .stApp, .stMarkdown p, .stMarkdown li, label, input, textarea, button p { font-family: 'IBM Plex Sans', sans-serif; }
.block-container { padding-top: 3.2rem; max-width: 1180px; }
.mast { background: var(--ledger); color: #fff; margin: 0 -4rem 1.6rem; padding: 2.4rem 4rem 1.8rem; }
.mast h1 { color: #fff; font-weight: 700; font-size: 2.1rem; letter-spacing: -0.01em; margin: 0; padding: 0; }
.mast p { color: #CFE3DF; max-width: 68ch; margin: .5rem 0 0; font-size: 1.02rem; line-height: 1.5; }
.mast a { color: #fff; text-decoration: underline; text-underline-offset: 3px; }
.doc { background: #fff; border: 1px solid var(--line); border-left: 4px solid var(--ledger);
  padding: 1.3rem 1.6rem; margin: .4rem 0 1.4rem; }
.doc h3 { font-size: 1.15rem; font-weight: 600; margin: 0 0 .6rem; color: var(--ink); padding: 0; }
.doc .body { font-family: 'Source Serif 4', serif; font-size: 1.12rem; line-height: 1.75; color: var(--ink); max-width: 72ch; }
.doc mark { background: var(--amber-soft); color: inherit; padding: .05em .15em; border-bottom: 2px solid var(--amber); }
.doc sup { font-family: 'IBM Plex Sans', sans-serif; font-size: .68rem; font-weight: 600; color: var(--amber); margin-left: .15em; }
.doc .legend { font-size: .82rem; color: var(--muted); margin-top: .8rem; }
.counts { display: flex; flex-wrap: wrap; border-top: 1px solid var(--line); border-bottom: 1px solid var(--line); margin: 1rem 0 1.2rem; }
.counts div { flex: 1 1 120px; padding: .7rem 1rem .7rem 0; }
.counts div + div { border-left: 1px solid var(--line); padding-left: 1rem; }
.counts b { display: block; font-size: 1.7rem; font-weight: 600; color: var(--ledger); line-height: 1.1; }
.counts span { font-size: .85rem; color: var(--muted); }
.summary { color: var(--ink); max-width: 80ch; line-height: 1.6; }
.item { padding: .85rem 0; border-bottom: 1px solid var(--line); display: grid; grid-template-columns: 4.2rem 1fr; gap: .2rem 1rem; }
.item .id { font-weight: 600; color: var(--ledger); font-size: .92rem; padding-top: .1rem; }
.item .main { color: var(--ink); line-height: 1.55; max-width: 80ch; }
.item .sub { grid-column: 2; color: var(--muted); font-size: .9rem; line-height: 1.5; max-width: 80ch; }
.tag { display: inline-block; font-size: .75rem; font-weight: 500; padding: .08rem .5rem; border-radius: 3px;
  margin-right: .4rem; vertical-align: 1px; background: var(--ledger-soft); color: var(--ledger); }
.tag.q { background: var(--amber-soft); color: #7A4F0E; }
.tag.positive { background: #E4F2E9; color: var(--pass); }
.tag.negative { background: #F6E3E3; color: var(--miss); }
.tag.boundary { background: var(--amber-soft); color: #7A4F0E; }
.ac { margin: .35rem 0 0; padding-left: 0; list-style: none; }
.ac li { margin: .25rem 0; line-height: 1.5; }
.ac li b { color: var(--ledger); font-weight: 600; }
.score { display: flex; align-items: baseline; gap: .7rem; margin: .4rem 0 .2rem; }
.score b { font-size: 2.4rem; font-weight: 700; color: var(--ledger); line-height: 1; }
.score span { color: var(--muted); }
.bar { height: 6px; background: var(--line); margin: .5rem 0 1rem; }
.bar i { display: block; height: 100%; background: var(--ledger); }
.check { display: grid; grid-template-columns: 1.6rem 1fr; gap: .1rem .6rem; padding: .7rem 0; border-bottom: 1px solid var(--line); }
.check .mark { font-weight: 700; font-size: 1.05rem; line-height: 1.4; }
.check .mark.ok { color: var(--pass); } .check .mark.no { color: var(--miss); }
.check .why { grid-column: 2; color: var(--muted); font-size: .88rem; }
h2, h3 { color: var(--ink); }
[data-testid="stSidebar"] { background: var(--paper); border-right: 1px solid var(--line); }
@media (max-width: 640px) {
  .mast { margin: 0 -1rem 1.2rem; padding: 1.6rem 1rem 1.3rem; }
  .mast h1 { font-size: 1.6rem; }
  .item { grid-template-columns: 1fr; } .item .sub { grid-column: 1; }
  .counts div + div { border-left: 0; padding-left: 0; }
}
</style>
"""


# ---------- data ----------

@st.cache_data
def load_cases() -> dict[str, dict]:
    cases = {}
    for set_name, folder in (("tuning", EVALS / "cases"), ("held-out", EVALS / "holdout")):
        for f in sorted(folder.glob("*.json")):
            case = json.loads(f.read_text(encoding="utf-8"))
            case["set"] = set_name
            cases[case["id"]] = case
    return cases


def run_dirs() -> dict[str, Path]:
    """Prompt version -> folder of saved outputs, e.g. {'v1': .../gemini-3.8-flash_v1}."""
    dirs = {}
    for d in sorted((EVALS / "outputs").glob("*_v*")):
        if d.is_dir():
            dirs[d.name.rsplit("_", 1)[1]] = d
    return dirs


def saved_runs(run_dir: Path, case_id: str) -> dict[int, Path]:
    runs = {}
    first = run_dir / f"{case_id}.json"
    if first.exists():
        runs[1] = first
    for f in run_dir.glob(f"{case_id}__run*.json"):
        runs[int(f.stem.split("__run")[1])] = f
    return dict(sorted(runs.items()))


def judged_checks(analysis: Analysis, case: dict, output_file: Path):
    """Model-graded results if a saved verdict exists, else None."""
    from ba_copilot.judge import JudgeOutput, validate

    cached = sorted((output_file.parent / "judged").glob(f"{output_file.stem}.*.json"))
    if not cached:
        return None, None
    raw = JudgeOutput.model_validate_json(cached[0].read_text(encoding="utf-8"))
    judge_model = cached[0].name[len(output_file.stem) + 1:-len(".json")]
    return validate(analysis, case["expectations"], raw), judge_model


def jira_csv(analysis: Analysis) -> bytes:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "jira.csv"
        to_jira_csv(analysis, path)
        return path.read_bytes()


# ---------- rendering ----------
# Model output is escaped before it goes into HTML.

def html(markup: str) -> None:
    st.markdown(markup, unsafe_allow_html=True)


def requirement_doc(title: str, requirement: str, a: Analysis | None) -> None:
    """The requirement as the document under review, with the sentences each business rule came from marked."""
    body = escape(requirement)
    marked = 0
    if a:
        for r in a.business_rules:
            quote = escape(r.source_quote.strip().rstrip("."))
            if len(quote) > 12 and quote in body:
                body = body.replace(quote, f"<mark>{quote}</mark><sup>{escape(r.id)}</sup>", 1)
                marked += 1
            elif len(quote) > 12:  # rule quotes the same sentence as an earlier rule: add its ID to that mark
                pattern = re.escape(quote) + r"</mark>((?:<sup>[^<]*</sup>)+)"
                body, n = re.subn(pattern, lambda m: f"{quote}</mark>{m.group(1)}<sup>{escape(r.id)}</sup>", body, 1)
                marked += n
    legend = ('<div class="legend">Each marked sentence is where the business rules tagged next to it came from.</div>'
              if marked else "")
    html(f'<div class="doc"><h3>{escape(title)}</h3><div class="body">{body}</div>{legend}</div>')


def counts(a: Analysis) -> None:
    parts = [("Open questions", len(a.open_questions)), ("Business rules", len(a.business_rules)),
             ("Risks", len(a.risks)), ("User stories", len(a.stories)), ("UAT tests", len(a.uat_cases))]
    html('<div class="counts">' + "".join(f"<div><b>{n}</b><span>{label}</span></div>" for label, n in parts)
         + "</div>")


def items(rows: list[tuple[str, str, str, str]]) -> None:
    """Rows of (id, tag html, main text, sub text)."""
    if not rows:
        st.caption("None.")
        return
    html("".join(
        f'<div class="item"><div class="id">{escape(i)}</div><div class="main">{tag}{escape(main)}</div>'
        + (f'<div class="sub">{sub}</div>' if sub else "") + "</div>"
        for i, tag, main, sub in rows
    ))


def tag(text: str, cls: str = "") -> str:
    return f'<span class="tag {cls}">{escape(text)}</span>'


def show_analysis(a: Analysis, file_stub: str) -> None:
    html(f'<p class="summary">{escape(a.summary)}</p>')
    counts(a)

    tabs = st.tabs(["Open questions", "Rules and risks", "User stories", "UAT tests"])

    with tabs[0]:
        st.caption("What to ask the business before anything is built.")
        items([(q.id, tag(q.category, "q"), q.question, escape(q.why_it_matters)) for q in a.open_questions])

    with tabs[1]:
        st.markdown("##### Business rules")
        items([(r.id, "", r.rule, f"From: “{escape(r.source_quote)}”") for r in a.business_rules])
        st.markdown("##### Risks")
        items([(r.id, tag(r.type), r.description, "") for r in a.risks])

    with tabs[2]:
        rows = []
        for s in a.stories:
            acs = "".join(
                f"<li><b>{escape(ac.id)}</b> Given {escape(ac.given)}, when {escape(ac.when)}, "
                f"then {escape(ac.then)}</li>" for ac in s.acceptance_criteria
            )
            rows.append((s.id, tag(s.priority),
                         f"As a {s.as_a}, I want {s.i_want}, so that {s.so_that}.",
                         f'<ul class="ac">{acs}</ul>'))
        items(rows)

    with tabs[3]:
        st.caption("Each test names the acceptance criteria it covers.")
        items([(t.id, tag(t.type, t.type), t.title,
                f"Covers {escape(', '.join(t.covers))}. {escape(' / '.join(t.steps))}. "
                f"<br>Expected: {escape(t.expected_result)}") for t in a.uat_cases])

    st.write("")
    st.download_button("Download as Jira CSV", jira_csv(a), file_name=f"{file_stub}_jira.csv", mime="text/csv")


def show_checks(rows, title: str, caption: str) -> None:
    passed, total = sum(ok for _, ok, _ in rows), len(rows)
    st.markdown(f"##### {title}")
    st.caption(caption)
    html(f'<div class="score"><b>{passed} of {total}</b><span>caught</span></div>'
         f'<div class="bar"><i style="width:{100 * passed / total:.0f}%"></i></div>')
    html("".join(
        f'<div class="check"><div class="mark {"ok" if ok else "no"}">{"✓" if ok else "✗"}</div>'
        f'<div>{escape(name)}</div>' + (f'<div class="why">{escape(detail)}</div>' if detail else "") + "</div>"
        for name, ok, detail in rows
    ))


# ---------- pages ----------

def examples_page() -> None:
    cases = load_cases()
    dirs = run_dirs()
    if not dirs:
        st.warning("No saved outputs found in evals/outputs.")
        return

    with st.sidebar:
        case_id = st.selectbox(
            "Requirement", list(cases),
            format_func=lambda cid: f"{cases[cid]['title']} ({cases[cid]['set']})",
        )
        versions = [v for v in dirs if saved_runs(dirs[v], case_id)]
        version = st.radio("Prompt version", versions, index=len(versions) - 1, horizontal=True,
                           help="v1: role and steps. v2: adds an explicit BA checklist.")
        runs = saved_runs(dirs[version], case_id)
        run = st.selectbox("Run", list(runs), format_func=lambda r: f"Run {r} of {len(runs)}",
                           help="Each requirement was run 3 times, because model output varies between calls.")

    case = cases[case_id]
    output_file = runs[run]
    analysis = Analysis.model_validate_json(output_file.read_text(encoding="utf-8"))

    requirement_doc(case["title"], case["requirement"], analysis)

    result_tab, eval_tab = st.tabs(["Analysis", "How it scored"])
    with result_tab:
        show_analysis(analysis, f"{case_id}_{version}_run{run}")
    with eval_tab:
        judged, judge_model = judged_checks(analysis, case, output_file)
        if judged:
            show_checks(judged, "What a BA should have caught",
                        f"Checklist written before the run, graded by {judge_model}. A pass counts only if the "
                        "judge points to an item that exists in the right section.")
        else:
            show_checks(content_checks(analysis, case["expectations"]), "What a BA should have caught",
                        "Keyword checks. No model-graded verdict is saved for this run yet.")
        st.write("")
        show_checks(structural_checks(analysis), "Structure and traceability",
                    "Unique IDs, every acceptance criterion tested, negative and boundary tests present.")


def live_page() -> None:
    from ba_copilot.generator import ProviderBusy, QuotaExhausted, analyse

    st.markdown("#### Analyse your own requirement")
    st.caption("Uses Google Gemini with your own free key from aistudio.google.com/apikey. "
               "The key is used for this request only and is not stored. Use fictional data only.")

    sample = (ROOT / "examples" / "requirement.txt").read_text(encoding="utf-8").strip()
    requirement = st.text_area("Business requirement", value=sample, height=140)
    c1, c2 = st.columns([2, 1])
    key = c1.text_input("Gemini API key", type="password")
    version = c2.radio("Prompt version", ["v2", "v1"], horizontal=True)

    if st.button("Analyse requirement", type="primary", disabled=not (key and requirement.strip())):
        with st.spinner("Analysing. This usually takes 20 to 60 seconds."):
            try:
                st.session_state["live"] = (requirement, analyse(requirement, prompt_version=version, api_key=key))
            except QuotaExhausted:
                st.error("This key has used its free daily quota. It resets at 09:00 Central European time.")
            except ProviderBusy:
                st.error("Gemini is overloaded right now. Try again in a few minutes.")
            except Exception as e:  # show the provider's message, e.g. an invalid key
                st.error(f"The requirement could not be analysed: {str(e)[:300]}")

    if "live" in st.session_state:
        text, analysis = st.session_state["live"]
        requirement_doc("Your requirement", text, analysis)
        show_analysis(analysis, "my_requirement")
        st.write("")
        show_checks(structural_checks(analysis), "Structure and traceability",
                    "Content checks need a checklist written in advance, so only structure is scored here.")


# ---------- layout ----------

html(CSS)
html(
    '<div class="mast"><h1>Lending BA Assistant</h1>'
    "<p>Reads a vague lending requirement the way a Business Analyst would: it asks what is missing, "
    "pulls out the rules and risks, and writes user stories and UAT tests that trace back to each other. "
    f'Every run is scored against a checklist. <a href="{REPO_URL}">Code and evaluation on GitHub</a></p></div>'
)

with st.sidebar:
    mode = st.radio("Mode", ["Examples", "Try your own"],
                    captions=["Saved results, no key needed", "Needs a free Gemini key"])
    st.divider()

if mode == "Examples":
    examples_page()
else:
    live_page()

st.sidebar.caption("All requirements and data are fictional. Demo Bank is not a real bank.")
