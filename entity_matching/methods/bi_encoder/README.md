# Bi-encoder

A record pair is classified from field-wise similarities of separately encoded records.

1. Every text field of a record is encoded with multilingual LaBSE, one vector
   per value: title, name_variants, wiki_title, title_ipa, country, capital,
   neighbours, types, instance_of_label, description and described_by. Each field
   is only compared with the same field: within a test set the datasets share
   their columns (`ALIGNED_FIELDS` in `entity_matching/data_preparation.py` maps
   the description columns of Pleiades and Trismegistos onto `description`).
   Multi-value cells are split into their values (on `|`, `;` and `،`;
   descriptions only on `|`, as they are prose). Fields left out by the attribute
   categories of a run are empty, and so missing.
2. Each query/candidate pair becomes a feature vector: per text field the
   cosine similarity of the best-matching pair of values, the distance in km
   between the closest pair of points,
   temporal overlap/gap, and the difference in log population (population is a
   number, so it is not compared as text). A feature is missing (NaN) when either
   record lacks the field; XGBoost handles missing values itself.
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
    python -m entity_matching.run --methods trained   # adds the test split results to entity_matching/results/<method>.csv
