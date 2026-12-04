"""Connection to the organisation's large language model.

One place decides which provider is used, holds the key (encrypted at rest), makes the call,
counts tokens, and remembers answers so an identical request is never paid for twice.
Claude is called through the official Anthropic SDK; OpenAI, OpenRouter, Gemini, Ollama and
custom gateways through their OpenAI-compatible chat endpoint."""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import time
from dataclasses import dataclass

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import config, models as m

PROVIDERS = {
    "anthropic": {"label": "Claude (Anthropic)", "kind": "anthropic", "base_url": "", "needs_key": True, "local": False,
                  "default_model": "claude-opus-5-5",
                  "models": ["claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5", "claude-fable-5-2"]},
    "openai": {"label": "ChatGPT (OpenAI)", "kind": "openai", "base_url": "https://api.openai.com/v1", "needs_key": True, "local": False,
               "default_model": "", "models": []},
    "openrouter": {"label": "OpenRouter", "kind": "openai", "base_url": "https://openrouter.ai/api/v1", "needs_key": True, "local": False,
                   "default_model": "", "models": []},
    "gemini": {"label": "Gemini (Google)", "kind": "openai", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
               "needs_key": True, "local": False, "default_model": "", "models": []},
    "ollama": {"label": "Ollama (local / on-premises)", "kind": "openai", "base_url": "http://localhost:11434/v1", "needs_key": False,
               "local": True, "default_model": "", "models": []},
    "custom": {"label": "Custom OpenAI-compatible endpoint", "kind": "openai", "base_url": "", "needs_key": False, "local": False,
               "default_model": "", "models": []},
}
# Claude models that take the server-side refusal fallback
_FALLBACK_MODELS = ("claude-opus-5-5", "claude-opus-5", "claude-fable-5-2", "claude-fable-5-1", "claude-sonnet-5-5")
SECRET_KEY = "_llm_secret"   # settings row; keys starting with "_" are never sent to the browser
TRANSPORT = None             # tests replace this with an httpx.MockTransport
ANTHROPIC_FACTORY = None     # tests replace this with a fake client factory


class LLMError(Exception):
    """The model could not be used; `str(e)` is safe to show to an administrator."""


class LLMBlocked(LLMError):
    """Policy stopped the call before anything was sent (confidential content, model switched off)."""


@dataclass
class LLMResult:
    text: str
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    latency_ms: int = 0
    cache_hit: bool = False
    model: str = ""


# ---------- key at rest ----------
def _stream(nonce: bytes, n: int) -> bytes:
    key = hashlib.sha256(("llm-key:" + config.SECRET_KEY).encode()).digest()
    out, i = b"", 0
    while len(out) < n:
        out += hmac.new(key, nonce + i.to_bytes(4, "big"), hashlib.sha256).digest()
        i += 1
    return out[:n]


def encrypt(plain: str) -> str:
    nonce = os.urandom(16)
    data = plain.encode()
    body = bytes(a ^ b for a, b in zip(data, _stream(nonce, len(data))))
    tag = hmac.new(hashlib.sha256(("llm-mac:" + config.SECRET_KEY).encode()).digest(), nonce + body, hashlib.sha256).digest()[:16]
    return base64.b64encode(nonce + tag + body).decode()


def decrypt(token: str) -> str:
    try:
        raw = base64.b64decode(token)
        nonce, tag, body = raw[:16], raw[16:32], raw[32:]
        good = hmac.new(hashlib.sha256(("llm-mac:" + config.SECRET_KEY).encode()).digest(), nonce + body, hashlib.sha256).digest()[:16]
        if not hmac.compare_digest(tag, good):
            return ""  # PMO_SECRET_KEY changed since the key was saved
        return bytes(a ^ b for a, b in zip(body, _stream(nonce, len(body)))).decode()
    except Exception:
        return ""


