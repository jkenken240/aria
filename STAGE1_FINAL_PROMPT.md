# ARIA — Stage 1 Final: Senior Engineer Level in all six countries (estimate and takeoff from preparation to turnover)

Stage 1 is UNFROZEN for this work. Ken's rule: ARIA cannot move to Stage 2 until she estimates and takes off like an experienced engineer. This document is part of Stage 1, not Stage 2. Follow CLAUDE.md at all times (E: drive only, questions only at the start, anti-stuck rules, reviewer after each milestone, engine does all math, no invented code clauses).

Goal: Ken enters a few facts about a house. ARIA fills in typical assumptions, shows them for Ken to edit, computes a full Bill of Quantities (BOQ), prices it, checks Philippine code rules, and exports to Excel. No image reading in this stage.

---

## 0. Experience layer (most important part)

Ken's test showed ARIA calculates well but does not think like an experienced engineer. Example: asked to estimate a 7x7 m premium house, it asked for "the length of the slab" (already given), showed raw tool JSON, and called unit_convert from m to m. Fix the behavior, not just the math. Also add the finish level clearly to every estimate (economy / standard / premium, with what each includes).

### 0.1 Senior engineer behavior rules (system prompt + tests)
- Never ask for information the user already gave. Extract every number from the message first.
- When information is missing, do what a senior engineer does: use the standard assumption, state it clearly, and continue. Ask only when a missing item would change the answer a lot AND has no standard default.
- For any project request, first build the full scope (work breakdown), then compute. Never answer a whole-house request with a single slab calculation.
- Think in the real sequence of work: permits and plans → mobilization → site prep → structure → masonry → roofing → MEPF rough-in → finishes → fixtures → furnishing → cleanup and turnover.
- Speak like a site engineer: short, sure, practical. Flag risks a senior would flag (soil not known, member sizes not designed, prices change).
- Never show raw tool calls or JSON to the user. Never show an internal error as the answer; recover or explain in plain words.
- Never call a tool that does nothing (e.g., convert m to m).

### 0.2 Engineering playbook (data, not code)
Create `engine/playbook/` as editable YAML/JSON files, labeled "TYPICAL — confirm with your engineer":
- Work breakdown templates: residential bungalow, two-storey house (template only), subdivision road, drainage line, perimeter fence.
- Typical defaults by finish level: member sizes per span, slab thickness, wall types, tile/paint specs, door and window specs, roof specs.
- Rules of thumb: rebar kg per m³ by member type, CHB pcs/m², mortar and plaster factors, concrete mix factors, waste factors.
- Labor productivity rates (e.g., m² of CHB per mason-day, m² of tiles per tile-setter-day, m³ of concrete per crew-day) and PH daily labor rates by trade (SAMPLE).
- Professional fees and permits typical % ranges (SAMPLE, editable).
The brain must read the matching template before answering a project request.

