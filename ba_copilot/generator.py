"""Sends a requirement to an LLM and returns a validated Analysis.

Two providers are supported, chosen with LLM_PROVIDER in .env:
  gemini  (default) - Google Gemini API, has a free tier
  claude            - Anthropic Claude API, paid per use
"""

import os
import time
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, ValidationError

from .schema import Analysis, tool_input_schema

load_dotenv()

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MODELS = {"gemini": "gemini-3.8-flash", "claude": "claude-sonnet-5-5"}
TOOL_NAME = "submit_analysis"


def current_provider() -> str:
    provider = os.getenv("LLM_PROVIDER", "gemini").lower()
    if provider not in DEFAULT_MODELS:
        raise ValueError(f"LLM_PROVIDER must be one of {list(DEFAULT_MODELS)}, got '{provider}'")
    return provider


def current_model() -> str:
    return os.getenv("BA_MODEL", DEFAULT_MODELS[current_provider()])


def current_prompt_version() -> str:
    return os.getenv("PROMPT_VERSION", "v1")


def load_prompt(version: str | None = None) -> str:
    version = version or current_prompt_version()
    return (ROOT / "prompts" / f"{version}.md").read_text(encoding="utf-8")


def _user_message(requirement: str) -> str:
    return f"<requirement>\n{requirement}\n</requirement>"


def _call_gemini(system: str, user: str, schema: dict, tool_name: str, model: str, api_key: str | None = None) -> str:
    from google import genai
    from google.genai import types

    # reads GEMINI_API_KEY; give up on a call after 3 minutes instead of waiting forever
    client = genai.Client(api_key=api_key, http_options=types.HttpOptions(timeout=180_000))
    response = client.models.generate_content(
        model=model,
        contents=user,
        config=types.GenerateContentConfig(
            system_instruction=system + "\n\nReturn only JSON that matches the provided schema.",
            response_mime_type="application/json",
            response_json_schema=schema,
            temperature=0.2,
        ),
    )
    return response.text


def _call_claude(system: str, user: str, schema: dict, tool_name: str, model: str, api_key: str | None = None) -> str:
    import json

    import anthropic

    client = anthropic.Anthropic(api_key=api_key, timeout=180)  # api_key=None reads ANTHROPIC_API_KEY
    response = client.messages.create(
        model=model,
        max_tokens=16000,
        system=system,
        tools=[{"name": tool_name, "description": "Submit the result.", "input_schema": schema}],
        tool_choice={"type": "tool", "name": tool_name},
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "max_tokens":
        raise RuntimeError("The output was cut off. Raise max_tokens or shorten the input.")
    for block in response.content:
        if block.type == "tool_use" and block.name == tool_name:
            return json.dumps(block.input)
    raise RuntimeError(f"The model did not return a {tool_name} call.")


class QuotaExhausted(RuntimeError):
    """The provider's quota is used up; no point retrying or running more cases."""


class ProviderBusy(RuntimeError):
    """The provider stayed overloaded. Failed calls still count against free-tier quota,
    so the caller should stop and try again later instead of moving to the next case."""


def default_retries() -> int:
    # each retry on a busy server still uses free-tier quota, so keep this low
    return int(os.getenv("LLM_RETRIES", "1"))


def complete_json(system: str, user: str, output_model: type[BaseModel], schema: dict, *,
                  tool_name: str, model: str | None = None, retries: int | None = None,
                  api_key: str | None = None):
    """Ask the configured provider for JSON matching `schema`, validated as `output_model`."""
    provider = current_provider()
    model = model or current_model()
    call = _call_gemini if provider == "gemini" else _call_claude
    retries = default_retries() if retries is None else retries

    last_error: Exception | None = None
    busy = False
    for attempt in range(retries + 1):
        try:
            return output_model.model_validate_json(call(system, user, schema, tool_name, model, api_key))
        except ValidationError as e:
            last_error = e  # malformed output: ask again
        except Exception as e:
            msg = str(e)
            # 429 "exceeded your current quota" = daily free quota used up: retrying only wastes time
            if "429" in msg and "quota" in msg.lower():
                raise QuotaExhausted(
                    "Daily free quota for this model is used up. Try again after it resets "
                    "(Gemini free tier: midnight Pacific time, 09:00 in Central Europe), "
                    "or set BA_MODEL to another model in .env."
                ) from e
            # 429 = per-minute rate limit, 503 = overloaded, 504 = timed out: wait and retry
            transient = ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "timed out", "Timeout", "504")
            if any(code in msg or code in type(e).__name__ for code in transient):
                last_error, busy = e, True
                if attempt < retries:
                    wait = 30 * (attempt + 1)
                    print(f"  provider busy, retrying in {wait}s ...")
                    time.sleep(wait)
            else:
                raise
    if busy:
        raise ProviderBusy(
            f"{model} is overloaded right now. Stopped to save the daily quota; "
            "run the same command again later (mornings in Europe are usually quieter)."
        ) from last_error
    raise RuntimeError(f"No valid output after {retries + 1} attempts: {last_error}")


def analyse(requirement: str, *, model: str | None = None, prompt_version: str | None = None,
            retries: int | None = None, api_key: str | None = None) -> Analysis:
    return complete_json(
        load_prompt(prompt_version), _user_message(requirement), Analysis, tool_input_schema(),
        tool_name=TOOL_NAME, model=model, retries=retries, api_key=api_key,
    )
