# ARIA Stage 1 — Progress

## Done
- M1 Engine: 9 calculation tools, 6 country profiles, golden tests pass (20/20). Reviewer round 1 fixes done.
- M2 Services: SQLite (projects, unit prices, settings, schedules table for Stage 3), FTS5 knowledge search
  with document + section citations, Excel export (5 sheets, live formulas), DXF reader + sample DXF, CSV import.
  8 public documents downloaded and indexed (PH 3, CA 1, US 2, IT 2). Failures in BLOCKERS.md.
- M3 Brain: Claude (main) + Ollama (fallback) + Mock (tests); tool routing; rules: ask country, library-only
  citations, "Not in my library", number check. Live Ollama smoke test passed (BT-01, BT-04).
- API server (FastAPI) with tests. 232 Python tests pass.

## In progress
- Reviewer for M2/M3.

## Next
- M4: Electron app (chat, calculators, projects, unit prices, library, settings, light/dark).
- M5: Playwright e2e + screenshots.
- M6: PyInstaller engine + electron-builder installer, install test, GitHub release, docs, REPORT.md.

## Known issues
- No Claude API key yet (Ken's choice). Claude brain tested with mocks only.
- AU and AE have no documents in the library (downloads blocked) — see BLOCKERS.md.
