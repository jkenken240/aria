# ARIA — Test Report (version 1.1.0 first; older reports below)

## Version 1.1.0 — Stage 1 Final (1 November 2026)

| Test group | Result |
|---|---|
| Python tests (engine + brain) | **630 pass, 0 fail** |
| New in this round: area-only input, price per door, per-country Level-2 words | **tests added, all pass** |
| Golden house tests GH-01 (PH, given) and GH-02 to GH-12 (all six countries, 1- and 2-storey, hand-checked) | **all pass exactly** |
| Experience tests, mocked brain, all six countries, level 1 and level 2 | **all pass** |
| Planted mistakes (10x quantity, missing scope item, typing mistakes like a 40 m footing) | **caught** |
| Lessons end to end (saved, applied next time, bad lessons refused) | **pass** |
| Desktop end-to-end tests (Playwright, real app + real engine) | **22 pass, 0 fail, 2 skipped** (the 2 skipped need a setting: installed app, portfolio screenshots) |
| Installer test, `ARIA-Setup-1.1.0.exe` (test build, see note): install, first start, first-run "Import library" (PH documents: 3), calculation 3.780 m³, uninstall | **2 / 2 runs pass, then 1 / 1 on the final build** (engine ready in 2 s; files left 0; uninstall entries left 0) |
| Live check with Ollama (llama3.1 8B and qwen3.5 4B), 12 experience scenarios | **12 / 12 pass for both** (`docs/live_experience_check.json`) |
| Live Claude API test | **not run** — no API key (see BLOCKERS.md) |

What was tested in the app: house form, edit one assumption, "Use these assumptions", export Excel and check cells,
chat flow, switch country and units, library count per country, lessons list, first-run import.
Screenshots: `docs/screenshots/e2e/` (16–20) and `docs/screenshots/13–16`.

**Installer test — note.** An older all-users ARIA 1.0.4 is installed in `E:\Apps\ARIA` (yours, not touched). The
real installer shares its app ID, so it asks for administrator rights and a silent install stops (exit 1223). To
test the installer anyway, a test copy was built with a different app ID (`com.aria.installtest`); everything else
(program files, engine, installer steps, uninstaller) is the same as the release file. It was installed to
`E:\ARIA\install-test`, started, imported the library, calculated and was uninstalled. The release file itself
(`ARIA-Setup-1.1.0.exe`) was built from the same code but, on this PC, installs over your old ARIA only with administrator rights.


Date: 30 October 2026. All tests were run on the build PC (Windows 11, Python 3.14, Node 26, Electron 37).

## Summary

