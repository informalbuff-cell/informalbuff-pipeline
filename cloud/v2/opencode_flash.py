"""Staged exclusive OpenCode Go Flash adapter.

No production caller or default transport. The provider's documented Go scope
is coding-agent traffic; automated narration eligibility is not established.
"""
from __future__ import annotations
import os
import re
from typing import Callable

MODEL="deepseek-v4.1-flash"
ENDPOINT="https://opencode.ai/inference/go/openai/v1/chat/completions"
SECRET_NAMES=("OPENCODE_GO_API_KEY","OPENCODE_API_KEY")
MAX_INPUT_CHARS=8000
MAX_TOKENS=384

class FlashBlocked(RuntimeError):
    pass

def secret_from_environment(env):
    # No fallback provider/key discovery; only the user's existing candidate refs.
    for name in SECRET_NAMES:
        value=env.get(name)
        if isinstance(value,str) and value.strip():
            return value.strip()
    raise FlashBlocked("Existing OpenCode Go secret unavailable")

def generate_narration(source_text:str,*,transport:Callable,session_id:str,
                       enabled=False,provider_scope_verified=False,
                       global_region_verified=False,use_balance_off_verified=False,
                       allowance_verified=False,env=None):
    """Single bounded mock-compatible request; no built-in network transport."""
    if enabled is not True or provider_scope_verified is not True or global_region_verified is not True or use_balance_off_verified is not True or allowance_verified is not True:
        raise FlashBlocked("Go narration not authorized or verified")
    if not callable(transport):
        raise FlashBlocked("Explicit reviewed transport required")
    if not isinstance(source_text,str) or not source_text.strip() or len(source_text)>MAX_INPUT_CHARS:
        raise FlashBlocked("Input size or content invalid")
    if not isinstance(session_id,str) or not re.fullmatch(r"[a-zA-Z0-9_-]{16,80}",session_id):
        raise FlashBlocked("Stable session identifier required")
    key=secret_from_environment(os.environ if env is None else env)
    # Exact model, fixed endpoint, no fallback, tools, web search or automated retry.
    payload={"model":MODEL,"messages":[
      {"role":"system","content":"Write a concise factual news narration based only on the supplied verified facts. Preserve source attribution. No invented facts. Output plain narration only."},
      {"role":"user","content":source_text}],
      "max_tokens":MAX_TOKENS,"temperature":0.2,"stream":False}
    headers={"Authorization":"Bearer "+key,"Content-Type":"application/json",
             "User-Agent":"InformalBuff-Narration/1.0","x-opencode-session":session_id}
    try:
        result=transport(ENDPOINT,headers,payload,timeout=30)
        # Exclusively exact approved API model. Hold on any implicit route or alias.
        if not isinstance(result,dict) or result.get("model")!=MODEL:
            raise FlashBlocked("Model identity not verified")
        choices=result.get("choices")
        if not isinstance(choices,list) or len(choices)!=1:
            raise FlashBlocked("Unexpected provider response")
        choice=choices[0]
        if choice.get("finish_reason")!="stop":
            raise FlashBlocked("Incomplete model response")
        text=choice.get("message",{}).get("content")
        if not isinstance(text,str) or not text.strip() or len(text)>MAX_INPUT_CHARS:
            raise FlashBlocked("Invalid narration response")
        return text.strip()
    except FlashBlocked:
        raise
    except Exception:
        # Never propagate provider details, headers, keys or response bodies.
        raise FlashBlocked("Narration request unavailable; held") from None
