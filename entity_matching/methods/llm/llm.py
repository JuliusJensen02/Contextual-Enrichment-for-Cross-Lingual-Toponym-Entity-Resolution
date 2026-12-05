"""The LLM as a selector: one query record and all its candidates go in one prompt, and the LLM answers with the
number of the matching candidate, or 0 when none of them match.

The provider settings are read from environment variables (a .env file is loaded):
  llama      LLAMA_MODEL, LLAMA_API_URL, LLAMA_API_TOKEN       (an OpenAI-compatible chat/completions endpoint)
  openai     OPENAI_MODEL, OPENAI_API_TOKEN
  anthropic  CLAUDE_MODEL, CLAUDE_API_TOKEN, CLAUDE_WORKSPACE_ID (optional)

Check them with: python -m entity_matching.methods.llm.check_env
"""
import json
import os
import re
import time
from dataclasses import fields

import requests
import urllib3
from dotenv import load_dotenv

load_dotenv()
# The llama server is internal (AAU network/VPN) and is called with verify=False; don't warn on every call.
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

PROVIDERS = ("llama", "openai", "anthropic")
SETTINGS = {  # the environment variables each provider needs
    "llama":     ["LLAMA_MODEL", "LLAMA_API_URL", "LLAMA_API_TOKEN"],
    "openai":    ["OPENAI_MODEL", "OPENAI_API_TOKEN"],
    "anthropic": ["CLAUDE_MODEL", "CLAUDE_API_TOKEN"],
}
TIMEOUT = 30     # seconds per call
ATTEMPTS = 8     # per call, before call_llm gives up
RETRY_WAIT = 2   # seconds before the second attempt, doubled before every next one up to MAX_WAIT
MAX_WAIT = 60    # so 2 + 4 + 8 + 16 + 32 + 60 + 60 s: a lost VPN or a busy server has about 3 minutes to come back


class LLMError(RuntimeError):
    """A call that keeps failing, or that a retry cannot fix (a missing setting, a wrong token, model or URL)."""

SYSTEM_PROMPT = """
You are an expert in entity resolution and your task is to identify if the records refer to the same entity or not. 
You will receive one query record describing a historical place (toponym) and a numbered list of candidate records from another gazetteer.
Names may be written in different languages and scripts.
"""


def create_prompt(query, candidates) -> str:
    """The query and its numbered candidates as JSON, with every attribute that any of them has, in the order
    they first appear (the query first)."""
    attributes = []
    for record in (query, *candidates):
        for field in fields(record):
            if field.name not in ("dataset", "id", *attributes) and getattr(record, field.name):
                attributes.append(field.name)

    query_json = {attribute: getattr(query, attribute) for attribute in attributes}
    candidates_json = [{"candidate": number, **{attribute: getattr(candidate, attribute) for attribute in attributes}}
                       for number, candidate in enumerate(candidates, start=1)]

    return f"""Query record:
{json.dumps(query_json, ensure_ascii=False, indent=2)}

Candidate records:
{json.dumps(candidates_json, ensure_ascii=False, indent=2)}

Which candidate refers to the same place as the query record? At most one candidate matches. If none of them refer to the same place, answer 0. An empty value ("") means the attribute is unknown.
Return ONLY strictly JSON (no markdown, no extra text) in the form: {{"match": <candidate number or 0>}}"""


def call_llm(prompt: str, provider: str) -> str:
    """The provider's text answer to the prompt. Timeouts, lost connections, rate limits (429) and server errors
    (5xx) are retried up to ATTEMPTS times; an LLMError is raised when the call keeps failing, or at once when a
    retry cannot help (a missing setting, or 4xx such as a wrong token, model or URL)."""
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return call_llm_once(prompt, provider)
        except (LLMError, ValueError):
            raise
        except Exception as error:
            if not _retryable(error):
                raise LLMError(f"{provider}: {error!r}. Not retried: check the settings in .env "
                               "(python -m entity_matching.methods.llm.check_env)") from error
            if attempt == ATTEMPTS:
                raise LLMError(f"{provider}: still failing after {ATTEMPTS} attempts: {error!r}") from error
            wait = min(RETRY_WAIT * 2 ** (attempt - 1), MAX_WAIT)
            print(f"  {provider} call failed ({error!r}), attempt {attempt + 1} of {ATTEMPTS} in {wait} s")
            time.sleep(wait)


def missing_settings(provider: str) -> list[str]:
    """The environment variables the provider needs that are not set."""
    if provider not in SETTINGS:
        raise ValueError(f"Unknown provider '{provider}'. Valid: {list(PROVIDERS)}")
    return [name for name in SETTINGS[provider] if not os.getenv(name)]


def call_llm_once(prompt: str, provider: str) -> str:
    """One call, no retries, with SYSTEM_PROMPT as the system instructions."""
    missing = missing_settings(provider)
    if missing:
        raise LLMError(f"{provider}: not set in .env: {', '.join(missing)}")

    if provider == "llama":
        response = requests.post(
            os.getenv("LLAMA_API_URL"),
            json={"model": os.getenv("LLAMA_MODEL"),
                  "messages": [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": prompt}]},
            headers={"Authorization": f"Bearer {os.getenv('LLAMA_API_TOKEN')}"},
            timeout=TIMEOUT,
            verify=False,
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"]

    if provider == "openai":
        from openai import OpenAI

        client = OpenAI(api_key=os.getenv("OPENAI_API_TOKEN"), timeout=TIMEOUT, max_retries=0)
        return client.responses.create(model=os.getenv("OPENAI_MODEL"), input=prompt,
                                       instructions=SYSTEM_PROMPT).output_text

    if provider == "anthropic":
        from anthropic import Anthropic

        workspace = os.getenv("CLAUDE_WORKSPACE_ID")
        client = Anthropic(api_key=os.getenv("CLAUDE_API_TOKEN"), timeout=TIMEOUT, max_retries=0,
                           default_headers={"anthropic-workspace-id": workspace} if workspace else None)
        message = client.messages.create(model=os.getenv("CLAUDE_MODEL"), max_tokens=1024, system=SYSTEM_PROMPT,
                                         messages=[{"role": "user", "content": prompt}])
        return "".join(block.text for block in message.content if block.type == "text")  # skips thinking blocks


def _retryable(error: Exception) -> bool:
    """Timeouts and lost connections (no HTTP status), 408, 409, 429 and 5xx: what may work a moment later."""
    status = getattr(error, "status_code", None)
    if status is None:
        status = getattr(getattr(error, "response", None), "status_code", None)
    return status is None or status in (408, 409, 429) or status >= 500


def selected_candidate(answer: str) -> int:
    """The candidate number in an answer such as {"match": 2}; 0 when there is none."""
    found = re.search(r'"match"\s*:\s*(\d+)', answer)
    return int(found.group(1)) if found else 0
