"""
Multi-Provider LLM Engine with On-Demand Switching, Health Ping, Observability & Automatic Failover
Supports:
1. Groq Cloud API (Llama 3.3 70B, Llama 3.1 8B, Mixtral 8x7B)
2. Google AI Studio / Gemini API (Gemini 2.0 Flash, Gemini 1.5 Pro, Gemini 1.5 Flash)
3. Mistral AI (mistral-small-latest, mistral-large-latest, codestral-latest)
4. NVIDIA NIM API (z-ai/glm-5.3-flash, meta/llama-3.3-70b-instruct, mistralai/mistral-large-2-instruct)
5. Ollama Local Daemon (Local on-device inference)
6. Autonomous Quantitative Rule Engine (Zero external keys required)
"""

import json
import logging
import re
import time
from typing import Any, Dict, List, Optional
import requests
import yfinance as yf

from src.core.config import (
    CLOUDFLARE_ACCOUNT_ID,
    CLOUDFLARE_API_TOKEN,
    GEMINI_API_KEY,
    GROQ_API_KEY,
    MISTRAL_API_KEY,
    NVIDIA_API_KEY,
    OLLAMA_BASE_URL,
    SP500_MAP,
)
from src.data.market import compute_indicators
from src.llm.tracer import LLMTracer

logger = logging.getLogger("LLMManager")


