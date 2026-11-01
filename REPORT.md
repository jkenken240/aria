# ARIA — Report (version 1.1.0 first; older report below)

## Version 1.1.0 — Stage 1 Final

**ARIA now estimates a whole house like a site engineer.** You give a few facts, she fills in the typical values,
shows them, and prices only after you say "Use these assumptions".

What is new:
- **House estimate** (page and chat) for **1-storey and 2-storey houses** in all six countries, each with its own
  way of building (RC + CHB in PH, wood frame in US/CA, brick veneer in AU, and so on).
- **Full scope** from permits to turnover; **materials and labor** separately, crew-days, a rough schedule,
  markups and tax, furniture, permits and professional fees. Excel BOQ with 10 sheets and live formulas.
- **Experience layer:** she does not ask for what you already gave, does not show raw JSON, and warns about
  risks. Benchmark checks warn when a ratio looks wrong. A **lessons log** keeps your corrections and uses them next time.
- **Code checks** show PASS / FAIL / NOT CHECKED with a citation, only from the library. AU, AE, IT and US have no
  house rules in the library, so those checks say "Not in my library".
- **Experience level: 2 of 6** is shown in the app. Levels 3–6 (duplex, small commercial, subdivision road and
  drainage, mid-rise) come later.
- **Library:** the installed app starts empty, so there is a first-run **Import library** step and a document count per country.

Tests: 630 Python tests, 22 app tests and the installer test all pass (see TEST_REPORT.md).

**Model choice.** This PC has an RTX 2060 (6 GB) and 16 GB RAM. llama3.1 8B stays the local model: in the live
check it made up fewer values than qwen3.5 4B and was faster. A model of about 14B would not fit in 6 GB of video
memory. The AI only reads the request and writes a short note; every number comes from the tested engine.

**What you must know:**
- All prices, rates and ranges are SAMPLE / TYPICAL values made for this project, not market rates.
- Member sizes are typical, not designed. A licensed engineer must check everything.
- Your old ARIA 1.0.4 (all users, `E:\Apps\ARIA`) needs administrator rights to be replaced. The installer was tested with a test copy that has another app ID (see TEST_REPORT.md).
- If you give only an area ("40 m2 house"), ARIA assumes a square footprint, says so, and you can change the length and width.
- No Claude API key yet, so the Claude path is tested with a fake AI only.


**Status: Stage 1 is done.** ARIA installs on Windows, chats, runs all 9 calculations from chat and from forms,
saves projects, makes estimates and exports Excel reports. Every Definition of Done item is met except one part:
"Chat works with Claude API" was not tested live (no API key yet, your choice). The Ollama fallback was tested live
(9/9), and the "no brain available" message works.

**Version 1.0.4** is the final Stage 1 clean-up. Stage 1 is now **frozen**: no more changes until you start Stage 2.
- **First start after install.** ARIA now waits longer on the first start, shows "Starting ARIA engine…" with
  what is happening, and starts the engine again by itself if it stops or does not answer (up to 3 tries). After 3
  failed tries it shows a **Try again** button. Tested: a fresh install and first start 5 times, all passed.
- **BP 220 page 27 "9.2 Fire Protection"** is no longer used as a section name (it was a table row). The library
  check now has a test that finds this kind of mistake.
- **Tidier section names:** words split by the PDF are joined ("CIVIL ENGINEERS"), and titles cut at the end of a
  line are completed ("… Safety and Health (NIOSH)"). A few titles are still cut; the section number is right.

**Version 1.0.3** gave more citations a section name, safely. ARIA now reads the Philippine IRR "SECTION 101" and
"RULE I" styles, "ARTICLE I" headings, and NBC Divisions A, B and C. Laws that are bundled inside one PDF are named
in the citation, for example "(RA 544)". When ARIA cannot tell which law a part belongs to, it shows document + page.
Share of library text cited by page only: **58.3 % → 56.2 %** (PD 957: 73 % → 49 %; PD 1096: 85 % → 79 %;
NBC: 71 % → 67 %). The library check still finds **0** doubtful section names.

**Version 1.0.2** came from one more independent review of the citation fixes. It found three ways a wrong
section name could still appear (Italian headings stored as font codes, Caltrans section lines, and page headers),
and it found that the library check was too weak. All are fixed. With the new, stronger check, the v1.0.1 library
had 1,222 doubtful section names (nearly all in Caltrans); the v1.0.2 library has 0. When you start 1.0.2, it
rebuilds your library by itself.

**Version 1.0.1** fixed the two Stage 1 issues you asked for:
1. **Citations are much stricter.** Table rows, cross-references, page headers, misread numbers and headings
   printed in unusual ways are no longer used as section names. When ARIA is not sure, the citation shows only the
   document and the page. Automatic checks of the whole library pass, but they cannot prove that every section
   name is right, so open the cited page before you rely on it (details in TEST_REPORT.md).
2. **The brain is more reliable.** Every tool call is checked before it runs. If the AI misses a step
   (no tool used, wrong tool input, numbers not from the engine, or a section not in the library), ARIA
   asks it to correct itself, up to 2 times. If it still fails, ARIA shows a clear message and no unchecked numbers.

> ⚠ ARIA is an engineering assistant. All results must be checked and approved by a licensed engineer.

## 1. What works