# ---------- configuration ----------
def settings(db: Session) -> dict:
    from ..services.core import get_settings
    cfg = dict(get_settings(db)["llm"])
    row = db.get(m.Setting, SECRET_KEY)
    cfg["api_key"] = decrypt(row.value.get("v", "")) if row and isinstance(row.value, dict) else ""
    p = PROVIDERS.get(cfg.get("provider") or "", None)
    cfg["spec"] = p
    cfg["base_url"] = (cfg.get("base_url") or (p or {}).get("base_url") or "").rstrip("/")
    cfg["model"] = cfg.get("model") or (p or {}).get("default_model") or ""
    return cfg


def public(db: Session) -> dict:
    cfg = settings(db)
    return {"provider": cfg.get("provider") or "none", "model": cfg["model"], "base_url": cfg["base_url"],
            "allow_confidential": bool(cfg.get("allow_confidential")), "key_set": bool(cfg["api_key"]),
            "key_hint": ("…" + cfg["api_key"][-4:]) if len(cfg["api_key"]) >= 8 else "", "on": is_on(db, cfg)}


def is_on(db: Session, cfg: dict | None = None) -> bool:
    cfg = cfg or settings(db)
    p = cfg.get("spec")
    if not p or not cfg["model"]:
        return False
    if p["needs_key"] and not cfg["api_key"]:
        return False
    return bool(p["kind"] == "anthropic" or cfg["base_url"])


def save(db: Session, data: dict):
    from ..services.core import set_setting
    provider = data.get("provider") or "none"
    if provider != "none" and provider not in PROVIDERS:
        raise LLMError("Unknown provider")
    set_setting(db, "llm", {"provider": provider, "model": (data.get("model") or "").strip(),
                            "base_url": (data.get("base_url") or "").strip(), "allow_confidential": bool(data.get("allow_confidential"))})
    if data.get("clear_key"):
        set_setting(db, SECRET_KEY, {"v": ""})
    elif (data.get("api_key") or "").strip():
        set_setting(db, SECRET_KEY, {"v": encrypt(data["api_key"].strip())})
    db.flush()


# ---------- provider calls ----------
def _http() -> httpx.Client:
    return httpx.Client(transport=TRANSPORT, timeout=httpx.Timeout(120, connect=15))


