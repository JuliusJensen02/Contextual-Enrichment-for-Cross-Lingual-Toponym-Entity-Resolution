# DeepER

1. Represent each populated text attribute with a multilingual LaBSE vector:
   the title plus one per attribute category of `experiments/data_preparation.py`
   (name_variants, relation, classification, description). When an attribute has
   several values (e.g. name variants), their vectors are mean-pooled.
2. Build an attribute-wise similarity vector for each query/candidate pair,
   plus IPA similarity, minimum coordinate distance, and temporal overlap/gap.
3. Train a balanced random forest on labelled matches and non-matches. Missing
   features are imputed with 0 and flagged with missingness indicators.

LaBSE replaces the paper's monolingual GloVe lookup so names and descriptions
from different languages are compared in a shared embedding space.

## Usage

```python
from experiments import load_pairs
from experiments.matching import call_matching_methods
from Methods.deepER.deeper import train_classifier, save_classifier, load_classifier

train_pairs = load_pairs(test_set, source, target, categories, dataset_type="train")
classifier = train_classifier(train_pairs)
save_classifier(classifier, "deeper_model.joblib")   # optional; reload with load_classifier

test_pairs = load_pairs(test_set, source, target, categories, dataset_type="test")
results = call_matching_methods(test_pairs, methods=("deeper",), deeper_classifier=classifier, deeper_threshold=0.5)
```

`results["deeper"]` contains one list per query with
`{"candidate": id, "match": bool, "probability": float}` per candidate, the
same format as Ditto.
