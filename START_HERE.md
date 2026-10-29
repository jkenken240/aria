# ARIA — Start Here (for Ken)

## A. One-time setup (about 20–30 minutes)

1. Create the folder `E:\ARIA`.
2. Extract all files from this starter pack into `E:\ARIA`.
   Check that `E:\ARIA\.claude\agents\reviewer.md` exists (the `.claude` folder may be hidden).
3. Install Claude Code if you don't have it yet.
4. Install GitHub CLI and log in once (this step needs you, Claude Code can't do it):
   `gh auth login`
5. Get an Anthropic API key (for ARIA's brain) and set a monthly spending limit in the Anthropic Console.
   Create `E:\ARIA\.env` with:
   `ANTHROPIC_API_KEY=your-key-here`
   `ARIA_MODEL=claude-sonnet-5-5`
6. Optional: install Ollama (free offline brain for ARIA).

## B. Start the build

Open a terminal in `E:\ARIA` and run:

`claude --dangerously-skip-permissions`

Then paste the START PROMPT below. Answer its questions once. Then leave it.

## C. START PROMPT (paste this)

```
Read CLAUDE.md, STAGE1_PROMPT.md, .claude/agents/reviewer.md, test_cases/golden_tests.json, and everything in sample_data/.

You are the Builder for ARIA Stage 1. Follow CLAUDE.md strictly.

Right now, in this first reply only, ask me all your questions at once as a short numbered list. If you have none, say "No questions" and start.

After I answer, build Stage 1 fully and alone. Do not ask me anything again. Use the reviewer subagent after each milestone. Keep PROGRESS.md, DECISIONS.md, BLOCKERS.md, and TEST_REPORT.md updated. Commit and push often to the private repo jkenken240/aria.

Finish by meeting every item in the Definition of Done, then write REPORT.md in plain English.
```

## D. If it stops (credits or usage limit)

Open a terminal in `E:\ARIA`, run `claude --dangerously-skip-permissions`, and paste:

```
Resume ARIA Stage 1. Read CLAUDE.md, PROGRESS.md, DECISIONS.md, and BLOCKERS.md. Continue from "next" in PROGRESS.md. Do not redo finished work. Do not ask questions. Follow all rules in CLAUDE.md.
```

## E. When it's done

1. Open `REPORT.md` and paste it into Claude chat for review.
2. Check `BLOCKERS.md` for anything you must do by hand (like downloading a document).
3. Install ARIA from the GitHub Release and try 2–3 calculations yourself.
4. Then let an engineer test it.
