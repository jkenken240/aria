# ARIA Stage 1 — Progress

> **STAGE 1 FINAL (version 1.1.0) IS COMPLETE; Stage 1 is frozen again.** (It was unfrozen for the work below.) Ken's rule: ARIA cannot move to Stage 2 until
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
3. **App (done).** House estimate page, house chat cards, experience badge, first-run "Import library" step,
   library counts per country in Settings, lessons and benchmarks in Settings, all user data on E:.
4. **Tests, installer, docs, release (done; install test pending, see B4).** Playwright (form, edit assumption, confirm, export Excel, check cells),
   installer test, README / screenshots / DEMO_SCRIPT / CV_LINES, REPORT.md, release v1.1.0.

## Done before (Stage 1, v1.0.0 – v1.0.4)
- v1.0.0–v1.0.4: engine (9 tools), library with citations, brain (Claude + Ollama), desktop app, tests, installer,
  docs; citation safety work; engine start-up with retry. 407 Python tests, 17/17 Playwright at v1.0.4.

## Next (resume here)
Stage 1 Final is built and tested (1 Nov 2026): round-2 and round-3 reviewer items fixed, 624 Python tests, 22 app
tests, packaged-app test with first-run import (PH 3 documents), installer `app/dist/ARIA-Setup-1.1.0.exe` built.
Left: (1) Ken uninstalls the old all-users ARIA 1.0.4 (E:\Apps\ARIA) and the install test is run (BLOCKERS B4);
(2) a live Claude check when a key exists (B2). Release v1.1.0 on GitHub is done as the last step of this session.

## Known issues
- No Claude API key (Ken uses Ollama only). The Claude path is tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — their code checks are NOT CHECKED. IT and US
  libraries have no house rules (room sizes, ceiling heights) — NOT CHECKED there too. See BLOCKERS.md.
- All prices, rates, productivity values and ratio ranges are SAMPLE / TYPICAL values made for this project.
- Older known issues from v1.0.4 (citation coverage, cut titles) are unchanged.