| Feature | Status |
|---|---|
| Windows installer (`ARIA-Setup-1.0.4.exe`, GitHub Release v1.0.4) | Works. Tested: install, open, calculate, uninstall. |
| Chat with the AI brain | Works with Ollama (offline, llama3.1). Claude is built in and tested with a fake AI; add your key to use it. If no brain is available, ARIA says so clearly and the forms still work. |
| 9 calculation tools, from chat and from forms | All work. All golden answers match exactly. |
| The AI never does the math | Every number comes from the engine. Every tool call is checked first. A missed step is corrected up to 2 times; otherwise ARIA shows a clear message. Numbers not from the engine are marked "unverified". |
| Formula, inputs, outputs, units, rounding on every result | Yes, on every result card and in Excel. |
| Metric and imperial | Yes. Imperial projects work in ft, in, ft³, yd³ from start to finish. Different price units are converted and the conversion is shown on the estimate line. |
| 6 country profiles (PH, AU, CA, US, AE, IT) | Done: currency, units, sample tax, bar sizes, date format, public documents list. |
| Code questions | Answers only from the library, with document + section + page (document + page when the section is not certain). Otherwise "Not in my library for <country>." Asks for the country when it is not set. |
| Code library | 8 free documents downloaded and indexed: PH 3 (PD 1096 IRR, PD 957 IRR, BP 220 IRR), CA 1 (NBC 2020), US 2 (OSHA 1926, Caltrans 2024), IT 2 (NTC 2018, Circolare 7/2019). "Add document" and "Import folder" buttons. |
| Projects | Save, reopen (tested after a restart), estimate, export. |
| Excel report | 5 sheets: Summary, Inputs, Calculations (formulas), Estimate (live Excel formulas + ARIA values), Notes & Disclaimer. |
| Unit price editor | Per country, SAMPLE prices, edit/add/delete/reset. |
| DXF and CSV | Reads the sample DXF: 6 lots × 150.000 m² = 900.000 m², lengths per layer, 8 stake-out points. Loads cross-sections and item lists from CSV. |
| Settings, light/dark mode, disclaimer | Done. Disclaimer on startup, on every page, in every report. |

Screenshots: see `docs/screenshots/` (for example `02-chat-calculation.png`, `03-chat-code-citation.png`,
`08-project-estimate.png`, `12-dark-mode.png`).

## 2. Test results

- Golden tests: **20 / 20** pass.
- Python tests: **407** pass, 0 fail. Code coverage **97 %** (goal 90 %).
- Desktop end-to-end tests: **17 / 17** pass.
- Fresh install + first start: **5 / 5** pass.
- Live chat with the Ollama brain, one message per tool: **9 / 9** pass.
- Installer test: pass.

Details: `TEST_REPORT.md`.

## 3. What does not work yet, and why

1. **Claude was not tested live.** There is no API key. Add it in Settings → Claude API key. ARIA then uses
   Claude first and Ollama if Claude fails.
2. **No documents for Australia (AU) and the UAE (AE).** Their websites block automatic download or need a login.
   ARIA answers "Not in my library for AU/AE" until you add the PDFs.
3. **Most citations show only document + page.** This is on purpose: when ARIA is not sure of the section
   name (56 % of library text in v1.0.3, counted in characters of text), it does not guess one. The app says "section not sure — check the page".
   Automatic checks cannot prove every section name is right, so always open the cited page before you rely on it.
   Some section titles are shown as printed in the PDF (for example spaced capitals "C OPRIFERRO") or cut where the
   PDF line ends; the number and page are right.
4. **The local AI (llama3.1) is small.** It sometimes misses a tool call. ARIA now catches this and asks it to
   correct itself (in the last live check, 2 of 9 tools needed a correction and then passed). If it still fails,
   you get a clear message, never an unchecked number. Claude should need fewer corrections.
5. **Installer is not signed.** Windows shows a warning on first install ("More info → Run anyway").
6. **DXF reading is basic:** lines, polylines, arcs, circles and points. Blocks, splines and 3D are not measured.

## 4. Blockers you must handle

See `BLOCKERS.md`. In short:
- Download the AU and AE documents (and the DPWH Blue Book, DGCS and DOLE OSH Standards for PH) by hand and add
  them with **Library → Add document**. The links are in `BLOCKERS.md`.
- Add your Claude API key in **Settings**, and set a monthly spending limit in the Anthropic Console.

## 5. Main decisions

Full list in `DECISIONS.md`. The important ones:
- The AI brain runs inside the Python engine, so all tools and rules live in one place.
- Every size must have a unit ("6 m", "150 mm"); a number without a unit is refused.
- Unknown input names are refused, so a typo never gives a silent wrong answer.
- Code questions are found by rules, not by the AI: ARIA searches the library first, or asks for the country.
- Weak library matches are refused (at least 75 % of the question words must match).
- The local engine is locked with a secret that changes at every start, so web pages cannot use it.
- Money uses exact decimals; each line is rounded, then summed.
- Code documents are never in Git or in the installer (copyright); only their links are stored.

## 6. Suggested Stage 2 plan (voice)

1. **Voice input:** push-to-talk button. Speech to text (Whisper, local) feeds the same chat function ARIA uses now.
2. **Voice output:** read the short answer aloud (local text-to-speech); numbers are read from the result card,
   never made up.
3. **Wake word (optional):** "ARIA" to start listening; easy on/off in Settings.
4. **Hands-free confirmations:** "Add to project?" — "Yes".
5. **Tests:** recorded voice samples → expected tool calls, the same golden values.
6. Before Stage 2: add the Claude key and the AU/AE documents, and let an engineer test Stage 1 on a real (fictional) job.

Later stages (already prepared in the design): Stage 3 reminders (the database already has a schedules table),
Stage 4 PC control (tools are a plug-in list).