### 0.3 Materials AND labor
Like a real PH estimator, show materials and labor separately for each work item:
- Labor = quantity ÷ productivity rate × crew size × daily rate (show crew-days per trade).
- Also give a rough schedule: total crew-days per phase and estimated calendar duration. (This links to Ken's industrial engineering studies.)

### 0.4 "Experience" tests
Add behavior tests (mocked brain AND live with the strongest available brain):
- "Estimate a 7x7 m bungalow, 3 m height, premium, fully furnished, PH, include workers and professional fees" → ARIA lists assumptions, full scope from permits to turnover, materials + labor + fees, and does NOT ask for dimensions already given.
- Missing roof type → assumes gable and says so.
- No raw JSON or internal error text in any answer.

### 0.5 Brain note
The local llama3.1 (8B) is too small for senior-level reasoning. Keep it as the offline fallback, but the experience layer must be designed and tested for the Claude API. When only Ollama is available, ARIA uses the house form flow (deterministic) instead of free chat for whole-project estimates, and says why.

### 0.7 Six countries, six ways of building
An experienced engineer knows that a "standard house" is built differently in each country. Create one playbook template per country, labeled TYPICAL:
- PH: RC frame + CHB walls, metal roof on steel trusses, septic tank where no sewer.
- AE: RC frame + 200 mm concrete block walls, flat RC roof with waterproofing and insulation, heavy AC load.
- IT: seismic RC frame (NTC 2018) + clay block (laterizio) walls with thermal insulation, pitched roof with clay tiles.
- US: wood-frame (2x4/2x6 studs at 16 in o.c.), slab-on-grade or crawlspace, asphalt shingles, drywall, imperial units.
- CA: wood-frame with 2x6 exterior walls and higher insulation for cold climate, frost-depth footings or full basement, metric with imperial option.
- AU: timber or steel frame on a concrete raft/waffle slab, brick veneer, metal (e.g., pre-painted steel) or tile roof.
The user can change the construction system (e.g., RC in the US). Each country also needs: units default, currency, labor trades and SAMPLE daily/hourly rates, productivity rates, permit and professional fee ranges (SAMPLE), what "economy / standard / premium" means there, and the finish list for each tier.

### 0.8 Golden tests for every country
- `test_cases/golden_house.json` (PH) is given and must pass exactly.
- Create GH-02 to GH-06 (AU, CA, US, AE, IT) for a similar small house in each country's typical system. Each must be checked by an independent hand calculation written in the test file (not by re-running the engine). Lock quantities and money exactly.
- Experience tests in all six countries: the 7x7 m house request must give a full scope answer using that country's construction system, units, currency, tax, and code checks.

### 0.9 How ARIA gains experience (and keeps it)
Ken's rule: if ARIA flops on a 1-storey house, she cannot estimate big projects. Experience is built in four ways:

1. **Experience ladder (gated levels).** ARIA must pass each level in all six countries before the next level is allowed:
   - Level 1: 1-storey house (this stage)
   - Level 2: 2-storey house with stairs and suspended slab (this stage)
   - Level 3: duplex / row house (later)
   - Level 4: small commercial building (later)
   - Level 5: subdivision road and drainage package (later)
   - Level 6: mid-rise building (later)
   Each level has golden tests with hand-checked answer keys and experience tests. Store the level status in PROGRESS.md and show it in the app ("Experience level: 2 of 6").

2. **Benchmark ratio checks (an experienced estimator's instinct).** After every estimate, ARIA checks its own numbers against typical ratios per country and building type, and warns if a number looks wrong, like a senior engineer would:
   - cost per m² of floor area (by finish tier)
   - concrete m³ per m² of floor area
   - rebar kg per m³ of concrete (by member type)
   - CHB/block m² per m² of floor area
   - formwork m² per m³ of concrete
   - labor share of total cost (%)
   - share of each trade (structure, architectural, MEPF) in the total
   Ranges go in the playbook as editable TYPICAL values. A ratio outside its range = a visible warning with a reason, not a silent pass.

3. **Lessons log (learning from corrections).** When Ken or an engineer corrects an estimate (a quantity, a rate, an assumption, a missing item), ARIA saves it in `data/lessons` with the reason, and applies it next time for the same country and building type. Show "Applied lesson: ..." in the answer. Lessons are editable and can be turned off.

4. **Real project benchmarks (optional import).** Ken can import past BOQs or cost data (Excel/CSV, with names removed). ARIA uses them to tune its ratio ranges and rates for that country. Never upload these files to GitHub.

Stage 1 Final is done only when Levels 1 and 2 pass in all six countries, the ratio checks catch planted mistakes (add tests where one quantity is wrong by 10x or a scope item is missing), and the lessons log works end to end.

### 0.6 Library check
The installed app showed "0 documents indexed for PH". Find out why (documents are gitignored and not bundled, so the installed app starts empty). Add a first-run "Import library" step that points to E:\ARIA\knowledge and imports all downloaded documents for all six countries, and show the document count per country in Settings.

## 1. House estimate inputs (form + chat)

- Building type: single-storey bungalow (v1). Design so two-storey can be added later.
- Floor length and width (m), floor-to-ceiling height (m)
- Rooms: number of bedrooms, toilet and baths, kitchen type (open/closed)
- Roof: gable or hip, slope (degrees), overhang (m), roofing type
- Finish level: economy / standard / premium
- Furnished: none / basic / full
- Sewer available: yes/no (no = septic tank)
- Country: PH, AU, CA, US, AE, IT (all six are required in Stage 1 Final)

Chat example: "Estimate a 7x7 m bungalow, 3 m height, 2 bedrooms, 1 T&B, gable roof, premium finish, fully furnished, PH."

## 2. Assumptions (shown and editable BEFORE pricing)

ARIA generates typical assumptions and shows them as an editable list. Every assumption is labeled "TYPICAL — confirm with your engineer". Pricing only runs after the user clicks "Use these assumptions" (or says so in chat).

- Column grid: max spacing about 3.5–4.0 m, columns at all grid intersections
- Typical member sizes by finish level and span (footing, column, tie beam, roof beam), labeled "not designed"
- Slab-on-grade thickness, gravel bedding
- Exterior walls 150 mm CHB, interior walls 100 mm CHB
- Interior wall length from room layout (simple rule, editable)
- Door and window schedule (count and sizes). Window area must be at least 10% of floor area.
- Toilet and bath size, wall tile height
- Roof area = (length + 2×overhang) × (width + 2×overhang) / cos(slope) for gable
- Ceiling = roof plan area (interior ceiling + eaves soffit)

## 3. Quantities (engine, tested)

- Concrete per member, slab, lintels/stiffeners, septic tank
- Rebar estimate (kg per m³ factor per member type, editable)
- Formwork areas
- CHB area (net of openings) and CHB pieces (12.5 pcs/m², editable)
- Plaster (both faces), floor tiles, wall tiles, paint (walls + ceiling)
- Roof sheets area, trusses/purlins (by roof area), ceiling area
- Doors, windows, electrical, plumbing, kitchen (lot items from the finish tier)

### Material breakdown (optional view)
Typical PH estimating factors, editable and labeled "typical":
- Concrete Class A per m³: 9.0 bags cement, 0.50 m³ sand, 1.0 m³ gravel
- CHB: 12.5 pcs/m²
- Show cement bags, sand, gravel, CHB pieces, rebar kg in a Materials sheet.

## 4. Pricing

- Three SAMPLE price lists (economy / standard / premium) PER COUNTRY in `sample_data/house_prices_<country>_sample.csv` (six countries × three tiers), all-in rates (materials + labor), labeled "SAMPLE — not market rates". Use the premium rates in `test_cases/golden_house.json` as the PH premium list.
- Markups (editable, per country defaults): general requirements, contractor overhead and profit, contingency, and the country's tax (PH VAT 12%, AU GST 10%, CA GST/HST by province, US sales tax by state (default 0), AE VAT 5%, IT IVA). The PH golden test uses 5% / 12% / 10% / 12%. Apply in that order, rounding each money line to 2 decimals.
- Furniture package by tier (lot items, editable).
- Permits and professional fees as a separate editable line.
- Sanity check: show cost per m² and compare to a reference band per tier (editable). If outside the band, show a warning, not an error.

## 5. Code checks per country (from the library only)

Check and show PASS / FAIL / NOT CHECKED, each with a citation from the knowledge base (document + section or page). If the rule is not found in the library, show NOT CHECKED with "Not in my library for <country>". The rule list below is the PH example; build the matching list for each country from its own library (e.g., NCC for AU, NBC for CA, IRC-style rules only if a free source is in the library for US, Dubai Building Code for AE, NTC 2018 for IT). Never invent a rule.
- Minimum habitable room area and least dimension
- Minimum toilet and bath area
- Minimum ceiling height
- Window area at least 10% of floor area
- Septic tank required when no sewer (plumbing rules, if in library)
Always add: "Member sizes are typical, not designed. A licensed civil engineer must design the structure."

## 6. Excel export (BOQ)

Sheets: Summary, Assumptions, Quantities, Materials, BOQ (priced), Markups, Code Checks, Notes & Disclaimer. Show formulas and inputs. Ken must be able to hand this to an engineer.

## 7. Tests

- All earlier Stage 1 tests still pass.
- `test_cases/golden_house.json` passes exactly (quantities and money).
- Edge cases: room too small (code FAIL), windows under 10% (FAIL), zero or negative sizes (error), unsupported country (clear message).
- Mocked-brain tests for the chat flow: request → assumptions shown → confirm → estimate.
- Playwright: fill the form, edit one assumption, confirm, export Excel, open the Excel and check key cells.

## 8. Definition of Done

- [ ] Experience layer: playbook files, senior engineer rules, materials + labor + schedule, experience tests pass
- [ ] Installed app imports the library on first run (PH document count > 0)
- [ ] House form and chat flow work, with editable assumptions shown before pricing
- [ ] Golden house tests pass exactly for all six countries (GH-01 PH given, GH-02 to GH-06 created and hand-checked)
- [ ] Country playbooks for PH, AU, CA, US, AE, IT
- [ ] Experience Levels 1 (1-storey) and 2 (2-storey) pass in all six countries
- [ ] Benchmark ratio checks catch planted mistakes (10x quantity error, missing scope item)
- [ ] Lessons log works: a correction is saved and applied on the next similar estimate
- [ ] Code checks show PASS/FAIL/NOT CHECKED with real citations only
- [ ] Excel BOQ with all sheets
- [ ] All tests pass; installer test passes
- [ ] README, screenshots, DEMO_SCRIPT and CV_LINES updated
- [ ] Release v1.1.0 published, Stage 1 marked complete again in PROGRESS.md, REPORT.md written in plain English