class LLMManager:
    """
    Manages multi-provider LLM inference with automatic failover,
    observability trace logging, and on-demand health testing.
    """

    GROQ_MODELS = [
        {"id": "openai/gpt-oss-120b", "name": "Groq: GPT-OSS 120B (Recommended / Deep Reasoning)", "context": 131072},
        {"id": "openai/gpt-oss-20b", "name": "Groq: GPT-OSS 20B (Ultra Fast)", "context": 131072},
        {"id": "qwen/qwen3.8-27b", "name": "Groq: Qwen 3.8 27B (High Precision)", "context": 131072},
        {"id": "allam-2-7b", "name": "Groq: Allam 2 7B (High Volume / 7K RPD)", "context": 32768}
    ]

    GEMINI_MODELS = [
        {"id": "gemini-4-hydrogen", "name": "Google Gemini 4 Hydrogen (Recommended / Ultra Fast)", "context": 1048576},
        {"id": "gemini-3-flash-preview", "name": "Google Gemini 3 Flash Preview (Recommended / Free Tier)", "context": 1048576},
        {"id": "gemini-flash-latest", "name": "Google Gemini Flash Latest", "context": 1048576},
        {"id": "gemini-2.5-flash-lite", "name": "Google Gemini 2.5 Flash Lite", "context": 1048576},
        {"id": "gemma-4-31b-it", "name": "Google Gemma 4 31B IT", "context": 131072}
    ]

    _MODEL_COOLDOWNS: Dict[str, float] = {}

    MISTRAL_MODELS = [
        {"id": "codestral-latest", "name": "Mistral: Codestral Latest (Code & Quant / Recommended)", "context": 256000},
        {"id": "ministral-8b-latest", "name": "Mistral: Ministral 8B (Fast)", "context": 128000},
        {"id": "ministral-3b-latest", "name": "Mistral: Ministral 3B (Lightweight)", "context": 128000}
    ]

    NVIDIA_MODELS = [
        {"id": "z-ai/glm-5.3-flash", "name": "NVIDIA: GLM 5.3 Flash (Ultra Fast)", "context": 128000},
        {"id": "meta/llama-3.3-70b-instruct", "name": "NVIDIA: Llama 3.3 70B Instruct", "context": 128000},
        {"id": "mistralai/mistral-large-2-instruct", "name": "NVIDIA: Mistral Large 2", "context": 128000}
    ]

    CLOUDFLARE_MODELS = [
        {"id": "@cf/meta/llama-3.1-70b-instruct", "name": "Cloudflare: Llama 3.1 70B Instruct (Institutional)", "context": 131072},
        {"id": "@cf/meta/llama-3.1-8b-instruct", "name": "Cloudflare: Llama 3.1 8B Instruct (Ultra Fast ~390ms)", "context": 131072},
        {"id": "@cf/mistral/mistral-7b-instruct-v0.1", "name": "Cloudflare: Mistral 7B Instruct", "context": 32768},
        {"id": "@cf/moonshotai/kimi-k2.7-code", "name": "Cloudflare: Moonshot Kimi K2.7 Code", "context": 131072},
    ]

    @classmethod
    def ping_provider(
        cls,
        provider: str,
        model: Optional[str] = None,
        api_key: Optional[str] = None,
        base_url: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Sends a single lightweight ping request to verify provider connectivity on demand.
        Triggered ONLY when user selects/switches a provider in settings.
        """
        provider = provider.lower().strip()
        start_time = time.time()

        if provider == "quant":
            return {
                "status": "LIVE",
                "latency_ms": 1,
                "provider": "Quantitative Rule Engine",
                "model": "rule-based-v3",
                "message": "Autonomous engine is active and ready with zero API keys required."
            }

        elif provider == "groq":
            key = (api_key or GROQ_API_KEY).strip()
            if not key:
                return {
                    "status": "DOWN",
                    "latency_ms": 0,
                    "provider": "Groq Cloud",
                    "error": "Missing Groq API Key. Enter key in settings or set GROQ_API_KEY env."
                }

            headers = {
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json"
            }
            mod = model or "openai/gpt-oss-120b"
            payload = {
                "model": mod,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 5
            }
            try:
                res = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload, timeout=5)
                latency = int((time.time() - start_time) * 1000)
                if res.status_code == 200:
                    return {
                        "status": "LIVE",
                        "latency_ms": latency,
                        "provider": "Groq Cloud",
                        "model": mod,
                        "message": f"Connected to Groq Cloud ({latency}ms latency)."
                    }
                else:
                    return {
                        "status": "DOWN",
                        "latency_ms": latency,
                        "provider": "Groq Cloud",
                        "error": f"HTTP {res.status_code}: {res.text[:120]}"
                    }
            except Exception as e:
                return {"status": "DOWN", "latency_ms": int((time.time() - start_time) * 1000), "provider": "Groq Cloud", "error": str(e)}

        elif provider in ("gemini", "google"):
            key = (api_key or GEMINI_API_KEY).strip()
            if not key:
                return {
                    "status": "DOWN",
                    "latency_ms": 0,
                    "provider": "Google AI Studio",
                    "error": "Missing Gemini API Key. Enter key in settings or set GEMINI_API_KEY env."
                }
            mod = model or "gemini-3-flash-preview"
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent?key={key}"
            payload = {"contents": [{"parts": [{"text": "ping"}]}], "generationConfig": {"maxOutputTokens": 5}}
            try:
                res = requests.post(url, json=payload, timeout=8)
                latency = int((time.time() - start_time) * 1000)
                if res.status_code == 200:
                    return {
                        "status": "LIVE",
                        "latency_ms": latency,
                        "provider": "Google AI Studio",
                        "model": mod,
                        "message": f"Connected to Google AI Studio ({latency}ms latency)."
                    }
                else:
                    return {"status": "DOWN", "latency_ms": latency, "provider": "Google AI Studio", "error": f"HTTP {res.status_code}: {res.text[:120]}"}
            except Exception as e:
                return {"status": "DOWN", "latency_ms": int((time.time() - start_time) * 1000), "provider": "Google AI Studio", "error": str(e)}

        elif provider == "mistral":
            key = (api_key or MISTRAL_API_KEY).strip()
            if not key:
                return {
                    "status": "DOWN",
                    "latency_ms": 0,
                    "provider": "Mistral AI",
                    "error": "Missing Mistral API Key. Enter key in settings or set MISTRAL_API_KEY env."
                }
            mod = model or "codestral-latest"
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            payload = {
                "model": mod,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 5
            }
            try:
                res = requests.post("https://api.mistral.ai/v1/chat/completions", headers=headers, json=payload, timeout=5)
                latency = int((time.time() - start_time) * 1000)
                if res.status_code == 200:
                    return {
                        "status": "LIVE",
                        "latency_ms": latency,
                        "provider": "Mistral AI",
                        "model": mod,
                        "message": f"Connected to Mistral AI ({latency}ms latency)."
                    }
                else:
                    return {"status": "DOWN", "latency_ms": latency, "provider": "Mistral AI", "error": f"HTTP {res.status_code}: {res.text[:120]}"}
            except Exception as e:
                return {"status": "DOWN", "latency_ms": int((time.time() - start_time) * 1000), "provider": "Mistral AI", "error": str(e)}

        elif provider == "nvidia":
            key = (api_key or NVIDIA_API_KEY).strip()
            if not key:
                return {
                    "status": "DOWN",
                    "latency_ms": 0,
                    "provider": "NVIDIA NIM",
                    "error": "Missing NVIDIA API Key. Enter key in settings or set NVIDIA_API_KEY env."
                }
            headers = {"Authorization": f"Bearer {key}", "Content-Type": "application/json"}
            payload = {
                "model": model or "z-ai/glm-5.3-flash",
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 2
            }
            try:
                res = requests.post("https://integrate.api.nvidia.com/v1/chat/completions", headers=headers, json=payload, timeout=4)
                latency = int((time.time() - start_time) * 1000)
                if res.status_code == 200:
                    return {
                        "status": "LIVE",
                        "latency_ms": latency,
                        "provider": "NVIDIA NIM",
                        "model": model or "z-ai/glm-5.3-flash",
                        "message": f"Connected to NVIDIA NIM API ({latency}ms latency)."
                    }
                else:
                    return {"status": "DOWN", "latency_ms": latency, "provider": "NVIDIA NIM", "error": f"HTTP {res.status_code}: {res.text[:120]}"}
            except Exception as e:
                return {"status": "DOWN", "latency_ms": int((time.time() - start_time) * 1000), "provider": "NVIDIA NIM", "error": str(e)}

        elif provider == "ollama":
            url = (base_url or OLLAMA_BASE_URL).rstrip("/")
            try:
                res = requests.get(f"{url}/api/tags", timeout=2)
                latency = int((time.time() - start_time) * 1000)
                if res.status_code == 200:
                    models = [m.get("name") for m in res.json().get("models", [])]
                    return {
                        "status": "LIVE",
                        "latency_ms": latency,
                        "provider": "Ollama Local",
                        "models": models,
                        "message": f"Ollama is running locally ({len(models)} models installed)."
                    }
                else:
                    return {"status": "DOWN", "latency_ms": latency, "provider": "Ollama Local", "error": f"Ollama returned HTTP {res.status_code}"}
            except Exception:
                return {
                    "status": "DOWN",
                    "latency_ms": int((time.time() - start_time) * 1000),
                    "provider": "Ollama Local",
                    "error": f"Could not connect to Ollama at {url}. Make sure ollama daemon is running."
                }

        elif provider in ("cloudflare", "cf", "workers-ai"):
            tok = (api_key or CLOUDFLARE_API_TOKEN).strip()
            acct = (base_url or CLOUDFLARE_ACCOUNT_ID).strip()
            if not tok:
                return {
                    "status": "DOWN",
                    "latency_ms": 0,
                    "provider": "Cloudflare Workers AI",
                    "error": "Missing Cloudflare API Token. Enter token in .env (CLOUDFLARE_API_TOKEN)."
                }
            mod = model or "@cf/moonshotai/kimi-k2.7-code"
            url = f"https://api.cloudflare.com/client/v4/accounts/{acct}/ai/run/{mod}"
            headers = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json"}
            payload = {"messages": [{"role": "user", "content": "ping"}], "max_tokens": 5}
            try:
                res = requests.post(url, headers=headers, json=payload, timeout=8)
                latency = int((time.time() - start_time) * 1000)
                if res.status_code == 200:
                    return {
                        "status": "LIVE",
                        "latency_ms": latency,
                        "provider": "Cloudflare Workers AI",
                        "model": mod,
                        "message": f"Connected to Cloudflare Workers AI ({latency}ms latency)."
                    }
                else:
                    return {"status": "DOWN", "latency_ms": latency, "provider": "Cloudflare Workers AI", "error": f"HTTP {res.status_code}: {res.text[:120]}"}
            except Exception as e:
                return {"status": "DOWN", "latency_ms": int((time.time() - start_time) * 1000), "provider": "Cloudflare Workers AI", "error": str(e)}

        return {"status": "DOWN", "latency_ms": 0, "provider": provider, "error": f"Unknown provider: {provider}"}

    @classmethod
    def get_models_catalog(cls) -> Dict[str, Any]:
        """Returns catalog of models and detects local Ollama models on demand."""
        ollama_models = []
        try:
            res = requests.get(f"{OLLAMA_BASE_URL.rstrip('/')}/api/tags", timeout=1)
            if res.status_code == 200:
                for m in res.json().get("models", []):
                    ollama_models.append({"id": m.get("name"), "name": f"Ollama: {m.get('name')}", "context": 8192})
        except Exception:
            pass

        return {
            "groq": cls.GROQ_MODELS,
            "gemini": cls.GEMINI_MODELS,
            "mistral": cls.MISTRAL_MODELS,
            "nvidia": cls.NVIDIA_MODELS,
            "cloudflare": cls.CLOUDFLARE_MODELS,
            "ollama": ollama_models,
            "has_groq_key": bool(GROQ_API_KEY),
            "has_gemini_key": bool(GEMINI_API_KEY),
            "has_mistral_key": bool(MISTRAL_API_KEY),
            "has_nvidia_key": bool(NVIDIA_API_KEY),
            "has_cloudflare_key": bool(CLOUDFLARE_API_TOKEN),
            "ollama_available": len(ollama_models) > 0
        }

    @classmethod
    def generate(
        cls,
        prompt: str,
        system_prompt: str,
        preferred_provider: str = "groq",
        model: Optional[str] = None,
        groq_api_key: Optional[str] = None,
        gemini_api_key: Optional[str] = None,
        mistral_api_key: Optional[str] = None,
        nvidia_api_key: Optional[str] = None,
        ollama_base_url: Optional[str] = None,
        cloudflare_api_token: Optional[str] = None,
        cloudflare_account_id: Optional[str] = None,
        symbol: Optional[str] = "AAPL",
        temperature: float = 0.3,
        max_tokens: int = 1500,
        messages: Optional[List[Dict[str, str]]] = None,
        strict_llm: bool = False,
        max_retries: int = 2
    ) -> Dict[str, Any]:
        """
        Executes generation using preferred provider with rate-limit cooldown awareness,
        multi-model/multi-provider failover, and trace logging.
        If strict_llm=True, waits out transient 429/503 cooldowns and raises on hard failure
        rather than returning rule-based fallback prose.
        """
        prov = (preferred_provider or "groq").lower().strip()
        if prov == "groq":
            mod = model or "openai/gpt-oss-120b"
        elif prov in ("gemini", "google"):
            mod = model or "gemini-flash-lite-latest"
        elif prov in ("cloudflare", "cf", "workers-ai"):
            mod = model or "@cf/meta/llama-3.1-8b-instruct"
        elif prov == "mistral":
            mod = model or "codestral-latest"
        elif prov == "nvidia":
            mod = model or "z-ai/glm-5.3-flash"
        elif prov == "ollama":
            mod = model or "fingpt:8b"
        else:
            mod = model or "fingpt:8b"

        g_key = groq_api_key or GROQ_API_KEY
        gem_key = gemini_api_key or GEMINI_API_KEY
        m_key = mistral_api_key or MISTRAL_API_KEY
        nv_key = nvidia_api_key or NVIDIA_API_KEY
        ol_url = ollama_base_url or OLLAMA_BASE_URL
        cf_tok = cloudflare_api_token or CLOUDFLARE_API_TOKEN
        cf_acct = cloudflare_account_id or CLOUDFLARE_ACCOUNT_ID

        # Build prioritized execution pool with cross-provider failover
        pool: List[tuple] = [(prov, mod)]
        fallback_pool = [
            ("gemini", "gemini-flash-lite-latest"),
            ("gemini", "gemini-3.5-flash-lite"),
            ("groq", "openai/gpt-oss-120b"),
            ("groq", "openai/gpt-oss-20b"),
            ("groq", "qwen/qwen3.8-27b"),
            ("ollama", "fingpt:8b"),
            ("ollama", "qwen2.5:7b"),
            ("ollama", "llama3.1:8b"),
            ("ollama", "qwen3.5:4b"),
        ]

        for pair in fallback_pool:
            if pair not in pool:
                pool.append(pair)

        last_error = "No external providers configured"
        attempts = max(10, max_retries + 1) if strict_llm else 1

        for attempt in range(attempts):
            now_ts = time.time()
            tried_any = False
            min_cooldown_remaining = None

            # On attempt >= 3, proactively clear transient Groq cooldowns (< 10s) to retry quickly
            if attempt >= 3:
                for cand_prov, cand_mod in pool:
                    if cand_prov == "groq":
                        pk = f"{cand_prov}:{cand_mod}"
                        if cls._MODEL_COOLDOWNS.get(pk, 0.0) - now_ts < 10.0:
                            cls._MODEL_COOLDOWNS.pop(pk, None)

            for idx, (cand_prov, cand_mod) in enumerate(pool):
                # Skip providers without credentials
                if cand_prov == "groq" and not g_key:
                    continue
                if cand_prov in ("gemini", "google") and not gem_key:
                    continue
                if cand_prov in ("mistral",) and not m_key:
                    continue
                if cand_prov == "nvidia" and not nv_key:
                    continue
                if cand_prov in ("cloudflare", "cf", "workers-ai") and (not cf_tok or not cf_acct):
                    continue

                pool_key = f"{cand_prov}:{cand_mod}"
                cooldown_until = cls._MODEL_COOLDOWNS.get(pool_key, 0.0)
                if now_ts < cooldown_until:
                    rem = cooldown_until - now_ts
                    # Only transient rate-limit cooldowns (< 120s) should influence retry sleep, NOT hours-long circuit breakers!
                    if rem < 120.0:
                        if min_cooldown_remaining is None or rem < min_cooldown_remaining:
                            min_cooldown_remaining = rem
                    continue

                tried_any = True
                res = cls._try_provider(
                    provider=cand_prov,
                    model=cand_mod,
                    prompt=prompt,
                    system_prompt=system_prompt,
                    groq_key=g_key,
                    gemini_key=gem_key,
                    mistral_key=m_key,
                    nvidia_key=nv_key,
                    ollama_url=ol_url,
                    cloudflare_token=cf_tok,
                    cloudflare_account=cf_acct,
                    symbol=symbol,
                    temperature=temperature,
                    max_tokens=max_tokens,
                    messages=messages
                )
                if res and not res.get("error"):
                    is_failover = idx > 0 or attempt > 0
                    if is_failover:
                        logger.info(f"LLM generation succeeded via {cand_prov} ({cand_mod}) [attempt {attempt+1}].")
                    return {
                        "response": res["content"],
                        "provider": res["provider_name"],
                        "model": cand_mod,
                        "failover": is_failover,
                        "failover_from": prov if is_failover else None
                    }

                err = (res or {}).get("error", "Unknown error")
                last_error = err
                # Apply smart circuit breaker for hard quota exhaustion vs transient cooldown
                err_lower = err.lower()
                if "neuron" in err_lower or "allocation" in err_lower or "daily free" in err_lower:
                    # Cloudflare daily neuron exhaustion - circuit break for 12 hours
                    cls._MODEL_COOLDOWNS[pool_key] = time.time() + 43200.0
                    logger.warning(f"Provider {cand_prov}:{cand_mod} hit daily neuron quota ({err[:75]}). Circuit breaking for 12 hours.")
                elif cand_prov != "gemini" and ("exceeded your current quota" in err_lower or "subscription" in err_lower or "billing_no_api_budget" in err_lower):
                    # Hard billing/quota wall - circuit break for 2 hours
                    cls._MODEL_COOLDOWNS[pool_key] = time.time() + 7200.0
                    logger.warning(f"Provider {cand_prov}:{cand_mod} hit account quota/billing wall ({err[:75]}). Circuit breaking for 2 hours.")
                elif "tokens per day" in err_lower or "tpd" in err_lower:
                    # Daily token quota exhausted - circuit break for 12 hours
                    cls._MODEL_COOLDOWNS[pool_key] = time.time() + 43200.0
                    logger.warning(f"Provider {cand_prov}:{cand_mod} hit daily tokens per day (TPD) quota ({err[:75]}). Circuit breaking for 12 hours.")
                elif "429" in err or "rate" in err_lower or "resource_exhausted" in err_lower:
                    retry_sec = float((res or {}).get("retry_after") or (12.0 if cand_prov == "gemini" else 2.0))
                    cls._MODEL_COOLDOWNS[pool_key] = time.time() + max(0.6, retry_sec + 0.1)
                elif "503" in err or "502" in err or "timeout" in err_lower:
                    cls._MODEL_COOLDOWNS[pool_key] = time.time() + 5.0

                if idx == 0:
                    logger.warning(f"Preferred provider {prov}/{mod} failed ({err}). Trying backup models...")

            if strict_llm and attempt < attempts - 1:
                sleep_s = min(6.0, max(1.0, (min_cooldown_remaining or 1.5) + 0.2))
                logger.info(f"All LLM pool candidates cooled down or busy. Waiting {sleep_s:.1f}s before retry {attempt+2}/{attempts}...")
                time.sleep(sleep_s)
            else:
                break

        if strict_llm:
            if not tried_any and min_cooldown_remaining is not None:
                last_error = f"All models currently in rate-limit cooldown ({min_cooldown_remaining:.1f}s remaining)"
            raise RuntimeError(f"Strict LLM execution failed across all providers/retries: {last_error}")

        # 3. Non-strict UI fallback: Autonomous Quantitative Rule Engine
        logger.info("All external LLM providers unavailable. Activating Autonomous Quant Rule Engine.")
        quant_content = cls._generate_quant_response(prompt, symbol)
        LLMTracer.record_trace(
            provider="Quantitative Rule Engine",
            model="rule-based-v3",
            latency_ms=1,
            prompt=prompt,
            response=quant_content,
            status="SUCCESS",
            symbol=symbol
        )
        return {
            "response": quant_content,
            "provider": "Quantitative Rule Engine (Zero-Key Fallback)",
            "model": "rule-based-v3",
            "failover": True,
            "failover_from": prov
        }

    @classmethod
    def _build_openai_messages(
        cls,
        system_prompt: str,
        prompt: str,
        messages: Optional[List[Dict[str, str]]] = None
    ) -> List[Dict[str, str]]:
        """Builds clean OpenAI-style messages list supporting optional multi-turn history."""
        out = [{"role": "system", "content": system_prompt}]
        if messages:
            for m in messages:
                role = m.get("role", "user")
                if role not in ("user", "assistant", "system"):
                    role = "user"
                out.append({"role": role, "content": str(m.get("content", ""))})
        if prompt:
            out.append({"role": "user", "content": prompt})
        return out

    @classmethod
    def _try_provider(
        cls,
        provider: str,
        model: Optional[str],
        prompt: str,
        system_prompt: str,
        groq_key: str,
        gemini_key: str,
        mistral_key: str,
        nvidia_key: str,
        ollama_url: str,
        cloudflare_token: str = "",
        cloudflare_account: str = "",
        symbol: Optional[str] = None,
        temperature: float = 0.3,
        max_tokens: int = 1500,
        messages: Optional[List[Dict[str, str]]] = None
    ) -> Optional[Dict[str, Any]]:
        """Invokes a specific provider and records trace."""
        start_t = time.time()
        trace_prompt = prompt or (messages[-1].get("content", "") if messages else "")
        try:
            if provider == "groq":
                if not groq_key:
                    return {"error": "No Groq API key"}
                mod = model or "openai/gpt-oss-120b"
                headers = {"Authorization": f"Bearer {groq_key}", "Content-Type": "application/json"}
                msg_list = cls._build_openai_messages(system_prompt, prompt, messages)
                payload = {
                    "model": mod,
                    "messages": msg_list,
                    "temperature": temperature,
                    "max_tokens": max_tokens
                }
                res = requests.post("https://api.groq.com/openai/v1/chat/completions", headers=headers, json=payload, timeout=18)
                latency = int((time.time() - start_t) * 1000)
                if res.status_code == 200:
                    msg_obj = res.json()["choices"][0]["message"]
                    content = (msg_obj.get("content") or "").strip()
                    if not content and msg_obj.get("reasoning"):
                        content = str(msg_obj.get("reasoning")).strip()
                    LLMTracer.record_trace("Groq Cloud", mod, latency, trace_prompt, content, "SUCCESS", symbol)
                    return {"content": content, "provider_name": "Groq Cloud"}
                retry_after = None
                # Prioritize x-ratelimit-reset-tokens: Groq TPM token bucket resets in ms or < 3s,
                # whereas retry-after header reports an overly conservative 20-30s window.
                if res.headers.get("x-ratelimit-reset-tokens"):
                    try:
                        raw_rst = str(res.headers.get("x-ratelimit-reset-tokens")).strip()
                        if raw_rst.endswith("ms"):
                            retry_after = max(0.3, float(raw_rst[:-2]) / 1000.0)
                        elif raw_rst.endswith("s"):
                            retry_after = max(0.4, float(raw_rst[:-1]))
                        else:
                            retry_after = max(0.4, float(raw_rst))
                    except Exception:
                        pass
                if not retry_after and res.headers.get("retry-after"):
                    try:
                        retry_after = min(5.0, float(res.headers.get("retry-after")))
                    except Exception:
                        pass
                if not retry_after:
                    import re
                    m = re.search(r'try again in (\d+\.?\d*)\s*(s|ms)?', res.text)
                    if m:
                        unit = m.group(2)
                        val = float(m.group(1))
                        retry_after = max(0.4, val / 1000.0 if unit == "ms" else val)
                retry_after = retry_after or 2.5
                err_msg = f"HTTP {res.status_code}: {res.text[:140]}"
                LLMTracer.record_trace("Groq Cloud", mod, latency, trace_prompt, "", "ERROR", symbol, err_msg)
                return {"error": err_msg, "retry_after": retry_after}

            elif provider in ("gemini", "google"):
                if not gemini_key:
                    return {"error": "No Gemini API key"}
                mod = model or "gemini-flash-lite-latest"
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{mod}:generateContent?key={gemini_key}"
                contents = []
                if messages:
                    for m in messages:
                        g_role = "model" if m.get("role") == "assistant" else "user"
                        contents.append({"role": g_role, "parts": [{"text": str(m.get("content", ""))}]})
                if prompt:
                    contents.append({"role": "user", "parts": [{"text": prompt}]})
                payload = {
                    "systemInstruction": {"parts": [{"text": system_prompt}]},
                    "contents": contents,
                    "generationConfig": {"temperature": temperature, "maxOutputTokens": max_tokens}
                }
                res = requests.post(url, json=payload, timeout=20)
                latency = int((time.time() - start_t) * 1000)
                if res.status_code == 200:
                    data = res.json()
                    parts = data.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                    content = "\n".join([p.get("text", "") for p in parts if p.get("text")]).strip()
                    LLMTracer.record_trace("Google AI Studio", mod, latency, trace_prompt, content, "SUCCESS", symbol)
                    return {"content": content, "provider_name": "Google AI Studio"}
                err_msg = f"HTTP {res.status_code}: {res.text[:140]}"
                LLMTracer.record_trace("Google AI Studio", mod, latency, trace_prompt, "", "ERROR", symbol, err_msg)
                return {"error": err_msg}

            elif provider == "mistral":
                if not mistral_key:
                    return {"error": "No Mistral API key"}
                mod = model or "codestral-latest"
                headers = {"Authorization": f"Bearer {mistral_key}", "Content-Type": "application/json"}
                msg_list = cls._build_openai_messages(system_prompt, prompt, messages)
                payload = {
                    "model": mod,
                    "messages": msg_list,
                    "temperature": temperature,
                    "max_tokens": max_tokens
                }
                res = requests.post("https://api.mistral.ai/v1/chat/completions", headers=headers, json=payload, timeout=15)
                latency = int((time.time() - start_t) * 1000)
                if res.status_code == 200:
                    content = res.json()["choices"][0]["message"]["content"].strip()
                    LLMTracer.record_trace("Mistral AI", mod, latency, trace_prompt, content, "SUCCESS", symbol)
                    return {"content": content, "provider_name": "Mistral AI"}
                retry_after = res.headers.get("retry-after") or 5.0
                err_msg = f"HTTP {res.status_code}: {res.text[:140]}"
                LLMTracer.record_trace("Mistral AI", mod, latency, trace_prompt, "", "ERROR", symbol, err_msg)
                return {"error": err_msg, "retry_after": retry_after}

            elif provider == "nvidia":
                if not nvidia_key:
                    return {"error": "No NVIDIA API key"}
                mod = model or "z-ai/glm-5.3-flash"
                headers = {"Authorization": f"Bearer {nvidia_key}", "Content-Type": "application/json"}
                msg_list = cls._build_openai_messages(system_prompt, prompt, messages)
                payload = {
                    "model": mod,
                    "messages": msg_list,
                    "temperature": temperature,
                    "max_tokens": min(max_tokens, 2000)
                }
                res = requests.post("https://integrate.api.nvidia.com/v1/chat/completions", headers=headers, json=payload, timeout=15)
                latency = int((time.time() - start_t) * 1000)
                if res.status_code == 200:
                    content = res.json()["choices"][0]["message"]["content"].strip()
                    LLMTracer.record_trace("NVIDIA NIM", mod, latency, trace_prompt, content, "SUCCESS", symbol)
                    return {"content": content, "provider_name": "NVIDIA NIM"}
                err_msg = f"HTTP {res.status_code}: {res.text[:140]}"
                LLMTracer.record_trace("NVIDIA NIM", mod, latency, trace_prompt, "", "ERROR", symbol, err_msg)
                return {"error": err_msg}

            elif provider in ("cloudflare", "cf", "workers-ai"):
                if not cloudflare_token or not cloudflare_account:
                    return {"error": "No Cloudflare API token or account ID"}
                mod = model or "@cf/moonshotai/kimi-k2.7-code"
                url = f"https://api.cloudflare.com/client/v4/accounts/{cloudflare_account}/ai/run/{mod}"
                headers = {
                    "Authorization": f"Bearer {cloudflare_token}",
                    "Content-Type": "application/json"
                }
                msg_list = cls._build_openai_messages(system_prompt, prompt, messages)
                payload = {
                    "messages": msg_list,
                    "max_tokens": max_tokens
                }
                res = requests.post(url, headers=headers, json=payload, timeout=25)
                latency = int((time.time() - start_t) * 1000)
                if res.status_code == 200:
                    data = res.json()
                    result_obj = data.get("result", {})
                    content = ""
                    if isinstance(result_obj, dict):
                        content = result_obj.get("response") or ""
                        if not content and "choices" in result_obj:
                            content = result_obj["choices"][0].get("message", {}).get("content", "")
                    elif isinstance(result_obj, str):
                        content = result_obj
                    else:
                        content = str(data)
                    content = content.strip()
                    LLMTracer.record_trace("Cloudflare Workers AI", mod, latency, trace_prompt, content, "SUCCESS", symbol)
                    return {"content": content, "provider_name": "Cloudflare Workers AI"}
                retry_after = res.headers.get("retry-after") or 5.0
                err_msg = f"HTTP {res.status_code}: {res.text[:140]}"
                LLMTracer.record_trace("Cloudflare Workers AI", mod, latency, trace_prompt, "", "ERROR", symbol, err_msg)
                return {"error": err_msg, "retry_after": retry_after}

            elif provider == "ollama":
                url = ollama_url.rstrip("/")
                mod = model or "fingpt:8b"
                msg_list = cls._build_openai_messages(system_prompt, prompt, messages)
                is_thinking_model = any(k in mod.lower() for k in ("qwen", "r1", "deepseek"))
                payload = {
                    "model": mod,
                    "messages": msg_list,
                    "stream": False,
                    "options": {"temperature": temperature, "num_predict": max(1500, max_tokens * 3)}
                }
                if is_thinking_model:
                    payload["think"] = True
                res = requests.post(f"{url}/api/chat", json=payload, timeout=90)
                latency = int((time.time() - start_t) * 1000)
                if res.status_code == 200:
                    data = res.json()
                    msg_obj = data.get("message", {})
                    content = (msg_obj.get("content") or "").strip()
                    thinking = (msg_obj.get("thinking") or "").strip()
                    if not content and thinking:
                        json_match = re.search(r"(\{[\s\S]*\"action\"[\s\S]*\})", thinking)
                        if json_match:
                            content = json_match.group(1).strip()
                        else:
                            content = thinking
                    LLMTracer.record_trace("Ollama Local", mod, latency, trace_prompt, content, "SUCCESS", symbol)
                    return {
                        "content": content,
                        "provider_name": "Ollama Local",
                        "thinking": thinking
                    }
                err_msg = f"Ollama HTTP {res.status_code}: {res.text[:140]}"
                LLMTracer.record_trace("Ollama Local", mod, latency, trace_prompt, "", "ERROR", symbol, err_msg)
                return {"error": err_msg}

        except Exception as e:
            latency = int((time.time() - start_t) * 1000)
            LLMTracer.record_trace(provider, model or "default", latency, trace_prompt, "", "ERROR", symbol, str(e))
            return {"error": str(e)}

        return None

    @classmethod
    def _generate_quant_response(cls, prompt: str, symbol: Optional[str] = "AAPL") -> str:
        """Autonomous Quantitative Rule-Based Response Generator with conversational detection."""
        sym = (symbol or "AAPL").upper()
        meta = SP500_MAP.get(sym, {"name": sym, "sector": "S&P 500"})
        prompt_clean = prompt.strip().lower()

        # Check for conversational greeting or general assistant queries
        is_greeting = any(re.search(p, prompt_clean) for p in [
            r"^(hi|hello|hey|greetings|howdy|sup|hola)\b",
            r"^good\s+(morning|afternoon|evening)",
            r"who are you",
            r"what can you do",
            r"what is (this|adversarialiq)",
            r"how are you",
            r"help me",
            r"^help$"
        ])

        if is_greeting:
            return f"""### 🤖 Welcome to AdversarialIQ Institutional Trading Desk
I am your real-time **Quantitative Trader & Financial Intelligence Agent**.

The terminal is currently tracking **{sym}** ({meta.get('name')}). Here is what I can do:

- **📊 Deep Ticker Analysis:** Inquire about any S&P 500 stock (e.g. *"What is happening with NVDA?"*, *"Show technicals for AAPL"*, *"Any news on MSFT?"*).
- **⚖️ Adversarial Trade Tribunal:** Run 3-agent debates (*Bull vs Bear vs Chief Judge*) to evaluate conviction and risk gates (e.g. *"Debate {sym}"*).
- **🕸️ Ecosystem & Supply Chain:** Review suppliers, customers, competitors, and A-CIS movement scores (e.g. *"Show ecosystem for {sym}"*).
- **⚡ 5-Year Backtest Studio:** Simulate quantitative algorithmic strategies with live equity curves (e.g. *"Backtest RSI strategy on TSLA"*).
- **🛡️ Risk Guardrails & Order Routing:** Test 2% ATR risk budgeting and route simulated or Alpaca US Paper trades (e.g. *"Buy 10 {sym}"*).

*Ask any market question, request a stock analysis, or test a strategy!*"""

        price = 100.0
        rsi = 50.0
        macd = 0.0
        sig = 0.0
        sma50 = 100.0
        sma200 = 100.0

        try:
            t = yf.Ticker(sym)
            fast = t.fast_info
            price = fast.last_price or 100.0
            hist = t.history(period="1mo", interval="1d")
            if not hist.empty:
                hist = compute_indicators(hist)
                row = hist.iloc[-1]
                rsi = float(row.get("RSI", 50.0))
                macd = float(row.get("MACD", 0.0))
                sig = float(row.get("MACD_Signal", 0.0))
                sma50 = float(row.get("SMA50", price))
                sma200 = float(row.get("SMA200", price))
        except Exception:
            pass

        trend = "BULLISH" if price > sma50 and macd > sig else ("BEARISH" if price < sma50 and macd < sig else "NEUTRAL")
        rsi_state = "OVERSOLD" if rsi < 35 else ("OVERBOUGHT" if rsi > 65 else "BALANCED")

        return f"""### 📊 AdversarialIQ Quantitative Desk Note: **{sym}** ({meta.get('name')})
*Generated by Autonomous Institutional Rule Engine (Zero-Key Mode)*

---

#### 📈 Market State & Technical Alignment:
- **Last Quoted Price:** **`${price:.2f}`**
- **Trend Regime:** **`{trend}`** (Relative to 50-day SMA `${sma50:.2f}`)
- **RSI Momentum:** **`{rsi:.1f}`** ({rsi_state})
- **MACD Oscillator:** Line `{macd:.2f}` vs. Signal `{sig:.2f}` ({'Bullish Divergence' if macd > sig else 'Bearish Pressure'})

#### ⚖️ Adversarial Summary:
- **Agent Bull Case:** Favorable risk/reward if holding key support at `${min(price, sma50):.2f}`; potential upside target at `${price * 1.06:.2f}`.
- **Agent Bear Case:** Elevated overhead supply; caution below `${sma50:.2f}` with downside exposure to `${price * 0.94:.2f}`.

#### 🎯 Risk Parameters:
- **Adjudicated Position Size:** Disciplined ATR allocation with max 5% single-ticker exposure cap.
- **Automated Bracket Legs:** Stop-loss at `${price * 0.96:.2f}` | Target at `${price * 1.08:.2f}`.
"""
