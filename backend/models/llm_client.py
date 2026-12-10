import json
import os
import time
from functools import lru_cache
import httpx
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

DEFAULT_GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.6-flash")
FALLBACK_GEMINI_MODELS = ["gemini-3.5-flash", "gemini-3.1-flash-lite"]

DEFAULT_DEEPSEEK_MODEL = os.getenv("DEEPSEEK_MODEL", "deepseek-flash")
DEFAULT_DEEPSEEK_BASE_URL = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")


def get_provider() -> str:
    """Resolve active LLM provider ('deepseek' or 'gemini')."""
    explicit = os.getenv("LLM_PROVIDER", "").strip().lower()
    if explicit in ("deepseek", "gemini"):
        return explicit
    if os.getenv("DEEPSEEK_API_KEY", "").strip():
        return "deepseek"
    return "gemini"


@lru_cache(maxsize=1)
def get_gemini_client() -> genai.Client:
    return genai.Client()


def _generate_deepseek(
    contents: str,
    *,
    system_instruction: str | None = None,
    response_schema: type | None = None,
    temperature: float = 0.2,
    max_retries: int = 3,
) -> str:
    api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("未配置 DEEPSEEK_API_KEY，请在 .env 中填写。")

    model = os.getenv("DEEPSEEK_MODEL", DEFAULT_DEEPSEEK_MODEL).strip() or DEFAULT_DEEPSEEK_MODEL
    base_url = os.getenv("DEEPSEEK_BASE_URL", DEFAULT_DEEPSEEK_BASE_URL).rstrip("/")

    sys_text = system_instruction or ""
    if response_schema is not None and hasattr(response_schema, "model_json_schema"):
        schema_json = json.dumps(response_schema.model_json_schema(), ensure_ascii=False)
        sys_text += (
            "\n\n请严格输出一个合法的 JSON 对象，必须符合以下 JSON Schema：\n"
            f"{schema_json}"
        )

    messages = []
    if sys_text.strip():
        messages.append({"role": "system", "content": sys_text.strip()})
    messages.append({"role": "user", "content": contents})

    payload: dict = {
        "model": model,
        "messages": messages,
        "temperature": temperature,
    }
    if response_schema is not None:
        payload["response_format"] = {"type": "json_object"}

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }

    delay = 1.5
    last_exc: Exception | None = None
    for attempt in range(max_retries):
        try:
            with httpx.Client(timeout=60.0) as client:
                resp = client.post(f"{base_url}/chat/completions", json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                return data["choices"][0]["message"]["content"] or ""
        except Exception as exc:
            last_exc = exc
            if attempt < max_retries - 1:
                time.sleep(delay)
                delay *= 2.0
                continue
    if last_exc is not None:
        raise last_exc
    return ""


def _generate_gemini(
    contents: str,
    *,
    system_instruction: str | None = None,
    response_schema: type | None = None,
    temperature: float = 0.2,
    model: str = DEFAULT_GEMINI_MODEL,
    max_retries: int = 4,
) -> str:
    client = get_gemini_client()
    config_kwargs: dict = {"temperature": temperature}
    if system_instruction:
        config_kwargs["system_instruction"] = system_instruction
    if response_schema is not None:
        config_kwargs["response_mime_type"] = "application/json"
        config_kwargs["response_schema"] = response_schema

    config = types.GenerateContentConfig(**config_kwargs)

    models_to_try = [model] + [m for m in FALLBACK_GEMINI_MODELS if m != model]
    last_exc: Exception | None = None
    for candidate_model in models_to_try:
        delay = 2.0
        for attempt in range(max_retries):
            try:
                resp = client.models.generate_content(
                    model=candidate_model,
                    contents=contents,
                    config=config,
                )
                return resp.text or ""
            except Exception as exc:
                last_exc = exc
                msg = str(exc).lower()
                is_transient = any(
                    k in msg
                    for k in (
                        "429",
                        "resource_exhausted",
                        "503",
                        "disconnected",
                        "timeout",
                        "connection",
                    )
                )
                if is_transient and attempt < max_retries - 1:
                    time.sleep(delay)
                    delay *= 2.0
                    continue
                break
    if last_exc is not None:
        raise last_exc
    return ""


def generate_with_retry(
    contents: str,
    *,
    system_instruction: str | None = None,
    response_schema: type | None = None,
    temperature: float = 0.2,
    model: str = DEFAULT_GEMINI_MODEL,
    max_retries: int = 4,
) -> str:
    """Call configured LLM provider (DeepSeek or Gemini) with retries."""
    if get_provider() == "deepseek":
        return _generate_deepseek(
            contents,
            system_instruction=system_instruction,
            response_schema=response_schema,
            temperature=temperature,
            max_retries=min(max_retries, 3),
        )
    return _generate_gemini(
        contents,
        system_instruction=system_instruction,
        response_schema=response_schema,
        temperature=temperature,
        model=model,
        max_retries=max_retries,
    )
