# Decisions

Format: what — why — alternatives.

1. **Brain runs inside the Python engine process** (FastAPI `/chat`), not in Electron. — One sidecar process, one language for tools, easier tests with a mocked LLM. — Alternative: brain in Node.js; rejected (two tool registries).
2. **Dimensions must carry units** (`length_m: 6`, or `length: "6 m"`). A bare number is rejected with "missing unit". — CLAUDE.md: never guess units. — Alternative: assume metres; rejected.
3. **Unit system per calculation**: if `units` is given it wins; otherwise imperial only when every dimension is imperial. Mixed inputs are converted and the conversion is shown. — Ken's answer #3.
4. **Estimate unit mismatch**: when a quantity's unit differs from the price unit (e.g. m³ vs yd³), the quantity is converted, rounded to 3 decimals (so the line can be checked by hand), then multiplied. The conversion is printed on the estimate line. — Ken's answer #3.
5. **Rebar totals** are the sum of unrounded line weights, then rounded (golden test note). Line weights shown rounded may differ from the total by 0.001 in rare cases. — Matches GT-09.
6. **Net earthworks** shown as a positive number plus a type (cut/fill/balanced). — Matches GT-04 (`net_m3: 430`, `net_type: cut`).
7. **Python 3.14** used (installed on the PC); plan says 3.11+. — Already installed; all packages install.
8. **PH PD 957 and BP 220 IRR** downloaded from the Shelter Cluster Philippines copy (official DHSUD site has no direct PDF). Labeled as a copy in sources.json.
9. **Electron unzip done by hand once**: npm 11 blocks install scripts and Electron's own unzip failed silently on Node 26. The cached zip was extracted into `app/node_modules/electron/dist`. — Only affects this PC's dev setup; the installer is not affected.
10. **Library in the installed app**: documents are not bundled (copyright). The installed app keeps its own library in its user folder; **Library → Import folder** adds a whole folder like `E:\ARIA\knowledge` in one step. — Alternative: read E:\ARIA\knowledge directly; rejected because the installed app must work on any PC.
11. **Code questions are routed by rule, not by the LLM**: if the message looks like a code question, ARIA searches the library first (or asks for the country) and only then lets the LLM explain the hits. — Small local models (llama3.1) do not reliably call the search tool; this makes BT-02/03/06 deterministic.
12. **Number check**: every number in the brain's reply is compared with the user's message, tool inputs/outputs and library text. Unmatched numbers (except small whole numbers below 10) are shown as a warning "unverified". — Enforces "the AI never does the math" even if a model misbehaves.
13. **Test brain for end-to-end tests**: Playwright tests use a fixed "scripted" brain (env `ARIA_TEST_BRAIN=scripted`, never set in the real app) so results are the same every run. One extra live test uses the real Ollama brain. — Live LLM answers vary; a flaky test proves nothing.
14. **Engine API lock**: the desktop app creates a random token at each start and the engine refuses calls without it (fails closed). — Stops web pages from reading files or changing settings through the local API.
15. **Installer test location**: the silent install test installs into `E:\ARIA\install-test` (not C:) and uninstalls at the end. Electron still creates its own small user folder in `%APPDATA%\ARIA`; test folders there are deleted after testing.
16. **Unsigned installer**: Windows SmartScreen will warn on first run ("More info → Run anyway"). Ken approved this.
17. **Low-memory build fix**: icon conversion ran out of memory while Ollama was loaded, so the build uses a ready-made `app/build/icon.ico`; numpy/BLAS threads are limited to 1 in the engine to save memory.
18. **v1.0.1 citations: when unsure, no section name.** Numbered headings are accepted only when the title has no
    figures, is not cut off, and is not followed by a column of numbers. Single-number lines ("6. Road Right-of-Way")
    only end the previous section; they are list items, not document sections. After review round 1 the rules
    became stricter: every heading title must look like a title (capital first letter, no cross-reference such as
    "Section 1.3 of this Rule)", no table cell), a real sentence must follow it, a numbered line followed by its
    sibling row is a table, "Article x.x.x.x" is not a heading, GLOSSARY/ANNEX/Figure/Table lines end a section,
    and a section name is trusted for 3 pages only. Then the citation is "document, page N". — Ken: a citation
    must never show a wrong section name. 42 % of library text is now cited by page only; 0 suspicious names.
