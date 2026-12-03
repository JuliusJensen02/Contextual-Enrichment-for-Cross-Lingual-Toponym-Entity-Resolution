"""The LLM as a selector: one query record and all its candidates go in one prompt, and the LLM answers with the
number of the matching candidate, or 0 when none of them match.

The provider settings are read from environment variables (a .env file is loaded):
  llama      LLAMA_MODEL, LLAMA_API_URL, LLAMA_API_TOKEN       (an OpenAI-compatible chat/completions endpoint)
  openai     OPENAI_MODEL, OPENAI_API_TOKEN
  anthropic  CLAUDE_MODEL, CLAUDE_API_TOKEN, CLAUDE_WORKSPACE_ID (optional)
"""
import json
import os
import re
from dataclasses import fields

import requests
from dotenv import load_dotenv

load_dotenv()

PROVIDERS = ("llama", "openai", "anthropic")
TIMEOUT = 30  # seconds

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
    """The provider's text answer to the prompt, with SYSTEM_PROMPT as the system instructions."""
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

        client = OpenAI(api_key=os.getenv("OPENAI_API_TOKEN"), timeout=TIMEOUT)
        return client.responses.create(model=os.getenv("OPENAI_MODEL"), input=prompt,
                                       instructions=SYSTEM_PROMPT).output_text

    if provider == "anthropic":
        from anthropic import Anthropic

        workspace = os.getenv("CLAUDE_WORKSPACE_ID")
        client = Anthropic(api_key=os.getenv("CLAUDE_API_TOKEN"), timeout=TIMEOUT,
                           default_headers={"anthropic-workspace-id": workspace} if workspace else None)
        message = client.messages.create(model=os.getenv("CLAUDE_MODEL"), max_tokens=1024, system=SYSTEM_PROMPT,
                                         messages=[{"role": "user", "content": prompt}])
        return message.content[0].text

    raise ValueError(f"Unknown provider '{provider}'. Valid: {list(PROVIDERS)}")


def selected_candidate(answer: str) -> int:
    """The candidate number in an answer such as {"match": 2}; 0 when there is none."""
    found = re.search(r'"match"\s*:\s*(\d+)', answer)
    return int(found.group(1)) if found else 0
