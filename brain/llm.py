"""LLM back-ends: Claude API (main), Ollama (local fallback), Mock (tests).

All back-ends take the same neutral history:
  {"role": "user", "text": str}
  {"role": "assistant", "text": str, "tool_calls": [{"id", "name", "input"}], "raw": provider content (optional)}
  {"role": "tool", "results": [{"id", "name", "content": str, "is_error": bool}]}
and return a Reply(text, tool_calls, raw).
"""
from __future__ import annotations

import json
import os
import uuid
from dataclasses import dataclass, field

import httpx


class LLMError(Exception):
    def __init__(self, kind: str, message: str):
        super().__init__(message)
        self.kind = kind  # no_key | auth | network | refusal | other


@dataclass
class Reply:
    text: str = ""
    tool_calls: list = field(default_factory=list)
    raw: object = None


def _tool_defs(tools: dict) -> list[dict]:
    return [{"name": n, "description": t["description"], "input_schema": t["schema"]} for n, t in tools.items()]


# ---------------------------------------------------------------- Claude
class ClaudeLLM:
    kind = "claude"

    def __init__(self, api_key: str | None = None, model: str | None = None):
        self.api_key = api_key if api_key is not None else os.environ.get("ANTHROPIC_API_KEY", "")
        self.model = model or os.environ.get("ARIA_MODEL") or "claude-sonnet-5-5"
        self.use_fallbacks = True

    @property
    def name(self):
        return f"Claude ({self.model})"

    def available(self) -> bool:
        return bool(self.api_key.strip())

    @staticmethod
    def _messages(history: list[dict]) -> list[dict]:
        out = []
        for m in history:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                if m.get("raw") is not None and m.get("raw_kind") == "claude":
                    out.append({"role": "assistant", "content": m["raw"]})
                else:
                    content = []
                    if m.get("text"):
                        content.append({"type": "text", "text": m["text"]})
                    for c in m.get("tool_calls", []):
                        content.append({"type": "tool_use", "id": c["id"], "name": c["name"], "input": c["input"]})
                    out.append({"role": "assistant", "content": content or [{"type": "text", "text": "(no text)"}]})
            elif m["role"] == "tool":
                out.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": r["id"], "content": r["content"], "is_error": r.get("is_error", False)}
                    for r in m["results"]]})
        return out

    def chat(self, system: str, history: list[dict], tools: dict) -> Reply:
        if not self.available():
            raise LLMError("no_key", "No Claude API key set.")
        import anthropic
        client = anthropic.Anthropic(api_key=self.api_key, timeout=120, max_retries=1)
        kw = dict(model=self.model, max_tokens=16000, system=system, messages=self._messages(history),
                  tools=_tool_defs(tools))
        try:
            try:
                if self.use_fallbacks:
                    # server-side refusal fallback (routes a refused request to another model)
                    resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
                else:
                    resp = client.messages.create(**kw)
            except anthropic.BadRequestError:
                if not self.use_fallbacks:
                    raise
                self.use_fallbacks = False
                resp = client.messages.create(**kw)
        except anthropic.AuthenticationError as e:
            raise LLMError("auth", f"Claude rejected the API key: {e}")
        except (anthropic.APIConnectionError, anthropic.APITimeoutError) as e:
            raise LLMError("network", f"Cannot reach the Claude API: {e}")
        except anthropic.RateLimitError as e:
            raise LLMError("network", f"Claude rate limit: {e}")
        except anthropic.APIStatusError as e:
            raise LLMError("other", f"Claude API error {e.status_code}: {e}")
        if resp.stop_reason == "refusal":
            raise LLMError("refusal", "Claude declined this request.")
        text = "".join(b.text for b in resp.content if b.type == "text")
        calls = [{"id": b.id, "name": b.name, "input": b.input} for b in resp.content if b.type == "tool_use"]
        raw = [b.model_dump(exclude_none=True) for b in resp.content]
        return Reply(text=text, tool_calls=calls, raw=raw)

    def _plain(self, system: str, text: str) -> str:
        if not self.available():
            raise LLMError("no_key", "No Claude API key set.")
        import anthropic
        client = anthropic.Anthropic(api_key=self.api_key, timeout=60, max_retries=1)
        try:
            resp = client.messages.create(model=self.model, max_tokens=1500, system=system,
                                          messages=[{"role": "user", "content": text}])
        except anthropic.APIError as e:
            raise LLMError("other", f"Claude API error: {e}")
        return "".join(b.text for b in resp.content if b.type == "text")

    def extract_json(self, system: str, text: str, schema: dict) -> dict:
        out = self._plain(system + " JSON keys: " + ", ".join(schema["properties"]), text)
        i, j = out.find("{"), out.rfind("}")
        if i < 0 or j < i:
            raise LLMError("other", "the model did not return JSON")
        return json.loads(out[i:j + 1])

    def short_text(self, system: str, text: str) -> str:
        return self._plain(system, text)