19. **v1.0.1 brain checks and retries.** Every tool call is validated against its schema before running (a small
    built-in checker, no new library). After each answer ARIA checks: tool used for a calculation, numbers from the
    engine, no invented section. On a problem it adds a correction message (naming the right tool and an example)
    and retries, at most 2 times. Then: clear failure message (no unchecked numbers) or a clear warning.
    — Alternative: a stricter "forced tool" mode; not possible on Claude Sonnet 5.5 (forced tool_choice returns
    an error) and unreliable on Ollama.
20. **v1.0.1 review round 2: independent checks.** Section numbers must follow the document's order (longest
    non-decreasing run per numbering family); out-of-order or impossible numbers (NTC "33.3") are dropped. NBC
    "Division X" page headers are ignored. Any heading-shaped line that fails a check ends the current section.
    The audit (`engine/kb_audit.py`) uses checks that do not reuse the labelling rules (number printed on the
    heading page, no impossible chapters, no headers, no cross-reference titles). Spaced small capitals are left as
    printed: a clean-up changed "E MINIMI" into "EMINIMI", and an altered title is worse than odd spacing.
    Result: 61 % of text is cited by page only; 0 labels fail the independent checks.
21. **v1.0.1 review round 3 (last allowed).** Heading lines are cleaned before reading (Circolare "/g3" glyph and
    "CC" prefix). Any heading-shaped line ends the current section, also when it is too long to be a heading.
    A blank line before a heading no longer keeps the old label. Parts with only a page header are skipped.
    The audit gained an independent span check (no later heading inside a labelled part). Small capitals are
    joined only for the first word and never when the letter is a word (A, E, I, O, U). These fixes were checked
    by tests and the audit, not by a 4th review round (CLAUDE.md allows 3).
22. **v1.0.2: final independent review of the round-3 citation fixes.** The reviewer found 3 MUST FIX items.
    (a) Some Circolare headings are printed as font glyph codes ("/g5/g345/g495..." = "C3.4..."). The codes differ
    from font to font, so decoding them in the labeller would be a guess. Instead, a line that starts with 3 or
    more glyph codes ends the current section; the text after it is cited by page. (b) Caltrans section title lines
    ("74 PUMPING EQUIPMENT AND CONTROLS", "74-1 GENERAL") end the current section; Caltrans sub-headings with a
    one-digit section ("7-1.02J") or nested numbers ("78-3.02B(3)(c)") are now read. A heading line printed on 3 or
    more pages is a page header (Caltrans "SECTION 7 LEGAL RELATIONS ...") and is ignored. (c) The audit now has
    its own, wider heading shapes (decoded glyph numbers, Caltrans lines, Rule/Article/Part/Chapter, a number alone
    on a line with the title below) and finds page headers by itself from the stored text. With the wider audit,
    the shipped v1.0.1 library had 1,222 failing labels (nearly all Caltrans); v1.0.2 has 0.
    Also: a section end no longer cuts text when there is no label to end (no one-line parts); safe small-capital
    joins for "U ..." and "I N.../I M..." + consonant. Alternatives: decoding glyph fonts (rejected: guessing).
23. **v1.0.2: an old library is rebuilt by itself.** The index stores the label-rules version (SQLite
    user_version). An index made with older rules is dropped, and at start-up the engine re-indexes the documents
    in the knowledge folder in the background. Ken does not need to import them again. Alternative: ask the user
    to re-import (v1.0.1 behaviour; rejected as easy to forget).
