# DeepER

A DeepER-style matcher for one query record and one candidate record.

1. Every text attribute is encoded with multilingual LaBSE: the title plus one
   attribute per attribute category in `experiments/data_preparation.py`
   (name_variants, relation, classification, description). An attribute with
   several values (e.g. several name variants) gets the mean of their vectors.
2. Each query/candidate pair becomes a feature vector: the cosine similarity per
   text attribute, IPA similarity of the titles, the minimum distance between the
   coordinates, and temporal overlap/gap. A feature is missing (NaN) when either
   record lacks the attribute.
3. A balanced random forest is trained on the labelled train split. Missing
   features are set to 0 and flagged with indicator columns.
4. **The decision threshold is tuned on the validation split**: the threshold that
   gives the best F-beta (`BETA` in `experiments/config.py`) on the validation
   pairs is saved with the model and used on the test split.

LaBSE replaces the paper's monolingual GloVe vectors, so names and descriptions
in different languages and scripts are compared in one embedding space.

## Running

DeepER is trained and evaluated by the entity matching experiment:

    python -m experiments.train   # writes experiments/models/deeper/<run>/model.joblib + threshold.json
    python -m experiments.run     # adds the test-split results to experiments/results/results.csv
