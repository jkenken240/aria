"""The chat agent: one entry point `Agent.chat(session_id, text)` (Stage 2 voice will call the same function)."""
from __future__ import annotations

import os
import threading
import uuid

from engine.calcs.common import DISCLAIMER
from engine.codes.profiles import SUPPORTED, get_profile, normalize_country

from engine.calcs import ARIAError

from . import guard, house_flow
from .llm import ClaudeLLM, LLMError, MockLLM, OllamaLLM, Reply
from .prompts import system_prompt
from .tools import BRAIN_TOOLS, Context, call_tool, coerce_args, llm_tools
from .validate import check_call
from engine.calcs import CALC_TOOLS

MAX_STEPS = 8
MAX_RETRIES = 2  # extra tries with a corrected prompt when the brain misses a step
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
        self.units_user = False          # True once the user picks units (then house estimates use them)
        # whole-house estimate state (experience layer)
        self.house_facts: dict = {}
        self.house_overrides: dict = {}
        self.house_pending: dict | None = None   # assumptions shown, waiting for "use these assumptions"
        self.house_waiting = False               # asked for the country or the size
        self.house_last: dict | None = None      # last priced house estimate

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
            if units != s.units:
                s.units_user = True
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

        house = self._house(s, ctx, text)
        if house is not None:
            return house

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

    # ------------------------------------------------------------ whole-house estimates (experience layer)
    def _brain_note(self) -> tuple[object, str]:
        llms, _ = self._llms()
        llm = llms[0] if llms else None
        kind = getattr(llm, "kind", "none")
        note = ""
        if kind in ("ollama", "none", "mock"):
            note = ("(Whole-house estimates use ARIA's house estimator: fixed engine steps and the engineering "
                    "playbook. The local AI model only reads your request and explains the result, because it is too "
                    "small to plan a whole project reliably.)")
        return llm, note

    def _house_facts_units(self, s: Session, facts: dict) -> dict:
        f = house_flow.engine_facts(facts)
        if s.units_user and "units" not in f:
            f["units"] = s.units
        return f

    def _show_assumptions(self, s: Session, ctx: Context, text: str, note: str = "") -> dict:
        from engine.house import assumptions
        llm, bnote = self._brain_note()
        facts = self._house_facts_units(s, s.house_facts)
        try:
            res = assumptions(facts, s.house_overrides)
        except ARIAError as e:
            s.house_pending = None
            reply = f"I cannot set up this estimate: {e}. Please check that value and send it again."
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: house estimator")
        s.house_pending = res
        s.house_waiting = False
        s.country = res["assumptions"]["country"]
        ctx.cards.append({"type": "house_assumptions", "result": house_flow.card_payload(res),
                          "facts": facts, "overrides": dict(s.house_overrides)})
        reply = (note + "\n" if note else "") + house_flow.assumptions_text(res, bnote)
        s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
        return self._out(s, reply, ctx.cards, "rule: house estimator")

    def price_house(self, s: Session, ctx: Context, text: str = "use these assumptions") -> dict:
        from engine.house import house_estimate
        llm, bnote = self._brain_note()
        facts = self._house_facts_units(s, s.house_facts)
        try:
            r = house_estimate({"facts": facts, "overrides": s.house_overrides})
        except ARIAError as e:
            reply = f"I cannot price this house: {e}. Please fix that value in the assumptions and try again."
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: house estimator")
        s.house_last, s.house_pending = r, None
        ctx.cards.append({"type": "house_estimate", "result": house_flow.card_payload(r),
                          "facts": facts, "overrides": dict(s.house_overrides)})
        note = house_flow.engineer_note(llm, r)
        reply = house_flow.estimate_text(r, bnote) + ("\n" + note if note else "")
        s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
        return self._out(s, reply, ctx.cards, "rule: house estimator", warnings=[])

    def _house(self, s: Session, ctx: Context, text: str):
        """Return a reply if this message belongs to a whole-house estimate, else None."""
        import re as _re
        units = (s.house_pending or {}).get("assumptions", {}).get("units") or s.units
        if s.house_pending or s.house_last:
            il = house_flow.parse_item_lesson(text)
            if il:
                return self._save_item_lesson(s, ctx, text, *il)
            les = house_flow.parse_lesson(text, units)
            if les:
                return self._save_lesson(s, ctx, text, *les)
        rx0 = house_flow.extract(text)
        new_house = house_flow.is_project_request(text) and bool(
            rx0.get("length") or rx0.get("area") or rx0.get("_size_no_unit") or house_flow.has_negative_size(text))
        other_path = guard.is_code_question(text) or guard.is_calc_request(text)
        if (s.house_pending or s.house_last) and new_house:
            s.house_pending, s.house_last, s.house_waiting = None, None, False
            s.house_facts, s.house_overrides = {}, {}
        elif s.house_pending and house_flow.is_confirm(text):
            return self.price_house(s, ctx, text)
        elif (s.house_pending or s.house_last) and not (other_path and not house_flow.parse_edits(text, units) and not rx0.get("bedrooms")) and not _re.search(
                r"\b(excel|export|report|boq)\b", text, _re.I):
            facts = {k: v for k, v in rx0.items() if not k.startswith("_")}
            edits = house_flow.parse_edits(text, units)
            if set(facts) == {"country"} and not edits:
                # a country alone is not an edit: keep the assumptions and say what to do
                if s.house_pending:
                    reply = ("The assumptions are shown above. Say \"use these assumptions\" to price the house, "
                             "or tell me what to change (for example \"3 bedrooms\" or \"footing 1.5 m\").")
                    s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
                    return self._out(s, reply, ctx.cards, "rule: house estimator")
                facts = {}
            if facts or edits:
                if not s.house_pending:  # edit after pricing: reopen the assumptions
                    s.house_pending = {"assumptions": s.house_last["assumptions"]}
                    s.house_last = None
                s.house_facts.update(facts)
                for k in list(s.house_overrides):
                    if k.split(".")[0] in facts or k in facts:
                        s.house_overrides.pop(k)
                s.house_overrides.update(edits)
                return self._show_assumptions(s, ctx, text, "Updated.")
        if s.house_last and _re.search(r"\b(excel|export|report|boq)\b", text, _re.I) and not s.house_pending:
            from engine.house_excel import SHEETS, export_house
            p = export_house(s.house_last, name=s.project_name or "")
            ctx.cards.append({"type": "file", "path": str(p), "name": p.name, "sheets": SHEETS})
            reply = "The house BOQ is saved as an Excel report (" + ", ".join(SHEETS) + ")."
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: house estimator")
        if s.house_waiting:
            facts = house_flow.extract(text)
            oc = guard.only_country(text)
            if oc:
                facts["country"] = oc
            szu = _re.match(r"^\s*(in\s+)?(metres|meters|m|feet|ft)\s*[.!]?\s*$", text, _re.I)
            if szu and s.house_facts.get("_size_no_unit"):
                u = "ft" if szu.group(2).lower() in ("feet", "ft") else "m"
                a, b = s.house_facts.pop("_size_no_unit")
                facts.update(length=f"{a} {u}", width=f"{b} {u}")
            if facts:
                s.house_facts = house_flow.merge(facts, {}, s.house_facts)
                need = house_flow.missing(s.house_facts)
                if need:
                    reply = house_flow.ask_text(need, s.house_facts)
                    s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
                    return self._out(s, reply, ctx.cards, "rule: house estimator", asks_country="country" in need)
                return self._show_assumptions(s, ctx, text)
            if not (guard.is_code_question(text) or guard.is_calc_request(text)):
                reply = ("I am waiting for the house facts. " + house_flow.ask_text(
                    house_flow.missing(s.house_facts) or ["size"], s.house_facts))
                s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
                return self._out(s, reply, ctx.cards, "rule: house estimator")
        if house_flow.has_negative_size(text) and house_flow.is_project_request(text.replace("-", " ")):
            reply = ("A house size cannot be negative. Please send the length and width as positive numbers, "
                     "for example \"7 x 7 m\".")
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: house estimator")
        if s.house_last and not s.house_pending and _re.match(
                r"^\s*(add|remove|change|set|make|price of|delete|swap|replace)\b", text, _re.I) and not (
                guard.is_code_question(text) or guard.is_calc_request(text)):
            reply = ("The house is priced. To change it, say for example \"make it 9 x 11 m\", \"3 bedrooms\" or "
                     "\"footing 1.5 m\" (I will show the assumptions again), or \"remember: price of <code> is <price> "
                     "because ...\" / \"remember: add item ...\" / \"remember: remove item <code> because ...\" "
                     "to keep a correction for next time.")
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: house estimator")
        if house_flow.is_later_level(text):
            reply = ("That is a bigger project than ARIA's current experience level. ARIA now estimates 1-storey and "
                     "2-storey houses (levels 1 and 2 of 6). Duplex / row houses, commercial buildings, subdivision "
                     "packages and mid-rise buildings come in later levels. I can estimate one house unit for you now.")
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: house estimator")
        if house_flow.is_project_request(text):
            llm, _ = self._brain_note()
            rx = house_flow.extract(text)
            lf, lnote = house_flow.llm_extract(llm, text)
            s.house_facts = house_flow.merge(rx, lf, None)
            if not s.house_facts.get("country") and s.country:
                s.house_facts["country"] = s.country
            s.house_overrides = {}
            s.house_last = None
            need = house_flow.missing(s.house_facts)
            if need:
                s.house_waiting = True
                reply = house_flow.ask_text(need, s.house_facts)
                s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
                return self._out(s, reply, ctx.cards, "rule: house estimator", asks_country="country" in need)
            return self._show_assumptions(s, ctx, text, lnote)
        return None

    def _save_item_lesson(self, s: Session, ctx: Context, text: str, fields: dict, reason: str) -> dict:
        from engine.house import lessons
        a = (s.house_pending or s.house_last)["assumptions"]
        if not reason:
            reply = ("Please add the reason, so the lesson is useful next time. For example: "
                     "\"remember: remove item shower_glass because the owner supplies it\".")
        else:
            try:
                ls = lessons.add({**fields, "country": a["country"], "building_type": a["building_type"],
                                  "reason": reason})
                reply = (f"Saved lesson for {a['country']}: "
                         f"{lessons.describe(ls).replace('Applied lesson: ', '')}. I will use it next time.")
                return self._show_assumptions(s, ctx, text, reply)
            except ARIAError as e:
                reply = f"I did not save that lesson: {e}. Please check the item code and the value and try again."
        s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
        return self._out(s, reply, ctx.cards, "rule: lessons")

    def _save_lesson(self, s: Session, ctx: Context, text: str, edits: dict, reason: str) -> dict:
        from engine.house import lessons
        a = (s.house_pending or s.house_last)["assumptions"]
        if not reason:
            reply = ("Please add the reason, so the lesson is useful next time. For example: "
                     "\"remember: footing 1.5 m because the soil here is soft\".")
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: lessons")
        saved = []
        try:
            for path, val in edits.items():
                saved.append(lessons.add({"kind": "assumption", "country": a["country"], "building_type": a["building_type"],
                                          "path": path, "value": val, "reason": reason}))
        except ARIAError as e:
            reply = f"I did not save that lesson: {e}. Please check the value and try again."
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, reply, ctx.cards, "rule: lessons")
        s.house_overrides.update(edits)
        what = ", ".join(f"{x['path']} = {x['value']}" for x in saved)
        btype = "bungalows" if a["building_type"] == "bungalow" else "2-storey houses"
        note = f"Saved lesson for {a['country']} {btype}: {what} ({reason}). I will use it next time."
        return self._show_assumptions(s, ctx, text, note)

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
        outcome = {"retries": 0, "problem": None}
        for llm in llms:
            start = len(s.history)
            cards_before = len(ctx.cards)
            try:
                reply_text, outcome = self._attempt(s, ctx, llm, tools, text)
                brain_used = llm.name
                break
            except LLMError as e:
                del s.history[start:]
                del ctx.cards[cards_before:]
                note = f"{llm.name} failed ({e}). "
                if llm is llms[-1]:
                    return self._out(s, note + "No other brain is available. The calculator forms still work.",
                                     ctx.cards, "none")
                note += "Switched to the next brain."
        s.brain_name = brain_used
        return self._finish(s, ctx, text, reply_text, brain_used, note, outcome)

    # ------------------------------------------------------------ reliability: check every answer, retry
    def _attempt(self, s: Session, ctx: Context, llm, tools, user_text: str):
        """Run the tool loop, check the answer, and retry up to MAX_RETRIES times with a corrected prompt."""
        retries = 0
        while True:
            ctx.invalid_calls = 0
            ctx.failed = None
            reply = self._loop(s, ctx, llm, tools)
            problem = self._check_answer(s, ctx, user_text, reply)
            if problem is None or problem["kind"] == "invalid_calls" or retries >= MAX_RETRIES:
                return reply, {"retries": retries, "problem": problem}
            retries += 1
            ctx.retry_log.append(problem["kind"])
            s.history.append({"role": "user", "internal": True,
                              "text": f"[ARIA check, try {retries + 1} of {MAX_RETRIES + 1}] {problem['prompt']}"})

    def _check_answer(self, s: Session, ctx: Context, user_text: str, reply: str):
        if ctx.failed:
            return {"kind": "invalid_calls", "prompt": "", "detail": ctx.failed}
        # A tool was used if it ran, or if the engine rejected the input (the brain then explains the error).
        made_calc = any(c["type"] == "calc" or (c["type"] == "error" and c.get("tool") in CALC_TOOLS)
                        for c in ctx.cards)
        # A question back to the user ("Which thickness?") is fine — but only if it ends with "?" and carries
        # no number that did not come from the user ("3.8 m3. Anything else?" is a missed step).
        asks_back = reply.rstrip().endswith("?") and not self._unverified(s, ctx, user_text, reply)
        if guard.is_calc_request(user_text) and not made_calc and not asks_back:
            hint = guard.suggest_tool(user_text)
            which = (f"Call the tool '{hint[0]}' now (example input: {hint[1]}), using the user's own sizes and units. "
                     if hint else "Call the correct tool now, with every dimension and its unit. ")
            return {"kind": "missed_tool", "detail": "",
                    "prompt": "You answered without using a calculation tool. ARIA never does math in text. " + which +
                              "Then explain the result using only the numbers the tool returns. "
                              "If a size or unit is missing, ask for it."}
        given = guard.asks_for_given(user_text, reply)
        if given:
            return {"kind": "asked_given", "detail": given,
                    "prompt": f"The user already gave the {given} in the message. Never ask for information the user "
                              "already gave. Use it and continue."}
        bad = self._unverified(s, ctx, user_text, reply)
        if bad:
            return {"kind": "unverified_numbers", "detail": ", ".join(bad[:12]),
                    "prompt": f"Your answer has numbers that did not come from a tool or the library: {', '.join(bad[:12])}. "
                              "Write the answer again using only numbers from the tool results. If you need a new "
                              "number, call a tool to get it."}
        if not ctx.kb_hits and not ctx.kb_misses and guard.CLAUSE_LIKE.search(reply):
            return {"kind": "invented_clause", "detail": "",
                    "prompt": "Your answer mentions a code section or clause that is not in the library search "
                              "results. Remove it. Cite only from search_code_library results."}
        if not reply.strip() or reply.strip() == "Done." and not ctx.cards:
            return {"kind": "empty", "detail": "", "prompt": "Your answer was empty. Answer the user's last message."}
        return None

    def _unverified(self, s: Session, ctx: Context, user_text: str, reply: str) -> list[str]:
        tool_payloads = [m for m in s.history if m["role"] == "tool"]
        users = [m.get("text", "") for m in s.history if m["role"] == "user" and not m.get("internal")]
        floats, strings = guard.allowed_numbers(user_text, tool_payloads, list(s.results), list(ctx.cards),
                                                s.recent(), DISCLAIMER, users)
        return guard.unverified_numbers(reply, floats, strings)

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
                raw = c.get("input") or {}
                args = coerce_args(BRAIN_TOOLS[c["name"]]["schema"], raw) if c["name"] in BRAIN_TOOLS and isinstance(raw, dict) else raw
                errs = check_call(BRAIN_TOOLS, c["name"], args)  # the same args are checked and run
                if errs:
                    # Invalid call: do not run it; tell the model exactly what is wrong so it can fix it.
                    ctx.invalid_calls += 1
                    content = ("error: invalid tool call (not run): " + "; ".join(errs[:6]) +
                               ". Fix the call and try again.")
                    results.append({"id": c["id"], "name": c["name"], "content": content, "is_error": True})
                    continue
                content, is_err = call_tool(ctx, c["name"], args)
                results.append({"id": c["id"], "name": c["name"], "content": content, "is_error": is_err})
            s.history.append({"role": "tool", "results": results})
            if ctx.invalid_calls > MAX_RETRIES:
                last = [r["content"] for r in results if r["is_error"]]
                detail = last[-1].replace("error: invalid tool call (not run): ", "").split(". Fix the call")[0] if last else ""
                ctx.failed = detail[:140] or "invalid tool calls"
                return "\n\n".join(texts)
        ctx.failed = "too many tool steps"
        return "\n\n".join(texts)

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
                    f"- {h['citation']}" for h in search["hits"])
            s.history += [{"role": "user", "text": text}, {"role": "assistant", "text": reply}]
            return self._out(s, (note + " " if note else "") + reply, ctx.cards, "rule: library only")
        out = self._run_llm(s, ctx, text, prelude=prelude)
        if note:
            out["reply"] = note + " " + out["reply"]
        return out

    def _finish(self, s, ctx, user_text, reply, brain, note, outcome=None) -> dict:
        outcome = outcome or {"retries": 0, "problem": None}
        problem = outcome.get("problem")
        fail_msg = ""
        if problem and problem["kind"] == "invalid_calls":
            fail_msg = (f"ARIA could not finish this request: the AI brain sent wrong tool inputs several times "
                        f"({problem['detail'].replace('error: ', '')}). Please say it again with all sizes and units, "
                        "or use the Calculators page.")
        elif problem and problem["kind"] in ("missed_tool", "empty"):
            fail_msg = (f"ARIA could not get a checked answer: the AI brain did not use the calculation tools after "
                        f"{outcome['retries'] + 1} tries. No numbers are shown because they could not be checked. "
                        "Please say it again with all sizes and units, or use the Calculators page.")
        if fail_msg:
            reply = fail_msg
        elif problem and problem["kind"] == "unverified_numbers":
            reply = (f"⚠ Some numbers in this answer could not be checked against the engine "
                     f"({problem['detail']}). Use only the numbers in the result cards.\n\n" + reply)
        reply = guard.clean_reply(reply)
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
        bad = self._unverified(s, ctx, user_text, reply)
        if bad:
            warnings.append("These numbers in ARIA's text did not come from the engine or the library and are "
                            "unverified: " + ", ".join(bad[:12]) + ". Use the result cards.")
        if outcome["retries"]:
            warnings.append(f"ARIA asked the AI brain to correct its answer {outcome['retries']} time(s) "
                            f"({', '.join(ctx.retry_log)}).")
        if note:
            warnings.append(note.strip())
        out = self._out(s, reply, ctx.cards, brain, warnings=warnings, unverified=bad)
        out["retries"] = outcome["retries"]
        out["check"] = "failed" if fail_msg else ("warning" if problem else "ok")
        return out

    def _out(self, s: Session, reply: str, cards, brain, warnings=None, unverified=None, asks_country=False) -> dict:
        reply = guard.clean_reply(reply)
        return {"session_id": s.id, "reply": reply, "cards": cards, "brain": brain, "country": s.country,
                "units": s.units, "warnings": warnings or [], "unverified_numbers": unverified or [],
                "asks_country": asks_country, "disclaimer": DISCLAIMER, "retries": 0, "check": "ok"}


__all__ = ["Agent", "Session", "MockLLM", "SUPPORTED", "get_profile", "os"]
