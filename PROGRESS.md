# ARIA Stage 1 — Progress

> **STAGE 1 IS UNFROZEN for "Stage 1 Final" (target version 1.1.0).** Ken's rule: ARIA cannot move to Stage 2 until
> she estimates and takes off like an experienced engineer. Task: `STAGE1_FINAL_PROMPT.md`.

## Experience ladder (status)

| Country | Level 1 (1-storey) | Level 2 (2-storey) | Shown in the app |
|---|---|---|---|
| PH | passed (GH-01, EXP-L1-PH) | passed (GH-07, EXP-L2-PH) | Experience level: 2 of 6 |
| AU | passed (GH-02, EXP-L1-AU) | passed (GH-08, EXP-L2-AU) | Experience level: 2 of 6 |
| CA | passed (GH-03, EXP-L1-CA) | passed (GH-09, EXP-L2-CA) | Experience level: 2 of 6 |
| US | passed (GH-04, EXP-L1-US) | passed (GH-10, EXP-L2-US) | Experience level: 2 of 6 |
| AE | passed (GH-05, EXP-L1-AE) | passed (GH-11, EXP-L2-AE) | Experience level: 2 of 6 |
| IT | passed (GH-06, EXP-L1-IT) | passed (GH-12, EXP-L2-IT) | Experience level: 2 of 6 |

Levels 3–6 (duplex, small commercial, subdivision road and drainage, mid-rise) come later. The status file is
`engine/playbook/experience.yaml`; `brain/tests/test_experience_levels.py` re-checks every claim.

## Stage 1 Final — milestones

1. **Engine (done, review round 1 done, round-1 MUST FIX fixed).** Playbooks for 6 countries (`engine/playbook/`),
   house estimator (`engine/house/`): typical assumptions, takeoff, BOQ with materials + labor split, markups, fees,
   furniture, schedule, materials list, benchmark ratio checks, scope checks, library-only code checks, lessons log,
   benchmarks import; Excel BOQ (10 sheets); API routes. Golden GH-01 exact; GH-02..GH-12 hand-checked.
2. **Brain / chat (done, waiting for review).** House flow in chat (fixed reader + checked AI extraction), assumptions
   before pricing, edits and lessons in chat, senior-engineer rules (no re-asking, no no-op tool, no raw JSON or
   internal errors), experience tests in all six countries (mocked) and live with llama3.1 and qwen3.5:4b.
3. **App (in progress).** House estimate page, house chat cards, experience badge, first-run "Import library" step,
   library counts per country in Settings, lessons and benchmarks in Settings, all user data on E:.
4. **Tests, installer, docs, release (next).** Playwright (form, edit assumption, confirm, export Excel, check cells),
   installer test, README / screenshots / DEMO_SCRIPT / CV_LINES, REPORT.md, release v1.1.0.

## Done before (Stage 1, v1.0.0 – v1.0.4)
- v1.0.0–v1.0.4: engine (9 tools), library with citations, brain (Claude + Ollama), desktop app, tests, installer,
  docs; citation safety work; engine start-up with retry. 407 Python tests, 17/17 Playwright at v1.0.4.

## Next (resume here)
Session stopped at the usage limit (31 Oct 2026). Milestone 3 (app) is wired and 5/5 new Playwright tests pass
(app/tests/house.e2e.spec.js). Reviewer round 2 (engine + brain) is done; its MUST FIX items are NOT fixed yet:
1. Read "N-storey" for any N in chat; N >= 3 -> later-level reply; engine: facts storeys 0 must be refused
   (assume.py uses `self.fact("storeys") or default` -> use an explicit None check).
2. Chat size with a minus sign ("-7x7 m") must be refused, not read as 7 x 7 (house_flow.SIZE).
3. `_save_lesson` in brain/agent.py must catch ARIAError and answer in plain words (zero-value lesson crash).
4. TYPICAL plausibility limits (common.yaml `limits`, metric, converted for imperial) checked in Builder.pick for
   given, edited and lesson values (footing 40 m, height 30 m, overhang 10 m, 200 x 200 m floor); 10x typo tests.
5. While assumptions wait: code questions and calculations go to their normal path; a country alone is not an
   edit; a new house request with a size starts fresh. Edits after pricing reopen the assumptions.
6. SHOULD FIX from round 2: price/add/remove lessons in chat, currency on scope money lines, person-days 1 decimal,
   door count and price per door in the doors line, stricter bare country codes (IT/US), no silent unit for AI height,
   number words blocked in the AI note, numbers with units flagged in general-knowledge text, stronger Level-2 check
   (per-country words), a test for the "level not proven" warning, DECISIONS entry for bedroom rounding
   (bedrooms = floor area / per-bedroom area, rounded to nearest).
Then: reviewer round 3 (milestones 2+3), full pytest + all Playwright, installer build + install test, README /
screenshots / DEMO_SCRIPT / CV_LINES, TEST_REPORT.md, REPORT.md (include model choice and the larger-model note:
this PC has an RTX 2060 6 GB + 16 GB RAM; llama3.1 8B is kept; a ~14B model would not fit in 6 GB VRAM), release v1.1.0.

## Known issues
- No Claude API key (Ken uses Ollama only). The Claude path is tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — their code checks are NOT CHECKED. IT and US
  libraries have no house rules (room sizes, ceiling heights) — NOT CHECKED there too. See BLOCKERS.md.
- All prices, rates, productivity values and ratio ranges are SAMPLE / TYPICAL values made for this project.
- Older known issues from v1.0.4 (citation coverage, cut titles) are unchanged.
