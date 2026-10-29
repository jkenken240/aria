# ARIA — Stage 1 Build Plan

Stage 1 goal: a working desktop app where Ken can chat with ARIA, run civil engineering quantity takeoffs and cost estimates for six countries, and export an Excel report. Voice, alerts, and PC control come in later stages. Do not build them now, but keep the design ready for them (see section 9).

Follow `CLAUDE.md` at all times.

---

## 1. Architecture

```
E:\ARIA
├── app/            Electron desktop app (UI: chat panel + calculator panel + project panel)
├── engine/         Python calculation engine (FastAPI on localhost, all math lives here)
│   ├── calcs/      concrete, earthworks, trench, pavement, rebar, formwork, units, estimate
│   ├── codes/      jurisdiction profiles + knowledge base search
│   └── tests/
├── brain/          LLM layer: tool calling, prompts, Claude API + Ollama fallback
├── knowledge/      downloaded public code documents (gitignored) + sources.json
├── data/           SQLite database (projects, unit prices, estimates)
├── sample_data/    sample unit prices, cross-sections, sample project
├── test_cases/     golden tests (truth)
├── reports/        generated Excel reports
└── docs/           README assets, screenshots, demo script
```

- Desktop: Electron + Node.js.
- Engine: Python 3.11+, FastAPI on localhost, `decimal` for money, `openpyxl` for Excel, `ezdxf` for DXF.
- Packaging: engine bundled with PyInstaller as a sidecar exe; app built with electron-builder (NSIS installer).
- Database: SQLite.
- Knowledge search: SQLite FTS5 full-text search (simple and reliable). Embeddings are optional, only if FTS5 is not good enough.

## 2. AI brain

- Main: Claude API. Model set in `.env` (`ARIA_MODEL`, default `claude-sonnet-5-5`).
- Fallback: Ollama (local, offline), model set in `.env`. If no API key or no internet, switch to Ollama automatically and show which brain is active.
- The brain uses tool calling. Every number comes from an engine tool. The brain explains results in plain English.
- System prompt must include the CLAUDE.md engineering rules (no invented clauses, ask for country, show formulas, disclaimer).

## 3. Calculation tools (Stage 1)

