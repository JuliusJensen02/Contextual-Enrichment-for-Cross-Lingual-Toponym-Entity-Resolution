"""Check the LLM settings in .env: for every provider, are its variables set, and does one small call get through
(URL, token and model)? The call is made once, without retries.

    python -m entity_matching.methods.llm.check_env               # every provider
    python -m entity_matching.methods.llm.check_env llama         # only these

Exits with 1 when a provider fails.
"""
import sys
import warnings

from entity_matching.methods.llm.llm import PROVIDERS, call_llm_once, missing_settings, selected_candidate

PROMPT = 'This is a connection test. Answer only with {"match": 1}'


def check(provider: str) -> bool:
    """Prints OK or FAIL for the provider; True when it answered."""
    missing = missing_settings(provider)
    if missing:
        print(f"{provider:10s} FAIL  not set in .env: {', '.join(missing)}")
        return False
    try:
        answer = call_llm_once(PROMPT, provider)
    except Exception as error:
        print(f"{provider:10s} FAIL  {error!r}")
        return False
    note = "" if selected_candidate(answer) == 1 else "  (but not in the asked JSON form)"
    print(f"{provider:10s} OK    answered {answer.strip()[:80]!r}{note}")
    return True


def main(providers: list[str]) -> int:
    unknown = set(providers) - set(PROVIDERS)
    if unknown:
        print(f"Unknown provider(s) {sorted(unknown)}. Valid: {list(PROVIDERS)}")
        return 1
    warnings.filterwarnings("ignore", message="Unverified HTTPS request")  # llama is called with verify=False
    results = [check(provider) for provider in providers]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv[1:] or list(PROVIDERS)))
