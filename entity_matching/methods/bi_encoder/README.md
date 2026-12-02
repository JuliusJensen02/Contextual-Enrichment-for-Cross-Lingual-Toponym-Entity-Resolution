# Bi-encoder

A record pair is classified from attribute-wise similarities of separately encoded records.

1. Every text attribute of a record is encoded with multilingual LaBSE, one vector
   per value: `name` (title), `name_variants` (name_variants, wiki_title), `ipa`
   (title_ipa), `relational_geography` (country, capital, neighbours),
   `classification` (types, instance_of_label) and `description` (description,
   details, text_snippets, described_by). Multi-value cells are split into their
   values (on `|`, `;` and `،`; descriptions only on `|`, as they are prose).
   Attributes left out by the attribute categories of a run are empty, and so
   missing.
2. Each query/candidate pair becomes a feature vector: per text attribute the
   cosine similarity of the best-matching pair of values (for
   `relational_geography` only between values of the same field, e.g. country
   with country), the distance in km between the closest pair of points,
   temporal overlap/gap, and the difference in log population (population is a
   number, so it is not compared as text). A feature is missing (NaN) when either
   record lacks the attribute; XGBoost handles missing values itself.
3. XGBoost is trained on the labelled train split, with the matches weighted up
   to balance the classes.
4. **The XGBoost settings and the decision threshold are tuned on the validation
   split**: the default settings and `BI_ENCODER_TRIALS` random settings are each
   trained, each gets the threshold with the best F-beta (`BETA` in
   `entity_matching/config.py`) on the validation pairs, and the model with the
   best validation F-beta is kept. Its threshold is saved next to it
   (`threshold.json`) and used on the test split.

## Running

The bi-encoder is trained and evaluated by the entity matching experiment:

    python -m entity_matching.train   # writes entity_matching/models/bi_encoder/<run>/model.json + threshold.json
    python -m entity_matching.run     # adds the test split results to entity_matching/results/results.csv
