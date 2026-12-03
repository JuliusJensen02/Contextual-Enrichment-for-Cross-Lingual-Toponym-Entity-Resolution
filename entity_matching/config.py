"""Settings of the entity matching experiment (entity_matching/train.py and entity_matching/run.py)."""
from pathlib import Path

from data_loader import TestSetName

ROOT = Path(__file__).resolve().parent
MODELS_DIR = ROOT / "models"                        # trained models, one folder per method and run
RESULTS_FILE = ROOT / "results" / "results.csv"

TEST_SETS = list(TestSetName)

# Attribute categories, see DATASET_CATEGORIES in entity_matching/data_preparation.py.
# The title (names) is always included; BASE is in every combination.
BASE = ["name_variants"]
EXTRA = ["absolute_geography", "relational_geography", "temporal", "classification", "description"]


def combinations() -> list[list[str]]:
    """Add-one and leave-one-out: base, base + each extra, all, all minus each extra."""
    add_one = [BASE + [extra] for extra in EXTRA]
    leave_one_out = [BASE + [e for e in EXTRA if e != extra] for extra in EXTRA]
    return [BASE] + add_one + [BASE + EXTRA] + leave_one_out


COMBINATIONS = combinations()

METHODS = ["bi_encoder", "deeper", "ditto", "llm"]
TRAINED_METHODS = ["bi_encoder", "deeper", "ditto"]

SEEDS = [13]

BETA = 5.0                                          # F-beta used for threshold selection and reporting

# Bi-encoder (XGBoost on LaBSE features)
BI_ENCODER_TRIALS = 30                              # random XGBoost settings tried besides the default

# Ditto
DITTO_LM = "distilbert"
DITTO_MAX_LEN = 256
DITTO_EPOCHS = 5
DITTO_BATCH_SIZE = 32

# LLM
LLM_PROVIDER = "llama"                              # "llama", "openai" or "anthropic"


def combination_name(combination: list[str]) -> str:
    return "+".join(combination)


def run_name(test_set: TestSetName, combination: list[str], seed: int) -> str:
    """Folder name of one trained model, e.g. mehdie__name_variants+absolute_geography__seed13."""
    return f"{test_set.name.lower()}__{combination_name(combination)}__seed{seed}"


def model_dir(method: str, test_set: TestSetName, combination: list[str], seed: int) -> Path:
    return MODELS_DIR / method / run_name(test_set, combination, seed)
