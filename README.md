# Lending BA Assistant

**[Live demo](https://lending-ba-assistant.streamlit.app/)**: browse the six example requirements and how each run scored, no key needed.

Turns a vague business requirement for a banking lending product into documentation a delivery team can use: open questions for stakeholders, business rules, risks, user stories with Given/When/Then acceptance criteria, and UAT test cases, all traceable to each other and exportable to Jira.

The part that matters most is the **evaluation**: every change to the prompt is scored against a set of fictional requirements with the points a good Business Analyst would be expected to catch.

> All data in this repository is fictional. "Demo Bank" is not a real bank.

## Why

As a Product Owner for consumer loans, overdrafts and credit cards, most delivery problems I saw started with requirements that left out eligibility rules, limits, consent, rejection paths or what happens outside working hours. This tool asks those questions first, then writes the stories and tests.

## Web demo

```bash
streamlit run app.py
```

- **Examples** shows the saved outputs for all six requirements, for each prompt version and run, with how each one scored. It needs no API key.
- **Try your own** analyses a requirement you type, using a Gemini key you paste. The key is used for that request only and is not stored.

## How it works

```
requirement text
      │
      ▼
LLM: Gemini (default, free tier) or Claude
      │   system prompt in prompts/vN.md
      │   output must match the Pydantic schema in ba_copilot/schema.py
      │   (Gemini: JSON schema mode, Claude: forced tool call)
      ▼
Analysis  ──►  structural checks (IDs unique, every AC tested, negative + boundary tests)
          ──►  content checks (did it catch what a BA should?)
          ──►  Jira CSV export
```

## Quick start

```bash
pip install -r requirements.txt
cp .env.example .env          # add your GEMINI_API_KEY (free at aistudio.google.com)

python analyse.py examples/requirement.txt --jira jira.csv
python -m evals.run_eval --runs 3 --note "first run"
python -m evals.run_eval --set holdout --runs 3 --note "first run"
pytest                         # offline tests, no API key needed
```

## Evaluation

Each file in `evals/cases/` (tuning set) and `evals/holdout/` (held-out set) holds one fictional requirement and a list of expectations, for example *"asks how bad credit history is defined"* or *"has a boundary test at exactly 3x salary"*. Every run appends a row to `evals/results.md`, so the effect of each prompt change is visible.

LLM output changes from one call to the next, so each prompt version is run **3 times per case** and the average is reported, together with the range across runs. Each check is reported as PASS (every run), FAIL (no run) or FLAKY (some runs).

The cases are split in two sets. The **tuning** set was used while writing the prompts. The **held-out** set was written afterwards and never used to change a prompt, so it shows whether an improvement carries over to requirements the prompt has not seen.

### Results (gemini-3.8-flash, 3 runs per case)

| Prompt | Tuning set (3 cases, 29 checks) | Held-out set (3 cases, 28 checks) |
|---|---|---|
| v1: role and step-by-step instructions | 72% (62-79) | 67% (57-75) |
| v2: v1 + explicit BA checklist | **84%** (79-86) | **79%** (75-82) |
| Improvement | +12 | **+12** |

Range across runs in brackets. Structure checks scored 98-100% for both prompts on both sets.

The improvement on the held-out set is the same as on the tuning set, so the checklist generalises rather than fitting the first three cases. v2 is also more consistent: its range across runs is narrower.

The v2 checklist asks the model to define every number it sees and test at, above and below each limit, to write a negative test for every eligibility condition, to ask about repetition and retries, and to always assess fraud.

| Tuning set: checks v1 never or rarely passed | v1 | v2 |
|---|---|---|
| Overdraft: UAT case above 3x salary | 0/3 | 3/3 |
| Consumer loan: UAT case for a customer without salary at the bank | 0/3 | 2/3 |
| Virtual card: fraud risk raised | 1/3 | 3/3 |
| Overdraft: asks which salary figure is used | 2/3 | 3/3 |
| Overdraft: asks how often an increase can be requested | 2/3 | 3/3 |

**What I learned**

- One run is not enough. The same prompt scored anywhere from 62% to 79% on the same cases.
- Structure was never the problem: forcing a JSON schema gave 100% traceability from the first version. The gaps were in BA judgement, which is what the checklist targets.
- Still missed: whether an overdraft customer must have their salary paid into the bank (0/3), and v2 raised contract amendment less often than v1 (1/3 against 3/3).
- A held-out set is what makes the result believable. The v2 rules were written after seeing the tuning failures, so the tuning score alone could have been optimistic. The same +12 on unseen cases shows it was not.
- Both prompts still never write a test for a value **above** a limit on the held-out set: a repayment larger than the outstanding balance (0/3) and a transaction above an employee card limit (0/3), even though v2 asks for it. This is the target for v3, after checking that the keyword check is not simply missing different wording.

Switch providers with `LLM_PROVIDER=gemini` or `LLM_PROVIDER=claude` in `.env` to compare models on the same cases.

### Model-graded checks

Keyword checks turned out to be unreliable in both directions. Reading the saved outputs by hand showed tests the keywords missed ("Exceeding Full Settlement Balance" is not "exceeds the outstanding") and passes they gave wrongly ("rejects values greater than 3" counted as a test for a rejected request).

`--judge` scores content with a second model instead. For each expectation the judge must cite the ID of the item that satisfies it, such as `TC-7`. The code accepts a pass only if that ID exists and sits in one of the sections the expectation allows, so the judge cannot pass something it did not point to. Verdicts are cached, so re-scoring costs no API calls.

```bash
python -m evals.run_eval --runs 3 --judge --note "v2"   # JUDGE_MODEL in .env, a different model from the generator
```

On the three limit checks counted by hand, the judge matched the manual count every time, while the keyword checks under-counted all three. Overall, keyword checks agreed with the judge on only 69-74% of checks.

**Known limitations:** there are 6 cases so far, written by one person, and the judge is itself a model, so its verdicts are spot-checked by hand rather than trusted blindly.

## Roadmap

- [x] Schema, prompt v1, CLI, Jira export
- [x] Gemini and Claude providers
- [x] 3 eval cases with structural and keyword checks
- [x] Run baseline, iterate the prompt to v2 and record results over 3 runs
- [x] Held-out eval cases the prompt was not tuned on
- [ ] Prompt v3: tests above every limit
- [x] Model-graded content checks with verifiable evidence
- [ ] Re-score v1 and v2 with the judge
- [ ] 10+ eval cases
- [x] Simple web UI (Streamlit)
- [x] Public demo link
- [ ] MCP server exposing fictional loan-application data
