"""Settings of the entity matching experiment (entity_matching/train.py and entity_matching/run.py)."""
from pathlib import Path

from data_loader import TestSetName

ROOT = Path(__file__).resolve().parent
MODELS_DIR = ROOT / "models"                        # trained models, one folder per method and run
RESULTS_FILE = ROOT / "results" / "results.csv"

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
