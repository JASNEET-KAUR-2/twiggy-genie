"""One OpenAI-style chat call with tools. Gemini first, Groq if Gemini fails."""
import os
import httpx

PROVIDERS = [
    ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
     "GEMINI_MODEL", "gemini-3.1-flash-lite"),
    ("GROQ_API_KEY", "https://api.groq.com/openai/v1/chat/completions",
     "GROQ_MODEL", "openai/gpt-oss-120b"),
]

async def chat(messages, tools):
    errors = []
    async with httpx.AsyncClient(timeout=40) as client:
        for key_var, url, model_var, default in PROVIDERS:
            key = os.getenv(key_var)
            if not key:
                continue
            msgs = messages
            if key_var == "GROQ_API_KEY":  # drop Gemini-only fields
                msgs = [{k: v for k, v in m.items() if k in ("role", "content", "tool_calls", "tool_call_id")}
                        for m in messages]
                msgs = [m | {"tool_calls": [{k: c[k] for k in ("id", "type", "function")} for c in m["tool_calls"]]}
                        if m.get("tool_calls") else m for m in msgs]
            body = {"model": os.getenv(model_var, default), "messages": msgs, "tools": tools}
            try:
                r = await client.post(url, json=body, headers={"Authorization": f"Bearer {key}"})
                r.raise_for_status()
                data = r.json()
                return data["choices"][0]["message"], data.get("usage", {})
            except (httpx.HTTPError, KeyError, ValueError) as e:
                errors.append(f"{key_var.split('_')[0]}: {type(e).__name__} {getattr(getattr(e, 'response', None), 'status_code', '')}")
    raise RuntimeError("No LLM available. " + ("; ".join(errors) or "Set GEMINI_API_KEY or GROQ_API_KEY."))
