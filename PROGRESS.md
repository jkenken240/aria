# ARIA Stage 1 — Progress

> **STAGE 1 IS FROZEN (version 1.0.4, 30 October 2026).** Do not change Stage 1 code or the released behaviour
> unless Ken asks. New work starts as Stage 2 (see "Next").

## Done (Stage 1 complete and frozen, version 1.0.4)
- v1.0.0: engine (9 tools), library with citations, brain (Claude + Ollama), desktop app, tests, installer, docs.
- v1.0.1: citation fix (strict heading rules; document + page when unsure; 0 suspicious names in the full library);
  brain reliability (every tool call validated, the same arguments run; up to 2 corrected retries; clear message on
  failure). 372 Python tests (97%), 15/15 Playwright, live Ollama 9/9, installer test pass.
  Reviewer rounds 1-3 on v1.0.1 done; round-3 items fixed and checked by tests + audit (0 failing labels).
  Release v1.0.1 published.
- v1.0.2: final independent review of the round-3 citation fixes: 3 MUST FIX (Circolare font-code headings,
  Caltrans section lines/page headers, weak audit) fixed. Wider audit: v1.0.1 library 1,222 failing labels,
  v1.0.2 library 0. Old libraries rebuild by themselves at start-up. 381 Python tests (97%), 15/15 Playwright
  (live Ollama test needed a 3rd try), installer test pass. Page-only share of text: 57.9% (v1.0.1) -> 58.3%.
- v1.0.3: citation coverage. Numbering restarts (IRR + bundled laws named "(RA 544)" etc.; NBC Divisions named per
  page), RULE + next-line title, ARTICLE, NBC titles with commas; new safety rules and audit checks. Reviewer 3
  rounds (round 3: no MUST FIX). Audit 0 failing (21,856 parts, 8,879 labels). Page-only share of TEXT:
  58.3% -> 56.2%. 394 Python tests (97%), 15/15 Playwright, installer test pass. LABEL_VERSION 6.
- v1.0.4 (final Stage 1 clean-up): engine start-up with long first-start wait, automatic retry (3 tries) and a
  "Starting ARIA engine..." screen with "Try again"; BP 220 p27 table-row label fixed + audit check; split words
  joined and cut titles completed (safely); Caltrans list items no longer labels. Reviewer 2 rounds (round 2: no
  MUST FIX). Audit 0 of 8,867 labels failing; page-only share of text 56.2%. 407 Python tests (96%),
  17/17 Playwright, fresh install + first start 5/5. LABEL_VERSION 9. Release v1.0.4 published. Stage 1 frozen.

## Next (Stage 2)
- See REPORT.md section 6 (voice). Before that: add the Claude API key and AU/AE documents (BLOCKERS.md).

## Known issues
- No Claude API key yet (Ken's choice). Claude brain tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — see BLOCKERS.md.
- 56% of library text (counted in characters) is cited by document + page only, on purpose. The audit script
  prints the share of text parts (48%); the share of text is the number used in the reports.
- A few section titles are still cut where the PDF line ends (BP 220 Sec 20 "... Other Pertinent", RA 9266
  SEC. 39 "... Temporary/Special"). The section number is right. NBC "Section N.N" labels have no "(Division X)"
  name. (Split words, most cut titles and the BP 220 p27 table row were fixed in v1.0.4.)
- The engine health check does not prove that the program answering is ARIA (low risk: the port is free when
  ARIA picks it). If ARIA is closed while the engine is ready, the engine is stopped through /shutdown.
- The build PC's C: drive was almost full. Caches moved to E:\ARIA\.cache, Ollama models are in E:\Ollama\models;
  C: free space went from about 2.4 GB to 6.4 GB (checked 30 Oct 2026). Builds put temporary files on E:.
- The PD 1096 file's copy of the Decree (p358-413) has no printed law title, so it is cited by page only.
- Some real headings are not used as labels (e.g. NBCP SECTION 101; numbering restarts per Rule), so
  those parts are cited by page only. Not wrong, but less precise (reviewer SHOULD FIX, open).
- 4 harmless ResourceWarnings (unclosed sqlite connections) in the test run.
- The small local model (llama3.1) sometimes needs corrections; ARIA retries up to 2 times.
- README install steps now link to the latest GitHub release (no version number), so they need no edit for new versions.
