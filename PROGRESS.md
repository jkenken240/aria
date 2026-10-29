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

## RESUME HERE (stopped by usage limit, v1.0.1 NOT yet released)
- Review round 3 (last allowed) items being fixed in engine/kb.py + engine/kb_audit.py:
  Circolare "/g3" and "CC" headings normalised; any heading-shaped line ends a label; blank-line-before-heading
  bug fixed; tiny header-only parts skipped; safe small-caps join; new independent span check in kb_audit.
- Next steps: 1) run pytest; 2) rebuild index (rm data/knowledge.db; python -m engine.kb), run
  scripts/citation_audit.py and fix until 0 failing (or log leftovers in BLOCKERS.md); 3) reword REPORT.md
  lines 9-11 (no "only when sure" / "0 doubtful" claim) and update counts in REPORT/TEST_REPORT;
  4) rebuild engine + installer, installer test; 5) commit, push, gh release create v1.0.1.
  No more reviewer rounds allowed for this milestone (3 used): record that the last fixes were verified by
  tests + audit only.
