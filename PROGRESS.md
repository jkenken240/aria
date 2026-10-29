# ARIA Stage 1 — Progress

## Done (Stage 1 complete, version 1.0.1)
- v1.0.0: engine (9 tools), library with citations, brain (Claude + Ollama), desktop app, tests, installer, docs.
- v1.0.1: citation fix (strict heading rules; document + page when unsure; 0 suspicious names in the full library);
  brain reliability (every tool call validated, the same arguments run; up to 2 corrected retries; clear message on
  failure). 367 Python tests (97%), 15/15 Playwright, live Ollama 9/9, installer test pass.
  Reviewer rounds 1-2 on v1.0.1: citation MUST FIX items fixed (independent audit: 0 failing labels);
  round 3 (last allowed) pending; then Release v1.0.1.

## Next (Stage 2)
- See REPORT.md section 6 (voice). Before that: add the Claude API key and AU/AE documents (BLOCKERS.md).

## Known issues
- No Claude API key yet (Ken's choice). Claude brain tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — see BLOCKERS.md.
- 61% of library text is cited by document + page only (no certain section name), on purpose.
- The small local model (llama3.1) sometimes needs corrections; ARIA retries up to 2 times.
