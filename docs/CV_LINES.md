# ARIA — CV / Portfolio Lines

Use 3–4 of these. They are honest: Ken designed and directed the project; the code was written with AI coding tools.

- Designed the architecture and requirements of **ARIA**, a desktop engineering assistant (Electron + Python
  engine + Claude/Ollama AI) for civil quantity takeoffs, cost estimates and code look-ups across six countries
  (PH, AU, CA, US, UAE, IT); built with AI coding tools (Claude Code) under my specification and review.
- Set the rule that **the AI never does the math**: all quantities come from a tested calculation engine
  (9 tools, metric and imperial, decimal money with half-up rounding); the AI only routes requests and explains
  results, and any number not from the engine is flagged as unverified.
- Defined the acceptance tests: 14 golden calculation cases and 6 bad-input cases that must pass exactly;
  final build passes 372 automated engine/brain tests (97% code coverage), 15 desktop end-to-end tests and an
  install/uninstall test.
- Specified code answers that cite only real sources: an indexed library of free public codes (e.g. PD 957,
  BP 220, NBC Canada 2020, OSHA 1926, NTC 2018) that cites document + section, or answers
  "Not in my library" — no invented clauses.
- Delivered Excel reports (Summary, Inputs, Calculations with formulas, Estimate with live formulas,
  Disclaimer), DXF reading (lengths, lot areas), project saving, and a Windows installer.
- Version 1.1.0: specified an **experience layer** so ARIA estimates a whole house like a site engineer: an editable
  playbook (data, not AI) for six countries, assumptions shown before pricing, materials + labor + schedule, benchmark
  ratio checks, a lessons log that learns from corrections, and gated experience levels (1-storey and 2-storey
  houses proven in all six countries by hand-checked golden tests).
