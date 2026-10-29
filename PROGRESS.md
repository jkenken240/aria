# ARIA Stage 1 — Progress

## Done (Stage 1 complete)
- M1 Engine: 9 calculation tools, 6 country profiles, golden tests 20/20.
- M2 Services: SQLite, FTS5 code library with citations, Excel export, DXF, CSV; 8 public documents indexed.
- M3 Brain: Claude (main) + Ollama (fallback); rule-based code-question routing; number and clause checks.
- M4 Desktop app (Electron) with all pages, light/dark, disclaimer everywhere.
- M5 Tests: 301 Python tests (97% coverage), 15/15 Playwright, live Ollama chat 9/9, installer test pass.
- M6 Installer (NSIS) + GitHub Release v1.0.0; README, DEMO_SCRIPT, CV_LINES, TEST_REPORT, REPORT.
- Reviewer: M1 1 round; M2/M3 2 rounds; M4/M5 2 rounds (no MUST FIX left).

## Next (Stage 2)
- See REPORT.md section 6 (voice). Before that: add the Claude API key and AU/AE documents (BLOCKERS.md).

## Known issues
- No Claude API key yet (Ken's choice). Claude brain tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — see BLOCKERS.md.
- Some citation section labels come from table rows; page and text are right.
- The small local model (llama3.1) can occasionally miss a tool call.