def _openai_chat(cfg: dict, system: str, user: str, max_tokens: int) -> LLMResult:
    headers = {"Authorization": f"Bearer {cfg['api_key']}"} if cfg["api_key"] else {}
    body = {"model": cfg["model"], "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}]}
    body["max_completion_tokens" if cfg["provider"] == "openai" else "max_tokens"] = max_tokens
    try:
        with _http() as c:
            r = c.post(f"{cfg['base_url']}/chat/completions", headers=headers, json=body)
    except httpx.TimeoutException:
        raise LLMError("The model did not answer in time.")
    except httpx.HTTPError as e:
        raise LLMError(f"Could not reach {cfg['base_url']}: {type(e).__name__}")
    if r.status_code >= 400:
        try:
            err = r.json().get("error")
            msg = err.get("message") if isinstance(err, dict) else str(err or r.text)
        except Exception:
            msg = r.text
        hint = {401: "The API key was rejected.", 403: "The key has no permission for this model.", 404: "Model or address not found.",
                429: "Rate limit or quota reached."}.get(r.status_code, "The provider returned an error.")
        raise LLMError(f"{hint} (HTTP {r.status_code}) {str(msg)[:200]}")
    try:
        j = r.json()
        text = j["choices"][0]["message"]["content"] or ""
    except Exception:
        raise LLMError("The provider answered in an unexpected format.")
    u = j.get("usage") or {}
    cached = (u.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
    return LLMResult(text=text.strip(), input_tokens=u.get("prompt_tokens") or 0, output_tokens=u.get("completion_tokens") or 0,
                     cached_tokens=cached, model=j.get("model") or cfg["model"])


def _anthropic_client(cfg: dict):
    if ANTHROPIC_FACTORY is not None:
        return ANTHROPIC_FACTORY(cfg)
    try:
        import anthropic
    except ImportError:
        raise LLMError("The Anthropic SDK is not installed on the server. Run: pip install anthropic")
    kw = {"api_key": cfg["api_key"], "timeout": 120.0}
    if cfg["base_url"]:
        kw["base_url"] = cfg["base_url"]
    return anthropic.Anthropic(**kw)


def _anthropic_chat(cfg: dict, system: str, user: str, max_tokens: int) -> LLMResult:
    import anthropic
    client = _anthropic_client(cfg)
    # max_tokens is a ceiling, not a spend: on current Claude models thinking shares it, so keep it roomy
    kw = dict(model=cfg["model"], max_tokens=max(16000, max_tokens), system=system, messages=[{"role": "user", "content": user}])
    try:
        if cfg["model"] in _FALLBACK_MODELS:
            # if a safety classifier declines, the API re-runs the request on its default fallback model
            resp = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
        else:
            resp = client.messages.create(**kw)
    except anthropic.AuthenticationError:
        raise LLMError("The API key was rejected. (HTTP 401)")
    except anthropic.PermissionDeniedError:
        raise LLMError("The key has no permission for this model. (HTTP 403)")
    except anthropic.NotFoundError:
        raise LLMError("Model not found. Check the model name. (HTTP 404)")
    except anthropic.RateLimitError:
        raise LLMError("Rate limit or quota reached. (HTTP 429)")
    except anthropic.APIStatusError as e:
        raise LLMError(f"The provider returned an error. (HTTP {e.status_code}) {str(e.message)[:200]}")
    except anthropic.APIConnectionError:
        raise LLMError("Could not reach the Anthropic API from this server.")
    if resp.stop_reason == "refusal":
        raise LLMError("The model declined this request.")
    text = "".join(b.text for b in resp.content if b.type == "text")
    u = resp.usage
    return LLMResult(text=text.strip(), input_tokens=u.input_tokens or 0, output_tokens=u.output_tokens or 0,
                     cached_tokens=getattr(u, "cache_read_input_tokens", 0) or 0, model=resp.model or cfg["model"])


def _call(cfg: dict, system: str, user: str, max_tokens: int) -> LLMResult:
    t = time.perf_counter()
    res = _anthropic_chat(cfg, system, user, max_tokens) if cfg["spec"]["kind"] == "anthropic" else _openai_chat(cfg, system, user, max_tokens)
    res.latency_ms = int((time.perf_counter() - t) * 1000)
    return res


def complete(db: Session, purpose: str, system: str, user: str, *, max_tokens: int = 1200, user_id: int | None = None,
             project_id: int | None = None, confidential: bool = False, cache: bool = True) -> LLMResult:
    """One model call with policy, answer cache and usage log. Raises LLMError / LLMBlocked."""
    cfg = settings(db)
    if not is_on(db, cfg):
        raise LLMBlocked("No language model is connected.")
    if confidential and not cfg["spec"]["local"] and not cfg.get("allow_confidential"):
        raise LLMBlocked("Confidential documents are not sent to an external model.")
    key = hashlib.sha256("\x1f".join([cfg["provider"], cfg["model"], purpose, system, user]).encode()).hexdigest()
    if cache:
        hit = db.get(m.LLMCache, key)
        if hit:
            db.add(m.LLMCall(user_id=user_id, project_id=project_id, purpose=purpose, provider=cfg["provider"], model=cfg["model"], cache_hit=True))
            return LLMResult(text=hit.response, cache_hit=True, model=cfg["model"])
    try:
        res = _call(cfg, system, user, max_tokens)
    except LLMError as e:
        db.add(m.LLMCall(user_id=user_id, project_id=project_id, purpose=purpose, provider=cfg["provider"], model=cfg["model"], ok=False, error=str(e)[:400]))
        raise
    db.add(m.LLMCall(user_id=user_id, project_id=project_id, purpose=purpose, provider=cfg["provider"], model=res.model or cfg["model"],
                     input_tokens=res.input_tokens, output_tokens=res.output_tokens, cached_tokens=res.cached_tokens, latency_ms=res.latency_ms))
    if cache and res.text:
        db.merge(m.LLMCache(key=key, purpose=purpose, response=res.text))
    return res


_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.I)


def parse_json(text: str):
    """Models wrap JSON in prose or code fences; take the outermost object."""
    t = _FENCE.sub("", (text or "").strip())
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        a, b = t.find("{"), t.rfind("}")
        if a >= 0 and b > a:
            return json.loads(t[a:b + 1])
        raise


def complete_json(db: Session, purpose: str, system: str, user: str, **kw) -> dict:
    res = complete(db, purpose, system + "\nReturn one JSON object only. No prose, no code fences.", user, **kw)
    try:
        data = parse_json(res.text)
    except Exception:
        raise LLMError("The model did not return valid JSON.")
    if not isinstance(data, dict):
        raise LLMError("The model did not return a JSON object.")
    return data


# ---------- administration ----------
def test(db: Session) -> dict:
    """A real round trip to the configured model. Never cached."""
    cfg = settings(db)
    if not cfg.get("spec"):
        return {"ok": False, "error": "Choose a provider first."}
    if not cfg["model"]:
        return {"ok": False, "error": "Enter a model name."}
    if cfg["spec"]["needs_key"] and not cfg["api_key"]:
        return {"ok": False, "error": "Enter the API key."}
    try:
        res = complete(db, "connection_test", "You are a connectivity check.", "Reply with the single word: OK", max_tokens=64, cache=False)
    except LLMError as e:
        return {"ok": False, "error": str(e), "provider": cfg["provider"], "model": cfg["model"]}
    return {"ok": True, "reply": res.text[:120], "latency_ms": res.latency_ms, "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens, "provider": cfg["provider"], "model": res.model or cfg["model"]}


def list_models(db: Session) -> list[str]:
    cfg = settings(db)
    p = cfg.get("spec")
    if not p:
        raise LLMError("Choose a provider first.")
    if p["kind"] == "anthropic":
        if not cfg["api_key"]:
            return p["models"]
        try:
            return [x.id for x in _anthropic_client(cfg).models.list(limit=100)] or p["models"]
        except Exception:
            return p["models"]
    headers = {"Authorization": f"Bearer {cfg['api_key']}"} if cfg["api_key"] else {}
    try:
        with _http() as c:
            r = c.get(f"{cfg['base_url']}/models", headers=headers)
        r.raise_for_status()
        return sorted(x["id"] for x in r.json().get("data", []) if x.get("id"))
    except Exception as e:
        raise LLMError(f"Could not read the model list: {type(e).__name__}")


def usage(db: Session) -> dict:
    rows = db.execute(select(m.LLMCall.purpose, func.count(), func.sum(m.LLMCall.input_tokens), func.sum(m.LLMCall.output_tokens),
                             func.sum(m.LLMCall.cached_tokens)).group_by(m.LLMCall.purpose)).all()
    hits = dict(db.execute(select(m.LLMCall.purpose, func.count()).where(m.LLMCall.cache_hit).group_by(m.LLMCall.purpose)).all())
    fails = dict(db.execute(select(m.LLMCall.purpose, func.count()).where(m.LLMCall.ok.is_(False)).group_by(m.LLMCall.purpose)).all())
    by = [{"purpose": r[0], "calls": r[1], "input_tokens": int(r[2] or 0), "output_tokens": int(r[3] or 0), "cached_tokens": int(r[4] or 0),
           "cache_hits": hits.get(r[0], 0), "failed": fails.get(r[0], 0)} for r in rows]
    last = [{"at": c.created_at, "purpose": c.purpose, "model": c.model, "input_tokens": c.input_tokens, "output_tokens": c.output_tokens,
             "latency_ms": c.latency_ms, "ok": c.ok, "cache_hit": c.cache_hit, "error": c.error}
            for c in db.scalars(select(m.LLMCall).order_by(m.LLMCall.id.desc()).limit(25))]
    return {"by_purpose": sorted(by, key=lambda x: -(x["input_tokens"] + x["output_tokens"])), "recent": last,
            "total_input": sum(x["input_tokens"] for x in by), "total_output": sum(x["output_tokens"] for x in by),
            "calls": sum(x["calls"] for x in by), "cache_hits": sum(x["cache_hits"] for x in by)}