| Test group | Result |
|---|---|
| Golden tests (`test_cases/golden_tests.json`) — 14 calculations + 6 bad inputs | **20 / 20 pass** |
| Python tests (engine + brain, all) | **407 pass, 0 fail** |
| Code coverage (engine + brain, test files not counted) | **96 %** (goal: 90 %) |
| Behavior tests BT-01 to BT-06 with a fake (mocked) AI | **all pass** |
| Desktop end-to-end tests (Playwright, real app + real engine) | **17 / 17 pass** (2 new start-up tests) |
| Live chat check — one message per tool, real Ollama brain (llama3.1) | **9 / 9 pass** (2 needed a correction) |
| Installer test — fresh install + first start, 5 times (v1.0.4) | **5 / 5 pass** (engine ready in 2–4 s, first try) |
| Library audit (independent checks, `python -m engine.kb_audit`) | **0 of 8,867 labels fail** |
| Live Claude API test | **not run** — no API key yet (Ken's choice). Claude is tested with a fake AI only. |

## New in 1.0.4 — final Stage 1 clean-up

**1. First start after install.** ARIA now waits for its engine in a safer way:
- the app itself checks the engine; on the first start it waits up to 3 minutes (Windows or the antivirus may check
  the new program), later up to 1 minute;
- if the engine stops or does not answer, ARIA starts it again by itself (up to 3 tries, with a pause of 5 s and
  then 15 s between tries);
- the start screen shows "Starting ARIA engine…", what is happening and which try it is; after 3 failed tries it
  shows a clear message and a **Try again** button;
- if you close ARIA during a slow start, the engine is stopped too.

Tests:
- 2 new desktop tests force failed starts: one failed start is retried by itself and the calculation then works;
  after 3 failed starts the "Try again" button appears and works.
- **Fresh install + first start, 5 times** with the release installer (`scripts/install_test.ps1`; each run uses a
  new, empty user folder, so it is a true first start): 5 / 5 pass, engine ready in 2–4 s on the first try, clean
  uninstall every time.
- On this PC the slow antivirus check did not happen, so the retry was proven with the forced-failure tests.
- The earlier failure most likely came from installing while the previous test app was still closing. The
  installer stops when ARIA is still running. The test script now waits for that.

**2. BP 220 page 27 "9.2 Fire Protection".** This was a row of a table, but it was used as a section name. Now a
numbered line whose row above it ("9.1 …") was refused, and has no sentence under it, is treated as the next row of
the same table. The audit got an independent check for this, from the stored text. It flags exactly this label in
the v1.0.3 library.

**3. Split words and cut titles.**
- **Split words.** "ENGINEER S" → "ENGINEERS", "PROVISIO NS" → "PROVISIONS", "Se cretary" → "Secretary". Two
  pieces are joined only when the same document usually writes the word joined, so "B and C" and the Italian
  "o di" and "di sopra" stay apart.
- **Titles cut at the end of a line** are completed, for example "5.4 National Institute of Occupational Safety
  and Health (NIOSH)". This happens only when the next line is short, in title style, and the text starts right
  after it. It never happens after a "(XX)" title or under an ALL-CAPS title that is already complete.
- **Hyphens** are now right: "cast-in-place", "power-transmission".
- In Caltrans, numbered list items ("1.2 Job site examination") are no longer used as section names.
- A few titles remain cut (for example BP 220 Section 20 "… Other Pertinent"). The section number is right.

**Review.** The reviewer did 2 rounds on this work.
- **Round 1:** 3 MUST FIX items, all from the first try at item 3: "B and C" became "Band C", Italian "o di"
  became "odi", and sub-headings were added to ALL-CAPS titles. All are fixed, and 2 new audit checks catch them.
- **Round 2:** no MUST FIX. One NBC label had been lost (9.36.8.4); it is back.

**Library numbers** (21,827 text parts, 8,867 section labels): 0 labels fail the audit. 56.2 % of library text is
cited by document + page only (same as v1.0.3). Compared with v1.0.3 on identical text, every changed label is a
completed title or a fixed word, or a list item that is now cited by page.

## New in 1.0.3 — more section names, same safety checks

ARIA now reads real heading formats that it skipped before:
- **Numbering that starts again.** The PD 1096 and PD 957 files hold the IRR and then other laws with the same
  section numbers (the Decree, RA 544, RA 9266, a Resolution). Before, ARIA kept only the longest run of numbers, so
  almost the whole PD 1096 IRR lost its section names. Now each part keeps its names. A later part is named after
  the law printed just before it, for example "SECTION 23 Preparation of plans … (RA 544)". If no law name is
  printed (the Decree copy inside the PD 1096 file), that part is cited by document + page only.
- **NBC Divisions A, B and C.** Their numbers start again at 1.1. Section names now show the Division printed on the
  page, for example "9.8.8.3 Height of Guards (Division B)".
- **"RULE I" with the title on the next line, and "ARTICLE I" headings.**
- **NBC titles with commas or figures** ("3.2.2.47 Group C, Any Height, Any Area, Sprinklered"), only when the NBC
  layout proves it is a heading (the next line is Sentence "1)" or the first Article).

New safety rules, found during the work: titles with a verb ("shall", "is", "may" …) are sentences, not titles;
lines that start a sentence ("This method …", "Although …") are not titles; table rows printed in columns
("Flammable solids Flammable solids") are not titles; a contents page is not text; a heading followed by the next
number on the next line is a table row.

**Reviewer.** 3 review rounds on this work. Round 1 found 4 MUST FIX items (NBC table rows, an OSHA source note,
OSHA appendix sentence fragments, and laws inside the PD 1096 file cited as if they were the IRR). Round 2 found 3
(NBC Part 9 tagged with the wrong Division, RA 544 Article names without the law name, an NBC contents line). All
are fixed. Round 3 found no MUST FIX items. Its SHOULD FIX items are listed in PROGRESS.md (a few titles cut where
the PDF line ends, and one old BP 220 table row).

**Library audit.** The audit also became stronger. New independent checks: a title must not contain a verb, must not
repeat itself, must not run on into a sentence on the next line, and a "(Division X)" name must match the Division
printed on the page. Result on the rebuilt library (21,856 text parts, 8,879 section labels): **0 labels fail**.
With the same checks, the v1.0.2 library had 10 sentence-like labels (for example "5.1 Care shall be taken to
provide the correct"), and it cited 191 parts of the Decree as if they were IRR sections.

**Page-only citations — share of library text** (characters of text cited by document + page only; lower is better):

| Document | v1.0.2 | v1.0.3 |
|---|---|---|
| PD 957 IRR (PH) | 73.1 % | **48.6 %** |
| PD 1096 IRR (PH) | 84.5 % | **78.5 %** |
| BP 220 IRR (PH) | 82.5 % | **77.8 %** |
| NBC 2020 (CA) | 70.7 % | **66.9 %** |
| OSHA 29 CFR 1926 (US) | 73.8 % | **72.8 %** |
| Caltrans 2024 (US) | 35.0 % | **34.5 %** |
| NTC 2018 (IT) | 27.8 % | 27.8 % |
| Circolare 7/2019 (IT) | 57.2 % | 57.2 % |
| **Whole library** | **58.3 %** | **56.2 %** |

v1.0.1 was 57.9 %. (The audit script also prints the share of text *parts*: 49.3 % in v1.0.2 and 47.5 % in v1.0.3.
That number depends on how the text is cut, so the share of text above is the fair one.)

**Tests added** (`engine/tests/test_citations.py`, now 65 tests): IRR then another law with the same numbers;
a numbered table is not a restart; Division restarts; numbering examples in a preface; "RULE I" + title line;
lists of Parts and contents lines; NBC titles with commas; sentence titles; ARTICLE headings; "SECTION 27 . Repeal";
table rows in columns; OSHA source note; sentence fragments; Division names per page; law names on Articles;
contents pages; law title lines end the previous section.

**Desktop tests.** 15 / 15 pass on the first run, including the live Ollama chat.

**Installer test.** `ARIA-Setup-1.0.3.exe`: install, start, disclaimer, 3.780 m³, uninstall — pass. The first
launch right after the first install failed once (the app did not answer in time); the next 3 runs passed. A fresh
program is often slow the first time Windows starts it.

## New in 1.0.2

A new, independent review of the round-3 citation fixes found 3 MUST FIX items. All are fixed.

1. **Circolare headings written in font codes.** Some headings are stored in the PDF as codes
   ("/g5/g345/g495…" = "C3.4…"). ARIA could not read them, so on page 66 text about cylindrical roofs was cited
   under the section before it ("C3.3.8.1.6 Coperture a falde multiple"). Now such a line ends the section, and the
   text after it is cited by page only.
2. **Caltrans section lines.** Lines such as "74 PUMPING EQUIPMENT AND CONTROLS" and sub-headings such as
   "7-1.02J Reserved" or "78-3.02B(3)(c) Power Supply" were not read, so the section before them stayed on the
   text. Now they are read. The page header printed at the top of every Caltrans page ("SECTION 7 LEGAL RELATIONS
   AND RESPONSIBILITY TO THE PUBLIC") is no longer used as a section name.
3. **The audit was too weak.** Its heading shapes were a copy of the labelling rules, so it could only find
   what the labeller already handled. The audit now has its own, wider shapes (font-code numbers, Caltrans lines,
   Rule / Article / Part / Chapter, a number alone on a line with the title below), and it finds page headers by
   itself.

Result: with the new audit, the library built by **v1.0.1 has 1,222 failing labels** (nearly all Caltrans).
The library built by **v1.0.2 has 0** (21,874 text parts, 8,616 section labels).

Also in 1.0.2:
- spaced capitals at the start of Italian titles are joined when this is safe ("U NIONI SALDATE" → "UNIONI SALDATE",
  "I NDAGINI" → "INDAGINI"; "I DISPOSITIVI" stays as printed, because "I" is a word);
- a library made by an older ARIA is rebuilt by itself when the app starts (no need to import the documents again);
- text is no longer cut into one-line parts after lines that only end a section.

**Page-only citations, measured on the same documents.** Share of library text cited by document + page only:
v1.0.1 **57.9 %**, v1.0.2 **58.3 %**. (Counted in text parts, v1.0.1 showed 59 % and v1.0.2 shows 49 %, but that
drop only comes from fewer tiny parts, not from more section names. The share of text is the fair number.)

**Tests added** (`engine/tests/test_citations.py`, now 52 tests): font-code heading on Circolare page 66;
font-code bullets are not section ends; Caltrans section lines; Caltrans page header; one-digit and nested Caltrans
numbers; the audit finds headings that the labeller cannot read; wrapped references are not headings; safe
small-capital joins; an old library is dropped and rebuilt.

**Desktop tests.** 15 / 15 pass. The live Ollama chat test (the only test that uses the real small AI) failed
twice in a row with no result card, then passed twice. The same question sent straight to the brain worked both
times. This is the known weakness of the small local model, not a citation problem.

**Installer test.** `ARIA-Setup-1.0.2.exe` installed silently into `E:\ARIA\install-test`, started, showed the
disclaimer and calculated 3.780 m³; the uninstaller removed the program, shortcuts and the uninstall entry.

## New in 1.0.1

The last review round allowed (round 3) found more citation problems. They were fixed and checked
with the tests and the library audit below; they were not reviewed again by the reviewer.


**Citations (`engine/tests/test_citations.py`, 43 tests).** Text copied in the layout of the pages that showed
the bugs, plus the same checks on the real PH PDFs and on the full built library:
- table rows are not section names ("4.3 Row house", "4.1 Single", "1.2 Division A-2 …", "20.7 MPa while …");
- cross-references are not section names ("Section 1.3 of this Rule)", "Rule VIII )", "Article 3.4.4.1 , between …");
- section numbers must follow the document's own order, so misread numbers are dropped (NTC "33.3" for 3.3);
- NBC page headers ("3.4.6.6. Division B") are ignored;
- a heading-shaped line that fails a check ends the old section; a section name is trusted for 3 pages only;
  GLOSSARY / ANNEX / Figure / Table lines end a section;
- Circolare headings printed as "C3.3/g3 AZIONI DEL VENTO" or "CC4.4.8.2 …" are read correctly;
- any line that starts like a heading ends the old section, even a long sentence ("7.2.1. Per assicurare …");
- a blank line at the top of a page no longer keeps the previous page's section;
- titles cut by a hyphen at the line end are joined (OSHA "§ 1926.502 Fall protection systems criteria");
- real headings still work (NTC 4.1.6.1.3, NBC 9.8.8.3, OSHA § 1926.652, PD 1096 SECTION 701, PD 957 SEC. 29).

**Library audit with independent checks** (`engine/kb_audit.py`, `scripts/citation_audit.py`). These checks do not
reuse the labelling rules: the label's number must be printed on the page where the heading was found; no
"Division X" headers; no chapter numbers that cannot exist; no rare doubled first digit; no title starting with a
small letter, ")" or ","; and (added after review round 3) no labelled text part may contain a later
heading with a different number. Result on the full rebuilt library (25,767 text parts, 7,422 distinct section
labels): **0 labels fail these checks.** Before the round-3 fixes the last check found 464 failing labels (for
example Circolare wind text cited under a seismic section). 59 % of text parts are cited by document + page only, because ARIA was not sure of
the section. These checks cannot prove that every label is right; a label could pass them and still be wrong. To
check one, open the cited page: the section number is printed on it.

**Brain reliability (`brain/tests/test_reliability.py`, 28 tests).** With a fake AI:
- every tool call is checked against the tool's rules before it runs (missing or unknown names, wrong types,
  values not allowed); a wrong call is not run and the AI is told exactly what to fix;
- wrong tool input 3 times → clear message "ARIA could not finish this request…";
- no tool used for a calculation → retry with a corrected prompt that names the right tool (up to 2 retries);
  still no tool → clear message, and the unchecked number is not shown;
- numbers not from the engine → retry; still there → a clear warning at the top of the answer;
- a section not from the library → retry;
- asking the user for a missing size (a question with no new numbers), or an engine error message, is not
  counted as a missed step; "3.8 m³. Anything else?" is a missed step;
- the arguments that were checked are exactly the arguments that run.

**Live check after the change.** 9/9 tools pass with Ollama. Curb and gutter needed 2 corrections and formwork 1;
unit conversion gave the right result card but its text kept an unchecked number, so ARIA showed the warning.

## What was tested

**Golden tests.** Every case in the golden file gives exactly the expected answer, for example:
slab 3.780 m³, footings 10.800 m³, earthworks cut 615.000 / fill 185.000 m³, prismoidal 546.667 m³,
trench backfill 53.363 m³, rebar 551.111 kg, formwork 27.000 m², 120 m³ = 156.954 yd³,
PH estimate total 89,372.01, CA estimate total 52,148.25. Bad inputs (negative or zero size, wrong list
lengths, stations going backwards, unknown country, volume to mass) are rejected with the expected message.

**Engine tests.** Every calculation, edge cases and bad inputs: units with every tool, imperial mode, mixed
units (converted and shown), unknown input names, numbers too big or not a number, money rounding
(round each line, then sum), count and lump-sum units, country profiles, database (projects, prices,
settings), library search (citations, "Not in my library", Italian words, word stems, weak matches refused),
Excel report (5 sheets, live formulas match ARIA's numbers, disclaimer on every sheet), DXF reader
(sample drawing: 6 lots × 150.000 m² = 900.000 m², center line 147.124 m), CSV import, the API server and its
security lock.

**Brain tests (fake AI).** The fake AI calls each of the 9 tools through the chat; the card values match the
golden answers. Also tested: asks for the country when missing (BT-02), cites the library (BT-03, BT-06),
"Not in my library" when nothing is found, converts the previous result (BT-04), estimate + Excel (BT-05),
numbers the AI invents are flagged "unverified", a clause the AI invents is flagged, a broken brain falls back
to the next one, and a clear message when no brain is available.

**Desktop end-to-end tests (Playwright).** The real Electron app with the real Python engine:
startup disclaimer · chat calculation (BT-01) · convert previous result (BT-04) · Excel export from chat ·
asks for country (BT-02) · PH citation (BT-03) · AU "Not in my library" · IT NTC 2018 §4.1.6.1.3 (BT-06) ·
imperial switch (ft³/yd³) · all 9 calculator forms + estimate + DXF · bad input message · project create,
add results, estimate (89,372.01), Excel export with formulas · unit prices, library, settings, dark mode ·
project reopens after restart · one live chat with the Ollama brain.
The scripted tests use a fixed test brain so they give the same result every time.

**Live chat check** (`scripts/live_chat_check.py`, results in `docs/live_chat_check.json`). The first run gave
7/9: the small local model sent two lists as text. ARIA now turns that text into a real list before calling the
engine. Second run: 9/9. Note: a small local model can still miss sometimes (one live end-to-end run failed once
and passed on the next try). Claude is expected to be more reliable.

**Installer test.** `ARIA-Setup-1.0.0.exe` installed silently into `E:\ARIA\install-test`, the installed app
started, showed the disclaimer and calculated 3.780 m³, then the uninstaller removed the program, shortcuts
and the uninstall entry.

## Screenshots

- `docs/screenshots/` — the app with the real Ollama brain (used in the README).
- `docs/screenshots/e2e/` — screenshots taken by the automatic tests.

## How to run the tests

```
.venv\Scripts\python -m pytest --cov=engine --cov=brain --cov-config=.coveragerc
cd app
npx playwright test tests/aria.e2e.spec.js
set ARIA_INSTALLED_EXE=<path to installed ARIA.exe> && npx playwright test tests/installed.spec.js
cd ..
.venv\Scripts\python -m engine.kb_audit
powershell -File scripts\install_test.ps1 -Runs 5
```