24. **v1.0.3: more section names, same safety checks.** Real heading formats that ARIA skipped are now read:
    (a) numbering that starts again: PD 1096 and PD 957 print their IRR sections and then the full Decree with the
    same numbers, and the NBC restarts its numbers in Divisions A, B and C. Before, only the longest run of numbers
    was kept, so the whole IRR lost its section names. Now a restart is accepted only when the number goes back to
    the start of the block, and the next 5 headings count up in small steps. For decimal numbers a "Part N" or
    "Section N" heading must come just before the restart, so a numbered table is never taken as a restart. Blocks
    with fewer than 5 headings are dropped (for example numbering examples in a preface). (b) "RULE I" with the
    title on the next line; "ARTICLE I" headings ("Article" only with Roman numbers, because "Article 3.1.11.7."
    is an NBC cross-reference). (c) NBC Articles and Subsections may have commas and figures in the title when the
    NBC layout proves it ("3.2.2.47. Group C, Any Height, Sprinklered" followed by Sentence "1) ..."). (d) New
    safety rules found while testing: a title with a verb ("shall", "is", "may" ...) is a sentence, not a title;
    a heading followed by a dot-leader line is a contents entry; "Part 3 ..." followed by "Part 4 ..." is a list;
    "SECTION 27 .  Repeal" (space before the dot) ends the section. Every change was checked with the independent
    audit (0 failing labels) and a hand check of a random sample of new labels. The audit also gained the verb
    check, which found 10 sentence-like labels in the v1.0.2 library (for example "5.1 Care shall be taken to
    provide the correct"); v1.0.3 has 0. Alternative: trust a section name for more pages (rejected: the risk of
    a wrong name grows with distance). Coverage is reported as the share of library text, not of text parts,
    because the number of parts changes with the cutting rules.
25. **v1.0.3 is released as its own version** after v1.0.2, so the installed app gets the extra section names.
26. **v1.0.3 review rounds 1-3.** A restarted block is another law or Division. Each heading in it is named from the
    nearest law title or Division page header printed before it ("(RA 544)", "(Division B)"); Rule/Article/Part
    headings take the name of the numbered heading after them; without a printed name the block is cited by page
    only (the Decree copy in the PD 1096 file). Table rows, source notes, sentence fragments and contents pages are
    refused. The round-3 SHOULD FIX items (cut titles, split words, NBC "Section N.N" without Division name, one old
    BP 220 table row) are left open: they make titles less tidy but do not give a wrong section number, and the 3
    review rounds allowed by CLAUDE.md are used.
27. **v1.0.4: engine start-up.** The main process (not the page) watches the engine: it waits 180 s per try on
    the first start (no "engine-started-once.txt" in the user folder) and 60 s later, makes up to 3 tries with 5 s
    and 15 s pauses, and sends progress to the start screen ("Try again" after 3 failed tries). The same port is used
    for every try, so the page does not need a new address. Closing ARIA during start-up stops the engine. Test
    hooks (env): ARIA_TEST_ENGINE_FAIL, ARIA_ENGINE_WAIT_MS, ARIA_USER_DATA_DIR. Alternative: only a longer wait in
    the page (rejected: a crashed engine would never come back).
28. **v1.0.4: title clean-up uses the document's own words.** Split words are joined only when the document writes
    the joined word more often than the two pieces side by side; a title is completed with the next line only when
    that line is short, in title style, and the body starts right after it (never after "(XX)" or a complete ALL-CAPS
    title, never when the title was cut at a full stop). In a document numbered with dashes (Caltrans), plain
    decimal lines are list items. Each rule has an audit check. Stage 1 is frozen after this release.
29. **Build PC: everything large goes to E: (Ken's request, 30 Oct 2026).** CLAUDE.md section 1 now says to use E:
    for caches, temp files, builds, downloads and installs. User environment variables point the tool caches to
    `E:\ARIA\.cache` (gitignored): PIP_CACHE_DIR, npm_config_cache, ELECTRON_CACHE, ELECTRON_BUILDER_CACHE,
    PLAYWRIGHT_BROWSERS_PATH; the old caches on C: were moved there. OLLAMA_MODELS=E:\Ollama\models; the Ollama app
    also keeps its own model-folder setting (in its settings database), so that was changed too (backup in
    `E:\ARIA\.tmp\ollama-db-backup.sqlite`). PATH and the system TEMP/TMP were not changed.
