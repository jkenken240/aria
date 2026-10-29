# ARIA Stage 1 — Progress

## Done
- M1 Engine: 9 calculation tools, 6 country profiles, golden tests pass (20/20). Reviewer rounds 1 done.
- M2 Services: SQLite (projects, unit prices, settings, schedules table for Stage 3), FTS5 knowledge search
  (porter stemming, relevance check, document + section + page citations), Excel export (5 sheets, live formulas),
  DXF reader + sample DXF, CSV import. 8 public documents downloaded and indexed (PH 3, CA 1, US 2, IT 2).
- M3 Brain: Claude (main) + Ollama (fallback) + Mock (tests); rule-based code-question routing; "Not in my
  library"; clause backstop; number check. Reviewer rounds 1–2 done.
- API server (FastAPI) locked with a per-launch token.
- M4 Desktop app (Electron): chat, calculators (9 tools + DXF), projects, unit prices, library (Add document,
  Import folder), settings (API key, brain, defaults), light/dark, disclaimer on startup and in footer.
- M5 Playwright: 15 end-to-end tests pass (incl. one live Ollama chat); screenshots in docs/screenshots.
- M6 Packaging: PyInstaller engine + NSIS installer (app/dist/ARIA-Setup-1.0.0.exe). Install → launch →
  calculate → uninstall test passed.
- Docs: README, docs/DEMO_SCRIPT.md, docs/CV_LINES.md drafted.

## In progress
- Reviewer for M4/M5 (app, e2e, installer).

## Next
- Fix reviewer items; live chat check of all 9 tools with Ollama (scripts/live_chat_check.py).
- TEST_REPORT.md, GitHub Release v1.0.0 with the installer, REPORT.md.

## Known issues
- No Claude API key yet (Ken's choice). Claude brain tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — see BLOCKERS.md.
- Some section labels in citations come from table rows (e.g. BP 220 "4.3 Row house"); the page number and
  text are right, the label can be off. Check the page when citing.
