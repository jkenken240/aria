# ARIA Stage 1 — Progress

## Done (Stage 1 complete, version 1.0.3)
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

## Next (Stage 2)
- See REPORT.md section 6 (voice). Before that: add the Claude API key and AU/AE documents (BLOCKERS.md).

## Known issues
- No Claude API key yet (Ken's choice). Claude brain tested with a fake model only.
- AU and AE have no documents in the library (downloads blocked) — see BLOCKERS.md.
- 56% of library text (counted in characters) is cited by document + page only, on purpose. The audit script
  prints the share of text parts (48%); the share of text is the number used in the reports.
- Open reviewer SHOULD FIX (v1.0.3 round 3, not wrong section numbers): some titles are cut where the PDF line ends
  (OSHA p652 "5.4 National Institute of Occupational", NBC "Section 9.13 Dampproofing, Waterproofing and Soil") or
  have split words from the PDF ("CIVIL ENGINEER S"); NBC "Section N.N" labels have no "(Division X)" name; BP 220
  p27 "9.2 Fire Protection" is a table row (already in v1.0.2).
- The PD 1096 file's copy of the Decree (p358-413) has no printed law title, so it is cited by page only.
- Some real headings are not used as labels (e.g. NBCP SECTION 101; numbering restarts per Rule), so
  those parts are cited by page only. Not wrong, but less precise (reviewer SHOULD FIX, open).
- 4 harmless ResourceWarnings (unclosed sqlite connections) in the test run.
- The small local model (llama3.1) sometimes needs corrections; ARIA retries up to 2 times.
