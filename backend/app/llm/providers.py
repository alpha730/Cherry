"""Raw provider calls. Return (text, tokens_in, tokens_out) or raise a ProviderError."""
from dataclasses import dataclass

import httpx
from pydantic import BaseModel

from app.core.config import get_settings
from app.llm.schema_convert import gemini_schema, openai_strict_schema


class ProviderError(RuntimeError):
    def __init__(self, provider: str, model: str, kind: str, status: int | None = None,
                 headers: dict | None = None, body: str = ""):
        super().__init__(f"{provider}:{model} {kind}" + (f" (HTTP {status})" if status else ""))
        self.provider, self.model, self.kind = provider, model, kind
        self.status, self.headers, self.body = status, headers or {}, body


@dataclass
class Completion:
    text: str
    tokens_in: int | None
    tokens_out: int | None
    finish_reason: str | None


Messages = list[dict[str, str]]  # [{"role": "system"|"user"|"assistant", "content": str}]


async def call_groq(http: httpx.AsyncClient, model: str, messages: Messages, schema: type[BaseModel],
                    max_tokens: int, temperature: float) -> Completion:
    s = get_settings()
    body = {
        "model": model,
        "messages": messages,
        "response_format": {"type": "json_schema",
                            "json_schema": {"name": schema.__name__, "strict": True,
                                            "schema": openai_strict_schema(schema)}},
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    if effort := s.groq_reasoning_effort.get(model):
        body["reasoning_effort"] = effort
    try:
        r = await http.post(f"{s.groq_base_url}/chat/completions", json=body,
                            headers={"Authorization": f"Bearer {s.groq_api_key}"}, timeout=s.llm_timeout_s)
    except httpx.TimeoutException:
        raise ProviderError("groq", model, "timeout")
    except httpx.HTTPError as e:
        raise ProviderError("groq", model, f"network {type(e).__name__}")
    if r.status_code != 200:
        raise ProviderError("groq", model, "http", r.status_code, dict(r.headers), r.text[:2000])
    d = r.json()
    ch = d["choices"][0]
    u = d.get("usage") or {}
    return Completion(ch["message"].get("content") or "", u.get("prompt_tokens"), u.get("completion_tokens"),
                      ch.get("finish_reason"))


async def call_gemini(http: httpx.AsyncClient, model: str, messages: Messages, schema: type[BaseModel],
                      max_tokens: int, temperature: float) -> Completion:
    s = get_settings()
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [m for m in messages if m["role"] != "system"]
    no_sys = any(model.startswith(p) for p in s.llm_no_system_instruction_prefixes)
    contents = []
    for i, m in enumerate(turns):
        text = m["content"]
        if no_sys and i == 0 and system:
            text = f"{system}\n\n{text}"
        contents.append({"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": text}]})
    body: dict = {
        "contents": contents,
        "generationConfig": {"responseMimeType": "application/json", "responseSchema": gemini_schema(schema),
                             "maxOutputTokens": max_tokens, "temperature": temperature},
    }
    if system and not no_sys:
        body["systemInstruction"] = {"parts": [{"text": system}]}
    try:
        r = await http.post(f"{s.gemini_base_url}/models/{model}:generateContent", json=body,
                            headers={"x-goog-api-key": s.gemini_api_key}, timeout=s.llm_timeout_s)
    except httpx.TimeoutException:
        raise ProviderError("gemini", model, "timeout")
    except httpx.HTTPError as e:
        raise ProviderError("gemini", model, f"network {type(e).__name__}")
    if r.status_code != 200:
        raise ProviderError("gemini", model, "http", r.status_code, dict(r.headers), r.text[:2000])
    d = r.json()
    cands = d.get("candidates") or []
    if not cands:
        raise ProviderError("gemini", model, f"no candidates ({d.get('promptFeedback')})", 200, body=str(d)[:2000])
    parts = (cands[0].get("content") or {}).get("parts") or []
    text = "".join(p.get("text", "") for p in parts if not p.get("thought"))
    u = d.get("usageMetadata") or {}
    out = (u.get("candidatesTokenCount") or 0) + (u.get("thoughtsTokenCount") or 0)
    return Completion(text, u.get("promptTokenCount"), out or None, cands[0].get("finishReason"))


class PaidModelRefused(ProviderError):
    """Raised before any request is sent: only ':free' OpenRouter models may ever be called."""


def assert_free_openrouter_model(model: str) -> None:
    s = get_settings()
    family = model.split("/", 1)[0].lower()
    if not model.endswith(":free"):
        raise PaidModelRefused("openrouter", model, "refused: model id does not end in ':free' (paid usage is blocked)")
    if family not in s.openrouter_allowed_families:
        raise PaidModelRefused("openrouter", model, f"refused: family '{family}' is not in openrouter_allowed_families")


async def call_openrouter(http: httpx.AsyncClient, model: str, messages: Messages, schema: type[BaseModel],
                          max_tokens: int, temperature: float) -> Completion:
    """Emergency-only last fallback. Hard guard: refuses any model id not ending in ':free' (or outside the
    allowed families) before sending anything. Structured output via a forced tool call (no strict JSON);
    the router's Pydantic validation + one repair retry handle the rest."""
    assert_free_openrouter_model(model)
    s = get_settings()
    body = {
        "model": model,
        "messages": messages,
        "tools": [{"type": "function", "function": {
            "name": "submit_answer", "description": f"Submit the {schema.__name__} answer.",
            "parameters": openai_strict_schema(schema)}}],
        "tool_choice": {"type": "function", "function": {"name": "submit_answer"}},
        "max_tokens": max_tokens,
        "temperature": temperature,
        # never let OpenRouter route to a paid variant/provider
        "provider": {"allow_fallbacks": False, "require_parameters": True},
    }
    try:
        r = await http.post(f"{s.openrouter_base_url}/chat/completions", json=body,
                            headers={"Authorization": f"Bearer {s.openrouter_api_key}"}, timeout=s.llm_timeout_s)
    except httpx.TimeoutException:
        raise ProviderError("openrouter", model, "timeout")
    except httpx.HTTPError as e:
        raise ProviderError("openrouter", model, f"network {type(e).__name__}")
    if r.status_code != 200:
        raise ProviderError("openrouter", model, "http", r.status_code, dict(r.headers), r.text[:2000])
    d = r.json()
    if "error" in d:
        err = d["error"]
        code = err.get("code") if isinstance(err, dict) else None
        raise ProviderError("openrouter", model, "error body", code if isinstance(code, int) else 502,
                            dict(r.headers), str(err)[:2000])
    ch = d["choices"][0]
    msg = ch.get("message") or {}
    calls = msg.get("tool_calls") or []
    text = calls[0]["function"].get("arguments", "") if calls else (msg.get("content") or "")
    u = d.get("usage") or {}
    return Completion(text, u.get("prompt_tokens"), u.get("completion_tokens"), ch.get("finish_reason"))


CALLERS = {"groq": call_groq, "gemini": call_gemini, "openrouter": call_openrouter}
