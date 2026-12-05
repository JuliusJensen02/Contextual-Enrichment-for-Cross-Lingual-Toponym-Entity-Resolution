# Contextual Enrichment for Cross-Lingual Toponym Entity Resolution

Entity resolution of historical place names (toponyms) across gazetteers in different languages and scripts.
The main question is which **type of information** (attribute category) helps entity matching most: the
matching methods are run with different combinations of attribute categories and compared.

## Pipeline

```
datasets/00_original_datasets ─► 01_cleaned_datasets ─► 02_minimized_datasets      dataset_preparation/minimize_datasets.py
                                                               │
                                                               ▼
                                              03_candidate_generation               candidate_generation/  (experiment 1)
                                                               │
                                                               ▼
                                              04_train_validation_test              dataset_preparation/create_train_validation_test_sets.py
                                                               │
                                                               ▼
                                              entity matching results               entity_matching/       (experiment 2)
```

1. **Data preparation** (`dataset_preparation/`): the datasets are reduced to the attributes used for matching,
   under the same column names in every dataset. See [datasets/README.md](datasets/README.md).
2. **Candidate generation** (`candidate_generation/`): the experiment that chose how to pick the record pairs
   worth comparing, using only the title, its IPA and the coordinates, and the chosen pipeline that writes the
   candidates (`python -m candidate_generation.main --export`).
3. **Train / validation / test splits** (`dataset_preparation/create_train_validation_test_sets.py`): the
   candidates of each test set, labelled with the golden links in `datasets/em/`, split 60/20/20 by query record.
4. **Entity matching** (`entity_matching/`): the experiment. Every matching method is run on the test split of
   every test set, for every combination of attribute categories.

## Entity matching

`entity_matching/data_preparation.py` loads the labelled candidates of a split as `Pair`s (a query record, its
candidate records and their labels) with only the title and the requested attribute categories filled in:

| Category | Record fields |
|---|---|
| names (always included) | `title` |
| `name_variants` | `title_ipa`, `name_variants`, `wiki_title` |
| `absolute_geography` | `lat`, `lon` |
| `relational_geography` | `country` (+ `capital`, `neighbours`, `population` in Wikidata) |
| `temporal` | `begin_date`, `end_date` / `inception`, `dissolved` |
| `classification` | `types` / `instance_of_label` |
| `description` | `description`, `details`, `text_snippets`, `described_by` (as available) |

`entity_matching/config.py` sets the 13 combinations of attribute categories (numbered as in the experiment table,
combination 1 is every category and combination 13 the title alone), the seeds and the methods. Training and
evaluation run combination by combination, so combination 1 is done for every test set and method first.
`entity_matching/matching.py` has one predict function per method:

| Method | Folder | |
|---|---|---|
| Bi-encoder | `entity_matching/methods/bi_encoder/` | LaBSE per field, field-wise similarities, XGBoost |
| DeepER | `entity_matching/methods/deeper/` | mean-pooled LaBSE per field, field-wise similarities, small neural network |
| Ditto | `entity_matching/methods/ditto/` | serialized record pair, fine-tuned language model |
| LLM (`llm_llama`, `llm_openai`, `llm_anthropic`) | `entity_matching/methods/llm/` | the LLM selects the matching candidate among all candidates of a query |

The methods that need the GPU and the LLMs (only calls to a server) can run on different computers:

```
# GPU computer
python -m entity_matching.train                    # bi-encoder, DeepER, Ditto: entity_matching/models/
python -m entity_matching.run --methods trained    # entity_matching/results/{bi_encoder,deeper,ditto}.csv

# any computer (the llama server needs the AAU network or VPN)
python -m entity_matching.methods.llm.check_env    # are the .env settings right?
python -m entity_matching.run --methods llm        # entity_matching/results/llm_*.csv
```

`--methods` also takes single methods, e.g. `--methods llm_llama`; without it every method runs. Every method has
its own results file, so the two computers never write the same file. Both commands can be stopped (Ctrl+C, crash,
power cut) and started again at any time and continue where they stopped: finished models and results are
skipped, and every LLM answer is saved the moment it arrives in `entity_matching/results/llm_answers/` (commit them
to continue on another computer). The trained methods run once per seed in `SEEDS`, the LLMs once.

Results are precision, recall, F1 and F-beta (beta = 5) over the candidates of the test split; golden links
missed by candidate generation are not counted. Recall is therefore the share of the golden links that survived
candidate generation, not of all golden links; end-to-end recall is the candidate generation recall times this.

## Setup

```
python -m venv .venv
.venv\Scripts\activate             # Windows; source .venv/bin/activate elsewhere
pip install -r requirements.txt    # see the GPU note at the top of requirements.txt
python -m pytest
```

The LLM methods read their provider settings from environment variables or a `.env` file, see
`entity_matching/methods/llm/llm.py`; check them with `python -m entity_matching.methods.llm.check_env`.
The trained models go to `entity_matching/models/`, or to `MODELS_DIR` when it is set in `.env` (Ditto's models take
about 63 GB per seed). Run every command from the repository root.
