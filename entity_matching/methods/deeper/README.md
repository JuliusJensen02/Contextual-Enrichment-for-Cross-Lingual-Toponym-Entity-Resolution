# DeepER

DeepER (Ebraheem et al., "Distributed Representations of Tuples for Entity
Resolution", PVLDB 2018), averaging variant, for one query record and one
candidate record.

1. Every text attribute is encoded with multilingual LaBSE: the title plus the
   text of the attribute categories in `entity_matching/data_preparation.py`
   (name_variants, relational_geography, classification, description). An
   attribute with several values (e.g. several name variants) gets the mean of
   their distinct values' vectors, pooled over the attribute's fields, which hold
   the same kind of value in different datasets. `relational_geography` is the
   exception: country, capital and neighbours are different kinds of information,
   so each is its own attribute and is only compared with the same field. The
   same goes for Wikidata's `described_by` (source titles, not a description).
   Descriptions are only split into values on `|`, since they are prose.
2. Each query/candidate pair becomes a **similarity vector**: the cosine
   similarity per text attribute.
3. A **small neural network** classifies the similarity vector: one hidden
   "similarity layer" of 50 units (ReLU), then the match output. As in the
   paper's experiments it is trained with Adam (learning rate 0.01, weight decay
   1e-3), batch size 16, for 20 epochs. The loss weights the matches up to
   balance the classes.
4. **The epoch and the decision threshold are chosen on the validation split**:
   after every epoch the validation pairs are scored, the threshold with the best
   F-beta (`BETA` in `entity_matching/config.py`) is found, and the epoch with the
   best validation F-beta is kept with its threshold (`threshold.json`), which is
   used on the test split.

## Where it differs from the paper

- **LaBSE instead of GloVe**, so names and descriptions in different languages
  and scripts are compared in one embedding space. LaBSE is not fine-tuned (the
  paper's main experiments did not tune the embeddings either).
- **Extra features** besides the cosine per attribute: the IPA similarity of the
  titles, the minimum distance between the coordinates, temporal overlap/gap, and
  the difference in log population (population is a number, so it is not part of
  relational_geography's text). The paper treats every attribute as text; without
  these features the absolute geography and temporal categories would barely
  change the input. Features are standardised on the train split; a missing
  feature (either record lacks the attribute) is set to 0 and flagged with its
  own input.
- Not implemented: the paper's LSTM composition variant, and its LSH blocking
  (candidate generation is done separately, see `candidate_generation/`).

## Compared with the bi-encoder

Both use one LaBSE similarity per attribute plus the same numeric features. The
bi-encoder compares the best-matching pair of values and classifies with XGBoost;
DeepER averages the values of an attribute and classifies with a neural network.

## Running

DeepER is trained and evaluated by the entity matching experiment:

    python -m entity_matching.train   # writes entity_matching/models/deeper/<run>/model.pt + threshold.json
    python -m entity_matching.run     # adds the test split results to entity_matching/results/results.csv
