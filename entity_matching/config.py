"""Settings of the entity matching experiment (entity_matching/train.py and entity_matching/run.py)."""
import os
from pathlib import Path

from dotenv import load_dotenv

from data_loader import TestSetName

load_dotenv()

ROOT = Path(__file__).resolve().parent
# Trained models, one folder per method and run. Ditto's take 1.6 GB each (63 GB per seed), so they can be put on
# another drive with MODELS_DIR in .env, e.g. MODELS_DIR=B:/Contextual-Enrichment-models
MODELS_DIR = Path(os.getenv("MODELS_DIR") or ROOT / "models")
RESULTS_DIR = ROOT / "results"                      # one <method>.csv per method
LLM_ANSWERS_DIR = RESULTS_DIR / "llm_answers"       # every LLM answer, saved as it arrives (see methods/llm/answers.py)

TEST_SETS = list(TestSetName)

# The combinations of attribute categories, in run order (see DATASET_CATEGORIES in
# entity_matching/data_preparation.py). The title (the "name" category) is always included, so it is not listed;
# combination 13 is the title alone. Numbered 1-13 as in the experiment table.
COMBINATIONS = [
    ["name_variants", "absolute_geography", "relational_geography", "temporal", "classification", "description"],
    ["name_variants"],
    ["absolute_geography"],
    ["relational_geography"],
    ["temporal"],
    ["classification"],
    ["description"],
    ["name_variants", "description"],
    ["relational_geography", "classification"],
    ["absolute_geography", "relational_geography"],
    ["temporal", "classification", "description"],
    ["relational_geography", "temporal"],
    [],
]

TRAINED_METHODS = ["bi_encoder", "deeper", "ditto"]                   # need the GPU; trained per seed
LLM_METHODS = {"llm_llama": "llama", "llm_openai": "openai", "llm_anthropic": "anthropic"}  # method: provider
METHODS = TRAINED_METHODS + list(LLM_METHODS)
METHOD_GROUPS = {"trained": TRAINED_METHODS, "llm": list(LLM_METHODS)}  # for --methods in run.py

SEEDS = [13]  # the trained methods run once per seed, the LLMs once; 42 and 7 are kept for later runs

BETA = 5.0                                          # F-beta used for threshold selection and reporting

# Bi-encoder (XGBoost on LaBSE features)
BI_ENCODER_TRIALS = 30                              # random XGBoost settings tried besides the default

# Ditto
DITTO_LM = "distilbert"
DITTO_MAX_LEN = 256
DITTO_EPOCHS = 5
DITTO_BATCH_SIZE = 32

# LLM: calls at the same time per provider. The AAU llama server answers one call at a time, more only queue up.
LLM_WORKERS = {"llama": 2, "openai": 8, "anthropic": 8}


def combination_name(combination: list[str]) -> str:
    """e.g. name+name_variants+description; the title alone is "name"."""
    return "+".join(["name", *combination])


def combination_number(combination: list[str]) -> int:
    """The number of the combination in the experiment table (1-13)."""
    return COMBINATIONS.index(combination) + 1


def run_name(test_set: TestSetName, combination: list[str], seed: int) -> str:
    """Folder name of one trained model, e.g. mehdie__name+name_variants+absolute_geography__seed13."""
    return f"{test_set.name.lower()}__{combination_name(combination)}__seed{seed}"


def model_dir(method: str, test_set: TestSetName, combination: list[str], seed: int) -> Path:
    return MODELS_DIR / method / run_name(test_set, combination, seed)


def llm_answers_file(provider: str, test_set: TestSetName, combination: list[str]) -> Path:
    """e.g. llm_answers/llama/mehdie__name+name_variants.jsonl"""
    return LLM_ANSWERS_DIR / provider / f"{test_set.name.lower()}__{combination_name(combination)}.jsonl"
