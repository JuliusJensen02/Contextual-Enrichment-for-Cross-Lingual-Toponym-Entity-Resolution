# DeepER

A DeepER-style matcher (Ebraheem et al., 2018) for one query record and one candidate record.

1. Every text attribute is encoded with multilingual LaBSE: the title plus one
   attribute per attribute category in `entity_matching/data_preparation.py`
   (name_variants, relational_geography, classification, description). An
   attribute with several values (e.g. several name variants) gets the mean of
   their vectors.
2. Each query/candidate pair becomes a feature vector: the cosine similarity per
   text attribute, the IPA similarity of the titles, the minimum distance between
   the coordinates, temporal overlap/gap, and the difference in log population
   (population is a number, so it is not part of relational_geography's text). A
   feature is missing (NaN) when either record lacks the attribute.
3. A balanced random forest is trained on the labelled train split. Missing
   features are set to 0 and flagged with indicator columns.
4. **The decision threshold is tuned on the validation split**: the threshold with
   the best F-beta (`BETA` in `entity_matching/config.py`) on the validation pairs
   is saved next to the model (`threshold.json`) and used on the test split.

LaBSE replaces the paper's monolingual GloVe vectors, so names and descriptions
in different languages and scripts are compared in one embedding space.

## Running

DeepER is trained and evaluated by the entity matching experiment:

    python -m entity_matching.train   # writes entity_matching/models/deeper/<run>/model.joblib + threshold.json
    python -m entity_matching.run     # adds the test split results to entity_matching/results/results.csv
