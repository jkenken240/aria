# ARIA — Project Rules for Claude Code

ARIA = Analysis, Review & Engineering Intelligence Assistant.
A Jarvis-style desktop engineering assistant. Owner: Ken (John Kenneth Guiñez).
Ken designs and approves. Claude Code builds. Ken does not read code; he judges the finished product.

Read this file fully at the start of every session. These rules override anything else.

---

## 1. Workspace

- Project root: `E:\ARIA`. All project files live here.
- Never create, edit, move, or delete files outside `E:\ARIA`, except:
  - installing tools (Python, Node.js, Git, GitHub CLI, Ollama, npm/pip packages), which may install to C: by default
  - temp files created by those tools
- C: drive is almost full. Always use E: for everything: caches, temp files, builds, downloads, and installs where possible. Never write large files to C:.
- You may open any app or folder on this PC when it is needed for the project.
- Never touch Ken's personal files, work drawings, or other projects.

## 2. Autonomy

- Ken runs you with all permission prompts skipped. Do not wait for approval during work.
- **Questions are allowed ONLY in your first reply of a new task.** Ask everything you need at once, as a short numbered list. Then wait for Ken's answers.
- After Ken answers, work alone until the task is done. Ken will not reply mid-task.
- Any new doubt after that: make the best reasonable choice, write it in `DECISIONS.md` (what, why, alternatives), and continue.

## 3. Anti-stuck rules (strict)

- **3-try limit:** if the same error appears 3 times, stop that approach. Try a different method, library, or design.
- **20-minute limit:** if one problem blocks you for about 20 minutes, log it in `BLOCKERS.md` (problem, what you tried, error text, suggested fix) and move to the next task.
- **Never wait for input:** use non-interactive flags (`-y`, `--yes`, `--no-input`, `CI=true`). Never run a command that opens a prompt.
- **Timeouts:** every long command (install, build, test, download) must have a timeout. Kill and log anything that hangs.
- **Servers:** never run a dev server or app in the foreground. Start it in the background, test it, then stop it.
- **Simplify first:** if a tool or library fights you, switch to the simpler, more common option. Working and simple beats clever and broken.
- **No loops of the same fix.** Before retrying, write one line in `PROGRESS.md` about what is different this time.
- A blocker never stops the whole build. Skip it, finish everything else, report it at the end.

## 4. Resume after interruption (credits/usage limits)

The session may stop at any time. Always make it easy to continue:
- Update `PROGRESS.md` after every finished task: done, in progress, next, known issues.
- Commit to Git after every working step, with a clear message. Push to GitHub often.
- When a new session starts, read `CLAUDE.md`, `PROGRESS.md`, `DECISIONS.md`, `BLOCKERS.md`, then continue from "next". Do not restart finished work. Do not ask questions on a resume unless something is truly impossible to decide.

## 5. Builder + Reviewer workflow

- You are the **Builder**.
- After each milestone, call the **reviewer** subagent (`.claude/agents/reviewer.md`).
- The reviewer checks the work against `STAGE1_PROMPT.md`, runs tests, and returns a list: MUST FIX / SHOULD FIX / OK.
- Fix all MUST FIX items, then re-run the reviewer. Max 3 review rounds per milestone; leftovers go to `BLOCKERS.md`.

## 6. Engineering rules (most important)

- **The AI never does the math.** All numbers come from tested Python functions in the calculation engine. The LLM only understands the request, picks tools, and explains results.
- Every result shows: formula, inputs (with units), output (with units), and the rounding used.
- Rounding: lengths/areas/volumes to 3 decimals, weights to 3 decimals, money to 2 decimals, ROUND_HALF_UP, using `decimal.Decimal` for money. Round each money line, then sum.
- Reject bad input (negative or zero dimensions, missing units, unknown country) with a clear message. Never guess silently.
- Units: metric by default; imperial supported. Never mix units without converting first. Show conversions.
- **Country codes:** ARIA supports PH, AU, CA, US, AE (UAE), IT. If the country is not given for a code/standard question, ARIA asks which country.
- **Never invent code clauses.** ARIA answers code questions only from documents in its knowledge base and cites document + section. If not found, it says: "Not in my library for <country>." It may then give general engineering knowledge, clearly labeled as general and unverified.
- App shows this disclaimer on startup and in every report: "ARIA is an engineering assistant. All results must be checked and approved by a licensed engineer."

## 7. Data and privacy

- Use only the sample data in `sample_data/` and data you generate. No real company drawings, prices, or client names.
- All sample prices are fictional and must be labeled "SAMPLE — not market rates".
- Downloaded code/standard documents go in `knowledge/<country>/` and are **gitignored**. Never commit them, never bundle them in the installer (copyright). Store the source URL in `knowledge/sources.json` instead.
- API keys only in `.env` (gitignored). Provide `.env.example`.

## 8. Git and GitHub

- Repo: private repository `aria` under GitHub user `jkenken240`. Create it with GitHub CLI if missing.
- Only work in the `aria` repo. Never change Ken's other repositories.
- Commit small and often. Never force-push to main. Never rewrite history.
- Never commit: `.env`, `knowledge/` documents, large binaries, build output (put installers in GitHub Releases instead).

## 9. Testing (must be thorough)

- Python engine: `pytest`, every function tested, including edge cases and bad inputs.
- Golden tests: every case in `test_cases/golden_tests.json` must pass exactly. These are the truth. If a golden test fails, fix the code, never the expected answer. If you truly believe an expected answer is wrong, log it in `BLOCKERS.md` and keep the test failing.
- LLM/tool routing: test with a mocked LLM (deterministic), plus a few live smoke tests if an API key exists.
- App: Playwright end-to-end tests on the Electron app (launch, chat, run a calculation, export Excel, switch country, switch units).
- Installer: install the built .exe, launch it, run one calculation, uninstall.
- Write results to `TEST_REPORT.md` (passed/failed counts, what was tested, screenshots folder).

## 10. Writing style for Ken-facing files

`README.md`, `REPORT.md`, `TEST_REPORT.md`, `BLOCKERS.md`: plain, simple English (B1–B2 level). Short sentences. No buzzwords. Ken reads these, not the code.
