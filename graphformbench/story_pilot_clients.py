"""Native HTTP adapters for the approved pilot; historical clients stay unchanged.

No calls occur on import. Requests use environment credentials only in headers.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from datetime import datetime, timezone


MODELS = {"openai": "gpt-6.1-terra", "anthropic": "claude-haiku-5-5",
          "google": "gemini-3.8-flash"}
KEY_ENVS = {"openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY",
            "google": "GEMINI_API_KEY"}


class ProviderError(RuntimeError):
    def __init__(self, message, *, retryable=False, fatal=False):
        super().__init__(message)
        self.retryable = retryable
        self.fatal = fatal


def redact(value):
    """Remove known credential values even from an echoed provider error."""
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, str):
        for name in KEY_ENVS.values():
            secret = os.environ.get(name)
            if secret:
                value = value.replace(secret, "[REDACTED]")
    return value


def build_request(provider, messages, max_tokens=8192):
    """Return URL and credential-free payload for a fresh single-stage request."""
    model = MODELS[provider]
    if provider == "openai":
        return "https://api.openai.com/v1/chat/completions", {
            "model": model, "messages": messages, "reasoning_effort": "medium",
            "max_completion_tokens": max_tokens, "response_format": {"type": "json_object"},
            "store": False,
        }
    system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
    turns = [m for m in messages if m["role"] != "system"]
    if provider == "anthropic":
        return "https://api.anthropic.com/v1/messages", {
            "model": model, "system": system, "messages": turns, "max_tokens": max_tokens,
            "thinking": {"type": "adaptive"}, "output_config": {"effort": "medium"},
        }
    return f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent", {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "model" if m["role"] == "assistant" else "user",
                      "parts": [{"text": m["content"]}]} for m in turns],
        "generationConfig": {"maxOutputTokens": max_tokens, "responseMimeType": "application/json",
                             "thinkingConfig": {"thinkingLevel": "MEDIUM"}},
    }


def extract(provider, raw):
    """Normalize completion state and usage without accepting truncated JSON."""
    if provider == "openai":
        choices = raw.get("choices") or [{}]
        choice = choices[0]
        message = choice.get("message") or {}
        text = message.get("content") or ""
        finish = choice.get("finish_reason")
        complete = finish == "stop" and not message.get("refusal") and len(choices) == 1
        u = raw.get("usage") or {}
        usage = None if not u else {
            "input_tokens": u.get("prompt_tokens"), "output_tokens": u.get("completion_tokens"),
            "cached_input_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens", 0),
            "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens", 0),
            "cache_write_tokens": 0,
        }
    elif provider == "anthropic":
        blocks = raw.get("content") or []
        text = "".join(p.get("text", "") for p in blocks if p.get("type") == "text")
        finish = raw.get("stop_reason")
        complete = finish == "end_turn"
        u = raw.get("usage") or {}
        usage = None if not u else {
            "input_tokens": u.get("input_tokens"), "output_tokens": u.get("output_tokens"),
            "cached_input_tokens": u.get("cache_read_input_tokens", 0),
            "cache_write_tokens": u.get("cache_creation_input_tokens", 0), "reasoning_tokens": None,
        }
    else:
        candidates = raw.get("candidates") or [{}]
        c = candidates[0]
        text = "".join(p.get("text", "") for p in (c.get("content") or {}).get("parts", [])
                       if not p.get("thought"))
        finish = c.get("finishReason")
        complete = finish == "STOP" and len(candidates) == 1
        u = raw.get("usageMetadata") or {}
        usage = None if not u else {
            "input_tokens": u.get("promptTokenCount"),
            "output_tokens": (u.get("candidatesTokenCount", 0) + u.get("thoughtsTokenCount", 0)),
            "cached_input_tokens": u.get("cachedContentTokenCount", 0),
            "reasoning_tokens": u.get("thoughtsTokenCount", 0), "cache_write_tokens": 0,
        }
    return {"text": text, "finish_reason": finish, "complete": bool(complete and text.strip()),
            "usage": usage, "actual_model": raw.get("modelVersion") or raw.get("model"),
            "response_id": raw.get("responseId") or raw.get("id")}


def estimated_cost(provider, usage, day=None):
    """Estimate standard text cost; output already includes thinking, never add twice."""
    if usage is None or any(usage.get(k) is None for k in ("input_tokens", "output_tokens")):
        return None
    day = day or datetime.now(timezone.utc).date().isoformat()
    inp, out = usage["input_tokens"], usage["output_tokens"]
    cached, writes = usage.get("cached_input_tokens", 0), usage.get("cache_write_tokens", 0)
    if provider == "openai":
        cost = max(0, inp-cached)*1 + cached*.05 + writes*1.25 + out*5
    elif provider == "anthropic":
        rate = .1 if inp+cached+writes <= 100000 else .5
        cost = inp*rate + cached*rate*.1 + writes*rate*1.25 + out*rate*5
    else:
        rate = .75 if day <= "2026-12-31" else 1.5
        cost = max(0, inp-cached)*rate + cached*rate*.1 + out*rate*5
    return round(cost/1_000_000, 9)


def call(provider, payload, url, timeout=180):
    key = os.environ.get(KEY_ENVS[provider])
    if not key:
        raise ProviderError(f"Missing {KEY_ENVS[provider]}", fatal=True)
    headers = {"Content-Type": "application/json"}
    if provider == "openai":
        headers["Authorization"] = f"Bearer {key}"
    elif provider == "anthropic":
        headers.update({"x-api-key": key, "anthropic-version": "2023-06-01"})
    else:
        headers["x-goog-api-key"] = key
    request = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = redact(exc.read().decode("utf-8", errors="replace"))[:2000]
        raise ProviderError(f"{provider} HTTP {exc.code}: {body}",
                            retryable=exc.code in {408, 409, 429, 500, 502, 503, 504},
                            fatal=exc.code in {400, 401, 402, 403, 404, 405, 422}) from None
    except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
        raise ProviderError(f"{provider} transport: {redact(str(exc))}", retryable=True) from None
    except (ValueError, UnicodeError) as exc:
        raise ProviderError(f"{provider} invalid HTTP response: {type(exc).__name__}", retryable=True) from None