1. Concrete volume: slab, footing, column, beam, wall; quantity; waste %.
2. Earthworks: average end area method and prismoidal method; cut, fill, net.
3. Trench: excavation, pipe displacement, backfill (bedding optional).
4. Road pavement: concrete or asphalt layer volume, base course volume, area.
5. Curb and gutter: linear length (one or both sides).
6. Rebar weight: by diameter, count, length; formula d²/162 kg/m (d in mm). Imperial bar sizes (#3–#11) for US/CA with standard weights.
7. Formwork area: soffit + edges/sides.
8. Unit conversion: metric ↔ imperial (m, ft, m², ft², m³, ft³, yd³, kg, lb).
9. Cost estimate: quantities × unit prices, contingency %, tax % by country (editable), with line-by-line rounding.

Input: typed in chat, entered in calculator forms, or loaded from CSV (cross-sections, item lists). DXF reading: basic only in Stage 1 (read lines/polylines/points by layer, list them, compute lengths and closed areas).

## 4. Country support (PH, AU, CA, US, AE, IT)

Create a jurisdiction profile for each country in `engine/codes/profiles/<code>.json`:
- default units, currency, default tax name and rate (editable, labeled sample), rebar size system, date format
- list of key **free, public** references (name, issuer, URL, what it covers, free: yes/no verified)

Starting list to verify (download only if free and public; skip paid standards and list them as "paid, not included"):
- PH: National Building Code (PD 1096) + IRR; PD 957 + IRR; BP 220 + IRR; DPWH Standard Specifications (Blue Book); DPWH Design Guidelines, Criteria and Standards; DOLE OSH Standards.
- AU: National Construction Code (ABCB); free Austroads guides; state road authority specifications (e.g., Transport for NSW). Australian Standards (AS) are paid — exclude.
- CA: National Building Code of Canada (NRC); Ontario Provincial Standards (OPSS/OPSD). CSA standards are paid — exclude.
- US: FHWA publications; state DOT standard specifications (e.g., Caltrans, TxDOT); OSHA 29 CFR 1926. ICC codes are read-only online — store links only. ACI/AASHTO are paid — exclude.
- AE: Dubai Building Code; Dubai RTA and Abu Dhabi road design manuals where free.
- IT: NTC 2018 (DM 17/01/2018) and Circolare n. 7/2019. Documents are in Italian; ARIA answers in English and cites the Italian section. Eurocodes (UNI EN) are paid — exclude.

Download what you can into `knowledge/<country>/`, index it with FTS5, record every source in `knowledge/sources.json`. Failed or blocked downloads go in `BLOCKERS.md` with the URL, so Ken can download them by hand. Also add a "Add document" button so Ken can drop in PDFs later.

ARIA behavior:
- User says the country (or picks it in the app). The active country is always shown in the UI.
- Code question with no country → ARIA asks which country.
- Answer cites document + section from the library. Not found → "Not in my library for <country>."

## 5. App features

- Chat panel (main screen): talk to ARIA, results show as cards with formula, inputs, output, units.
- Calculator panel: forms for each tool, for users who prefer forms.
- Project panel: create/save/open projects; each project stores country, units, items, estimates.
- Unit price editor: per country, loaded from `sample_data/unit_prices_sample.csv`, editable.
- Excel export: sheets "Summary", "Inputs", "Calculations" (with formulas shown), "Estimate", "Notes & Disclaimer".
- Settings: API key status, active brain (Claude/Ollama), default country, default units.
- Disclaimer on startup and in every report.
- Clean, professional look. Light and dark mode.

## 6. Testing (see CLAUDE.md section 9)

- All golden tests in `test_cases/golden_tests.json` pass exactly.
- pytest coverage for engine ≥ 90%.
- Mocked-LLM tests for tool routing, including the behavior tests in the golden file.
- Playwright end-to-end tests on the Electron app.
- Installer test.

## 7. Portfolio kit

- `README.md`: what ARIA is, features, screenshots, how to install, tech stack, disclaimer. Plain English.
- `docs/screenshots/`: real screenshots from the Playwright runs.
- `docs/DEMO_SCRIPT.md`: a 2–3 minute demo video script Ken can record (what to click, what to say).
- `docs/CV_LINES.md`: 3–4 honest CV/portfolio bullet points about ARIA (Ken designed the architecture; built with AI coding tools; key features; test results).
- Installer `.exe` uploaded to a GitHub Release (private repo).

## 8. Definition of Done (Stage 1)

Stage 1 is done when ALL of these are true:
- [ ] App installs from the .exe and opens on Windows.
- [ ] Chat works with Claude API, and falls back to Ollama (or shows a clear message if Ollama is not installed).
- [ ] All 9 calculation tools work from chat and from forms.
- [ ] All golden tests pass. Engine coverage ≥ 90%.
- [ ] All 6 country profiles exist; knowledge base indexed with whatever free documents were downloadable; sources listed.
- [ ] Excel report exports correctly with formulas shown and disclaimer.
- [ ] Projects save and reopen.
- [ ] Playwright end-to-end tests pass.
- [ ] README, screenshots, demo script, CV lines done.
- [ ] Code pushed to private GitHub repo `jkenken240/aria`; installer in a Release.
- [ ] `REPORT.md` written (see below).

## 9. Ready for later stages (design only, do not build)

- Stage 2 voice: keep the chat input as a single function so voice can call it later.
- Stage 3 memory/alerts: database already stores projects; leave a place for schedules.
- Stage 4 PC control: keep tools as a plugin list so new tools can be added.

## 10. Final report

When done (or when stopped by limits), write `REPORT.md` in plain English:
- what works, with screenshots
- test results summary
- what does not work yet and why
- blockers Ken must handle (e.g., manual downloads)
- decisions made
- suggested Stage 2 plan

Ken will paste `REPORT.md` into Claude chat for review.
