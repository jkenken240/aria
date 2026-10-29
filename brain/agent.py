"""The chat agent: one entry point `Agent.chat(session_id, text)` (Stage 2 voice will call the same function)."""
from __future__ import annotations

import os
import threading
import uuid

from engine.calcs.common import DISCLAIMER
from engine.codes.profiles import SUPPORTED, get_profile, normalize_country

from . import guard
from .llm import ClaudeLLM, LLMError, MockLLM, OllamaLLM, Reply
from .prompts import system_prompt
from .tools import Context, call_tool, llm_tools

MAX_STEPS = 8
ASK_COUNTRY = ("Which country is this for? I can answer code questions for PH (Philippines), AU (Australia), "
               "CA (Canada), US (United States), AE (UAE) or IT (Italy).")
NO_BRAIN = ("No AI brain is available right now. Claude needs an API key (Settings), and Ollama is not running "
            "or the model '{model}' is not installed. The calculator forms still work without a brain.")


class Session:
    def __init__(self, sid: str, country: str = "", units: str = "metric"):
        self.id = sid
        self.country = country
        self.units = units
        self.history: list[dict] = []
        self.results: list[dict] = []
        self.last_estimate: dict | None = None
        self.pending_code_question: str | None = None
        self.project_id: str | None = None
        self.project_name: str = ""
        self.brain_name: str = ""

    def add_result(self, res: dict):
        res.setdefault("id", uuid.uuid4().hex[:8])
        self.results.append(res)

    def recent(self) -> list[str]:
        out = []
        for r in self.results:
            outs = ", ".join(f"{o['name']} = {o['value']} {o['unit']}".strip() for o in r.get("outputs", [])[:6])
            out.append(f"[{r['id']}] {r['title']}: {outs}")
        return out