# ---------------------------------------------------------------- Ollama
class OllamaLLM:
    kind = "ollama"

    def __init__(self, url: str | None = None, model: str | None = None, timeout: float = 300):
        self.url = (url or os.environ.get("OLLAMA_URL") or "http://localhost:11434").rstrip("/")
        self.model = model or os.environ.get("OLLAMA_MODEL") or "llama3.1"
        self.timeout = timeout

    @property
    def name(self):
        return f"Ollama ({self.model}, local)"

    def status(self) -> dict:
        try:
            r = httpx.get(f"{self.url}/api/tags", timeout=3)
            r.raise_for_status()
            models = [m["name"] for m in r.json().get("models", [])]
        except (httpx.HTTPError, ValueError):
            return {"reachable": False, "models": [], "model_installed": False}
        installed = any(m == self.model or m.split(":")[0] == self.model for m in models)
        return {"reachable": True, "models": models, "model_installed": installed}

    def available(self) -> bool:
        s = self.status()
        return s["reachable"] and s["model_installed"]

    @staticmethod
    def _messages(system: str, history: list[dict]) -> list[dict]:
        out = [{"role": "system", "content": system}]
        for m in history:
            if m["role"] == "user":
                out.append({"role": "user", "content": m["text"]})
            elif m["role"] == "assistant":
                msg = {"role": "assistant", "content": m.get("text", "")}
                if m.get("tool_calls"):
                    msg["tool_calls"] = [{"function": {"name": c["name"], "arguments": c["input"]}} for c in m["tool_calls"]]
                out.append(msg)
            elif m["role"] == "tool":
                for r in m["results"]:
                    out.append({"role": "tool", "content": r["content"], "tool_name": r["name"]})
        return out

    def chat(self, system: str, history: list[dict], tools: dict) -> Reply:
        body = {"model": self.model, "stream": False, "messages": self._messages(system, history),
                "options": {"temperature": 0},
                "tools": [{"type": "function", "function": {"name": n, "description": t["description"], "parameters": t["schema"]}}
                          for n, t in tools.items()]}
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=self.timeout)
        except httpx.HTTPError as e:
            raise LLMError("network", f"Cannot reach Ollama at {self.url}: {e}")
        if r.status_code != 200:
            raise LLMError("other", f"Ollama error {r.status_code}: {r.text[:300]}")
        msg = r.json().get("message", {})
        calls = []
        for c in msg.get("tool_calls") or []:
            f = c.get("function", {})
            args = f.get("arguments") or {}
            if isinstance(args, str):
                try:
                    args = json.loads(args)
                except ValueError:
                    args = {}
            calls.append({"id": "call_" + uuid.uuid4().hex[:10], "name": f.get("name", ""), "input": args})
        return Reply(text=msg.get("content", "") or "", tool_calls=calls)

    def _plain(self, system: str, text: str, fmt=None, timeout=None) -> str:
        body = {"model": self.model, "stream": False, "think": False, "options": {"temperature": 0},
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": text}]}
        if fmt is not None:
            body["format"] = fmt
        try:
            r = httpx.post(f"{self.url}/api/chat", json=body, timeout=timeout or self.timeout)
        except httpx.HTTPError as e:
            raise LLMError("network", f"Cannot reach Ollama at {self.url}: {e}")
        if r.status_code != 200:
            raise LLMError("other", f"Ollama error {r.status_code}: {r.text[:300]}")
        return (r.json().get("message", {}) or {}).get("content", "") or ""

    def extract_json(self, system: str, text: str, schema: dict) -> dict:
        """Structured output: Ollama fills the JSON schema (format=schema)."""
        out = self._plain(system, text, fmt=schema, timeout=120)
        try:
            return json.loads(out)
        except ValueError:
            raise LLMError("other", "the model did not return JSON")

    def short_text(self, system: str, text: str) -> str:
        return self._plain(system, text, timeout=90)


# ---------------------------------------------------------------- Mock (tests)
class MockLLM:
    """Deterministic fake LLM. `script(system, history, tools) -> Reply`."""
    kind = "mock"
    name = "Mock (test)"

    def __init__(self, script, extractor=None, noter=None):
        self.script = script
        self.calls = []
        if extractor is not None:  # only when a test gives one (otherwise the fixed parser works alone)
            self.extract_json = lambda system, text, schema: extractor(system, text, schema)
        if noter is not None:
            self.short_text = lambda system, text: noter(system, text)

    def available(self) -> bool:
        return True

    def chat(self, system, history, tools) -> Reply:
        self.calls.append({"system": system, "history": json.loads(json.dumps(history, default=str)), "tools": list(tools)})
        return self.script(system, history, tools)
