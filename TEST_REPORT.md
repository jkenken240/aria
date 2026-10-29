# ARIA Stage 1 — Test Report (version 1.0.1)

Date: 30 October 2026. All tests were run on the build PC (Windows 11, Python 3.14, Node 26, Electron 37).

## Summary

| Test group | Result |
|---|---|
| Golden tests (`test_cases/golden_tests.json`) — 14 calculations + 6 bad inputs | **20 / 20 pass** |
| Python tests (engine + brain, all) | **338 pass, 0 fail** |
| Code coverage (engine + brain, test files not counted) | **97 %** (goal: 90 %) |
| Behavior tests BT-01 to BT-06 with a fake (mocked) AI | **all pass** |
| Desktop end-to-end tests (Playwright, real app + real engine) | **15 / 15 pass** |
| Live chat check — one message per tool, real Ollama brain (llama3.1) | **9 / 9 pass** (2 needed a correction) |
| Installer test — install, open, calculate, uninstall (v1.0.1) | **pass** |
| Live Claude API test | **not run** — no API key yet (Ken's choice). Claude is tested with a fake AI only. |

## New in 1.0.1

**Citations (`engine/tests/test_citations.py`, 11 tests).** Text copied in the layout of the pages that showed the
bug (BP 220 IRR p.25–26: "4.3 Row house" followed by a column of figures; PD 1096 IRR parking table rows such as
"1.2 Division A-2 …" and "6.5 Optional 0.5 Optional 0.5"). Checks: table rows are never section names; real headings
still work (NTC 4.1.6.1.3, NBC 9.8.8.3, OSHA § 1926.652, SECTION/RULE); an old section label (more than 5 pages back)
is dropped; a citation without a sure section reads "document, page N". The same checks also run on the real
PH PDFs on this PC (BP 220, PD 1096, PD 957): **0 numbered labels with figures** remain. In the full rebuilt
library, 10 % of text parts are cited by document + page only.

**Brain reliability (`brain/tests/test_reliability.py`, 26 tests).** With a fake AI:
- every tool call is checked against the tool's rules before it runs (missing or unknown names, wrong types,
  values not allowed); a wrong call is not run and the AI is told exactly what to fix;
- wrong tool input 3 times → clear message "ARIA could not finish this request…";
- no tool used for a calculation → retry with a corrected prompt that names the right tool (up to 2 retries);
  still no tool → clear message, and the unchecked number is not shown;
- numbers not from the engine → retry; still there → a clear warning at the top of the answer;
- a section not from the library → retry;
- asking the user for a missing size, or an engine error message, is not counted as a missed step.

**Live check after the change.** 9/9 tools pass with Ollama. Curb and gutter needed 2 corrections and formwork 1;
unit conversion gave the right result card but its text kept an unchecked number, so ARIA showed the warning.

## What was tested

**Golden tests.** Every case in the golden file gives exactly the expected answer, for example:
slab 3.780 m³, footings 10.800 m³, earthworks cut 615.000 / fill 185.000 m³, prismoidal 546.667 m³,
trench backfill 53.363 m³, rebar 551.111 kg, formwork 27.000 m², 120 m³ = 156.954 yd³,
PH estimate total 89,372.01, CA estimate total 52,148.25. Bad inputs (negative or zero size, wrong list
lengths, stations going backwards, unknown country, volume to mass) are rejected with the expected message.

**Engine tests.** Every calculation, edge cases and bad inputs: units with every tool, imperial mode, mixed
units (converted and shown), unknown input names, numbers too big or not a number, money rounding
(round each line, then sum), count and lump-sum units, country profiles, database (projects, prices,
settings), library search (citations, "Not in my library", Italian words, word stems, weak matches refused),
Excel report (5 sheets, live formulas match ARIA's numbers, disclaimer on every sheet), DXF reader
(sample drawing: 6 lots × 150.000 m² = 900.000 m², center line 147.124 m), CSV import, the API server and its
security lock.

**Brain tests (fake AI).** The fake AI calls each of the 9 tools through the chat; the card values match the
golden answers. Also tested: asks for the country when missing (BT-02), cites the library (BT-03, BT-06),
"Not in my library" when nothing is found, converts the previous result (BT-04), estimate + Excel (BT-05),
numbers the AI invents are flagged "unverified", a clause the AI invents is flagged, a broken brain falls back
to the next one, and a clear message when no brain is available.

**Desktop end-to-end tests (Playwright).** The real Electron app with the real Python engine:
startup disclaimer · chat calculation (BT-01) · convert previous result (BT-04) · Excel export from chat ·
asks for country (BT-02) · PH citation (BT-03) · AU "Not in my library" · IT NTC 2018 §4.1.6.1.3 (BT-06) ·
imperial switch (ft³/yd³) · all 9 calculator forms + estimate + DXF · bad input message · project create,
add results, estimate (89,372.01), Excel export with formulas · unit prices, library, settings, dark mode ·
project reopens after restart · one live chat with the Ollama brain.
The scripted tests use a fixed test brain so they give the same result every time.

**Live chat check** (`scripts/live_chat_check.py`, results in `docs/live_chat_check.json`). The first run gave
7/9: the small local model sent two lists as text. ARIA now turns that text into a real list before calling the
engine. Second run: 9/9. Note: a small local model can still miss sometimes (one live end-to-end run failed once
and passed on the next try). Claude is expected to be more reliable.

**Installer test.** `ARIA-Setup-1.0.0.exe` installed silently into `E:\ARIA\install-test`, the installed app
started, showed the disclaimer and calculated 3.780 m³, then the uninstaller removed the program, shortcuts
and the uninstall entry.

## Screenshots

- `docs/screenshots/` — the app with the real Ollama brain (used in the README).
- `docs/screenshots/e2e/` — screenshots taken by the automatic tests.

## How to run the tests

```
.venv\Scripts\python -m pytest --cov=engine --cov=brain --cov-config=.coveragerc
cd app
npx playwright test tests/aria.e2e.spec.js
set ARIA_INSTALLED_EXE=<path to installed ARIA.exe> && npx playwright test tests/installed.spec.js
```
