"""Ditto's dataset: serialized record pairs, tokenized as one sequence (adapted from megagonlabs/ditto)."""
import torch
from torch.utils import data
from transformers import AutoTokenizer

# Short names for the pre-trained language models; any other Hugging Face model name also works.
LANGUAGE_MODELS = {"roberta": "roberta-base", "distilbert": "distilbert/distilbert-base-multilingual-cased"}


class DittoDataset(data.Dataset):
    """Lines of the form "<left>\\t<right>\\t<label>"."""

    def __init__(self, lines: list[str], max_len: int = 256, lm: str = "distilbert"):
        self.tokenizer = AutoTokenizer.from_pretrained(LANGUAGE_MODELS.get(lm, lm))
        self.max_len = max_len
        self.pairs, self.labels = [], []
        for line in lines:
            left, right, label = line.strip().split("\t")
            self.pairs.append((left, right))
            self.labels.append(int(label))

    def __len__(self):
        return len(self.pairs)

    def __getitem__(self, index):
        left, right = self.pairs[index]
        tokens = self.tokenizer.encode(text=left, text_pair=right, max_length=self.max_len, truncation=True)
        return tokens, self.labels[index]

    def pad(self, batch):
        """Pad a batch of (tokens, label) items to the same length with the language model's padding token, which
        DittoModel masks out."""
        tokens, labels = zip(*batch)
        max_len = max(len(t) for t in tokens)
        padding = self.tokenizer.pad_token_id
        return torch.LongTensor([t + [padding] * (max_len - len(t)) for t in tokens]), torch.LongTensor(labels)
