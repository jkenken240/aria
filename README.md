# ARIA — Analysis, Review & Engineering Intelligence Assistant

ARIA is a desktop assistant for civil engineers. You can chat with it or use simple forms to do quantity
takeoffs, cost estimates and code look-ups for six countries: Philippines (PH), Australia (AU), Canada (CA),
United States (US), United Arab Emirates (AE) and Italy (IT).

> ⚠ **ARIA is an engineering assistant. All results must be checked and approved by a licensed engineer.**

![Chat with a calculation](docs/screenshots/02-chat-calculation.png)

## What ARIA does

- **Chat.** Ask in plain English, for example: "Compute concrete for a 6 x 4 m slab, 150 mm thick, add 5% waste."
  ARIA picks the right calculation and shows a result card with the formula, inputs, results and units.
- **The AI never does the math.** Every number comes from a tested Python calculation engine. The AI only
  understands the question and explains the result. If the AI writes a number that did not come from the engine,
  ARIA marks it "unverified". Every tool call is checked, and a missed step is corrected up to 2 times.
- **9 calculation tools**, from chat or from forms:
  1. Concrete volume (slab, footing, column, beam, wall; quantity; waste %)
  2. Earthworks (average end area and prismoidal methods; cut, fill, net)
  3. Trench (excavation, pipe displacement, bedding, backfill)
  4. Road pavement (concrete or asphalt, base course, area)
  5. Curb and gutter (one or both sides)
  6. Rebar weight (d²/162 kg/m; US/CA bar sizes #3–#11 and 10M–35M)
  7. Formwork area (soffit + edges or sides)
  8. Unit conversion (m, ft, m², ft², m³, ft³, yd³, kg, lb and more)
  9. Cost estimate (quantity × unit price, contingency, tax; each money line rounded, then summed)
- **Metric and imperial.** Metric by default. Switch to imperial and ARIA works in feet, inches, ft³ and yd³
  from start to finish. If a quantity unit is different from the price unit, ARIA converts it and shows the
  conversion on the estimate line.
- **Code questions with sources.** ARIA answers code questions only from documents in its library and cites the
  document, section and page. If the answer is not there it says "Not in my library for <country>."
  If no country is set, it asks which country first.
- **Projects.** Save calculations in a project, make an estimate, and open it again later.
- **Excel report** with five sheets: Summary, Inputs, Calculations (formulas shown), Estimate (live Excel
  formulas next to ARIA's own values) and Notes & Disclaimer.
- **DXF and CSV.** Reads a DXF drawing (lengths per layer, closed areas such as lots, points). Loads
  cross-sections and item lists from CSV files.
- **Unit price editor** per country. All sample prices are fictional: **SAMPLE — not market rates**.
- **Two AI brains.** Claude (online) is the main brain. If there is no API key or no internet, ARIA uses
  Ollama (offline, on your PC). The active brain is always shown at the top. Without any brain, the forms still work.
- **Whole-house estimate (new in 1.1.0).** Give a few facts ("Estimate a 7x7 m bungalow, 3 m height, premium,
  fully furnished, PH") or use the **House estimate** page. ARIA fills in the typical values for that country,
  shows them (labeled "TYPICAL — confirm with your engineer") and waits. After you click **Use these assumptions**
  she prices the house: full scope from permits to turnover, materials and labor, crew-days and a rough schedule,
  markups and tax, furniture, permits and professional fees, benchmark checks, code checks (PASS / FAIL / NOT
  CHECKED, only from the library) and a 10-sheet Excel BOQ with live formulas.
  - **Six ways of building:** RC frame + CHB (PH), RC + block (AE), RC + clay block (IT), wood frame (US, CA),
    framed brick veneer on a raft slab (AU). You can switch the system.
  - **1-storey and 2-storey houses** (levels 1 and 2 of 6). A level that is not proven yet is allowed, with a warning
    in the app and on the Excel Summary. The app shows "Experience level: 2 of 6".
  - **Typing mistakes are stopped** (for example a 40 m footing). Edits in chat work too: "make it 3 bedrooms".
  - **Lessons.** Correct ARIA once ("remember: footing 1.5 m because the soil is soft") and she uses it next time
    for the same country and house type. Lessons can be switched off in Settings.
  - **Benchmarks.** You can import your own past BOQ data (names are removed) to tune the ratio checks.
  - **First run:** the installed app has an empty library. Click **Import library** to load the documents from
    `E:\ARIA\knowledge`. Settings shows the document count per country.
- Light and dark mode.

| Calculator forms | Project estimate | Code question |
|---|---|---|
| ![](docs/screenshots/05-calculator-form.png) | ![](docs/screenshots/08-project-estimate.png) | ![](docs/screenshots/03-chat-code-citation.png) |

| House assumptions | House estimate | House estimate in chat |
|---|---|---|
| ![](docs/screenshots/13-house-assumptions.png) | ![](docs/screenshots/14-house-estimate.png) | ![](docs/screenshots/15-chat-house-estimate.png) |

More screenshots are in [docs/screenshots](docs/screenshots).

## How to install

1. Open the [latest release](https://github.com/jkenken240/aria/releases/latest) of this repository.
   Under **Assets**, download the file whose name starts with **ARIA-Setup** and ends with **.exe**.
   Older versions are on the [Releases page](https://github.com/jkenken240/aria/releases).
2. Run it. Windows may show "Windows protected your PC" because the installer is not signed.
   Click **More info → Run anyway**.
3. Choose a folder and finish. Open **ARIA** from the Start menu or the desktop.
4. Read the disclaimer and click **I understand**.

### Optional: the AI brain

- **Claude (best):** go to **Settings**, paste your Anthropic API key, click **Save key**.
- **Ollama (offline, free):** install Ollama from ollama.com, then run `ollama pull llama3.1` once.
  ARIA finds it by itself.

### Optional: the code library

Code documents are not inside the installer (copyright). To add them:
- **Library → Add document**: pick a country and a PDF.
- **Library → Import folder**: pick a folder that has sub-folders `ph`, `au`, `ca`, `us`, `ae`, `it`
  (for example `E:\ARIA\knowledge` on the build PC).

The list of free public documents and where to get them is in `knowledge/sources.json` and `BLOCKERS.md`.

## Tech stack

- Desktop: Electron (Node.js), plain HTML/CSS/JavaScript
- Engine: Python 3, FastAPI on localhost, `decimal` for money, openpyxl (Excel), ezdxf (DXF), pypdf
- Database: SQLite; code library search: SQLite FTS5 full-text search
- AI: Claude API (main) with tool calling; Ollama (local fallback)
- Tests: pytest (engine, brain with a fake LLM), Playwright (desktop app), installer test
- Packaging: PyInstaller (engine) + electron-builder (Windows installer)

## For developers

```
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m pytest                 # engine + brain tests
cd app && npm install && npx electron .         # run the app
npx playwright test                             # end-to-end tests
```

Build: `.venv\Scripts\python -m PyInstaller aria-engine.spec --distpath engine/dist --workpath engine/build`,
then `cd app && npx electron-builder --win nsis`.

Download the free code documents: `.venv\Scripts\python -m engine.codes.fetch`, then index them:
`.venv\Scripts\python -m engine.kb`.

## Disclaimer

ARIA is an engineering assistant. All results must be checked and approved by a licensed engineer.
Sample prices are fictional (SAMPLE — not market rates). Tax rates are sample defaults and must be confirmed.
