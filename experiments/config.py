"""Settings for the experiment pipeline (experiments/train.py and experiments/run.py)."""
from pathlib import Path

from data_loader import TestSetName

EXPERIMENTS_ROOT = Path(__file__).resolve().parent
MODELS_DIR = EXPERIMENTS_ROOT / "models"            # trained bi-encoder and Ditto models
RESULTS_FILE = EXPERIMENTS_ROOT / "results" / "results.csv"

TEST_SETS = list(TestSetName)

# Attribute categories, see DATASET_CATEGORIES in experiments/data_preparation.py.
# BASE is in every combination; the title is always included by load_pairs.
BASE = ["name_variants"]
EXTRA = ["absolute", "relation", "temporal", "classification", "description"]


def combinations() -> list[list[str]]:
    """Add-one and leave-one-out: base, base + each extra, all, all minus each extra."""
    add_one = [BASE + [extra] for extra in EXTRA]
    leave_one_out = [BASE + [e for e in EXTRA if e != extra] for extra in EXTRA]
    return [BASE] + add_one + [BASE + EXTRA] + leave_one_out


COMBINATIONS = combinations()

METHODS = ["bi_encoder", "deeper", "ditto", "llm_zero_shot", "llm_few_shot"]
TRAINED_METHODS = ["bi_encoder", "deeper", "ditto"]

SEEDS = [13]

# Bi-encoder (XGBoost on LaBSE features)
BI_ENCODER_TRIALS = 30
BETA = 5.0                                          # F-beta used for threshold selection and reporting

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
    """Folder name of one trained model, e.g. mehdie__name_variants+absolute__seed13."""
    return f"{test_set.name.lower()}__{combination_name(combination)}__seed{seed}"