class Agent:
    def __init__(self, db, llm_factory=None):
        self.db = db
        self.sessions: dict[str, Session] = {}
        self.lock = threading.RLock()
        self.llm_factory = llm_factory  # tests inject a MockLLM

    # ------------------------------------------------------------ brains
    def brains(self):
        if os.environ.get("ARIA_TEST_BRAIN") == "scripted":  # end-to-end tests only
            from .testing import test_brain
            return [test_brain()], None
        pref = (self.db.settings().get("brain") or "auto") if self.db else "auto"
        claude, ollama = ClaudeLLM(), OllamaLLM()
        order = {"claude": [claude, ollama], "ollama": [ollama, claude]}.get(pref, [claude, ollama])
        return [b for b in order if b.available()], ollama

    def status(self) -> dict:
        claude, ollama = ClaudeLLM(), OllamaLLM()
        st = ollama.status()
        avail, _ = self.brains()
        return {"active": avail[0].name if avail else "none",
                "active_kind": avail[0].kind if avail else "none",
                "claude": {"key_present": claude.available(), "model": claude.model},
                "ollama": {"url": ollama.url, "model": ollama.model, **st},
                "preference": self.db.settings().get("brain", "auto") if self.db else "auto"}

    # ------------------------------------------------------------ sessions
    def session(self, sid: str | None = None, country: str | None = None, units: str | None = None) -> Session:
        with self.lock:
            if not sid or sid not in self.sessions:
                sid = sid or uuid.uuid4().hex[:12]
                default_c = (self.db.settings().get("default_country") if self.db else "") or ""
                default_u = (self.db.settings().get("default_units") if self.db else "") or "metric"
                self.sessions[sid] = Session(sid, default_c, default_u)
            s = self.sessions[sid]
        if country:
            s.country = normalize_country(country)
        elif country == "":
            s.country = ""
        if units:
            if units not in ("metric", "imperial"):
                raise ValueError("units must be metric or imperial")
            s.units = units
        return s

    # ------------------------------------------------------------ main entry
    def chat(self, sid: str | None, text: str, country: str | None = None, units: str | None = None) -> dict:
        s = self.session(sid, country, units)
        text = (text or "").strip()
        if not text:
            return self._out(s, "Please type a question or a calculation.", [], "")
        ctx = Context(s, self.db)

        # A reply that is only a country answers a pending code question.
        oc = guard.only_country(text)
        if oc and s.pending_code_question:
            s.country = oc
            q, s.pending_code_question = s.pending_code_question, None
            return self._code_question(s, ctx, q, note=f"Country set to {oc}.")

        if guard.is_code_question(text):
            c = guard.detect_country(text)
            if c:
                s.country = c
            if not s.country:
                s.pending_code_question = text
                s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": ASK_COUNTRY}]
                return self._out(s, ASK_COUNTRY, [], "rule: country needed", asks_country=True)
            return self._code_question(s, ctx, text)

        return self._run_llm(s, ctx, text)

    # ------------------------------------------------------------ helpers
    def _llms(self):
        if self.llm_factory:
            return [self.llm_factory()], None
        return self.brains()

    def _run_llm(self, s: Session, ctx: Context, text: str, prelude: list[dict] | None = None) -> dict:
        llms, ollama = self._llms()
        if not llms:
            msg = NO_BRAIN.format(model=ollama.model if ollama else "?")
            return self._out(s, msg, ctx.cards, "none")
        s.history.append({"role": "user", "text": text})
        if prelude:
            s.history += prelude
        tools = llm_tools()
        note = ""
        reply_text = ""
        brain_used = ""
        for llm in llms:
            start = len(s.history)
            try:
                reply_text = self._loop(s, ctx, llm, tools)
                brain_used = llm.name
                break
            except LLMError as e:
                del s.history[start:]
                note = f"{llm.name} failed ({e}). "
                if llm is llms[-1]:
                    return self._out(s, note + "No other brain is available. The calculator forms still work.",
                                     ctx.cards, "none")
                note += "Switched to the next brain."
        s.brain_name = brain_used
        return self._finish(s, ctx, text, reply_text, brain_used, note)

    def _loop(self, s: Session, ctx: Context, llm, tools) -> str:
        texts = []
        for _ in range(MAX_STEPS):
            sysmsg = system_prompt(s.country, s.units, s.recent())
            r: Reply = llm.chat(sysmsg, s.history, tools)
            msg = {"role": "assistant", "text": r.text, "tool_calls": r.tool_calls}
            if r.raw is not None:
                msg["raw"], msg["raw_kind"] = r.raw, getattr(llm, "kind", "")
            s.history.append(msg)
            if r.text:
                texts.append(r.text)
            if not r.tool_calls:
                return "\n\n".join(t for t in texts if t.strip()) or "Done."
            results = []
            for c in r.tool_calls:
                content, is_err = call_tool(ctx, c["name"], c.get("input") or {})
                results.append({"id": c["id"], "name": c["name"], "content": content, "is_error": is_err})
            s.history.append({"role": "tool", "results": results})
        return "\n\n".join(texts) + "\n\n(Stopped after too many tool steps.)"

    def _code_question(self, s: Session, ctx: Context, text: str, note: str = "") -> dict:
        from .tools import search_code_library
        try:
            search = search_code_library(ctx, {"query": text, "country": s.country})
        except Exception as e:  # noqa: BLE001 - bad query words etc.
            return self._out(s, f"error: {e}", ctx.cards, "rule")
        call_id = "lib_" + uuid.uuid4().hex[:8]
        import json
        prelude = [{"role": "assistant", "text": "", "tool_calls": [{"id": call_id, "name": "search_code_library",
                                                                        "input": {"query": text, "country": s.country}}]},
                   {"role": "tool", "results": [{"id": call_id, "name": "search_code_library",
                                                 "content": json.dumps(search, ensure_ascii=False), "is_error": False}]}]
        llms, _ = self._llms()
        if not llms:
            # No brain: answer straight from the library.
            if not search["found"]:
                reply = f"Not in my library for {s.country}."
            else:
                reply = "From my library (no AI brain active, so this is the raw text):\n" + "\n".join(
                    f"- {h['document']} — {h['section']} (page {h['page']})" for h in search["hits"])
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, (note + " " if note else "") + reply, ctx.cards, "rule: library only")
        out = self._run_llm(s, ctx, text, prelude=prelude)
        if note:
            out["reply"] = note + " " + out["reply"]
        return out

    def _finish(self, s, ctx, user_text, reply, brain, note) -> dict:
        # Rule: not found -> the exact phrase must appear.
        for c in dict.fromkeys(ctx.kb_misses):
            phrase = f"Not in my library for {c}."
            if phrase.lower()[:-1] not in reply.lower():
                reply = phrase + "\n\n" + reply
        # Rule: a clause/section mentioned without any library hit this turn is not allowed.
        warnings = list(ctx.warnings)
        if not ctx.kb_hits and guard.CLAUSE_LIKE.search(reply) and not ctx.kb_misses:
            c = s.country or "this country"
            reply = f"Not in my library for {c}.\n\n" + reply
            warnings.append("ARIA's text mentions a code clause or section that did not come from the library. "
                            "Treat it as general and unverified.")
        # Rule: every number must come from the user or the engine.
        tool_payloads = [m for m in s.history if m["role"] == "tool"]
        floats, strings = guard.allowed_numbers(user_text, tool_payloads, [r for r in s.results],
                                                [c for c in ctx.cards], s.recent(), DISCLAIMER,
                                                [m.get("text", "") for m in s.history if m["role"] == "user"])
        bad = guard.unverified_numbers(reply, floats, strings)
        if bad:
            warnings.append("These numbers in ARIA's text did not come from the engine or the library and are "
                            "unverified: " + ", ".join(bad[:12]) + ". Use the result cards.")
        if note:
            warnings.append(note.strip())
        return self._out(s, reply, ctx.cards, brain, warnings=warnings, unverified=bad)

    def _out(self, s: Session, reply: str, cards, brain, warnings=None, unverified=None, asks_country=False) -> dict:
        return {"session_id": s.id, "reply": reply, "cards": cards, "brain": brain, "country": s.country,
                "units": s.units, "warnings": warnings or [], "unverified_numbers": unverified or [],
                "asks_country": asks_country, "disclaimer": DISCLAIMER}


__all__ = ["Agent", "Session", "MockLLM", "SUPPORTED", "get_profile", "os"]
