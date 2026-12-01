# Ditto

Ditto (Li et al., 2020): a record pair is serialized as one text sequence and a
pre-trained language model is fine-tuned to classify it as match / no match.

`model.py` and `dataset.py` are adapted from
[megagonlabs/ditto](https://github.com/megagonlabs/ditto) (Apache 2.0, see
`LICENSE`). Left out of the original: data augmentation (MixDA), domain knowledge
injection, summarization, mixed precision and the benchmark scripts. Added: a
class-weighted loss.

`ditto.py` connects it to our Pairs:

- Every non-empty attribute of a record becomes `COL <attribute> VAL <value>`;
  training and prediction use the same serialization.
- The model is fine-tuned on the train split (`DITTO_*` in
  `entity_matching/config.py`, default multilingual DistilBERT); the epoch with the
  best validation F1 is saved.
- On the test split a pair is a match when its probability is at least 0.5
  (not yet tuned on the validation split).

Training needs a GPU (`torch.cuda.is_available()`, which also covers ROCm builds
of PyTorch for AMD GPUs).

## Running

    python -m entity_matching.train   # writes entity_matching/models/ditto/<run>/model.pt
    python -m entity_matching.run     # adds the test split results to entity_matching/results/results.csv
