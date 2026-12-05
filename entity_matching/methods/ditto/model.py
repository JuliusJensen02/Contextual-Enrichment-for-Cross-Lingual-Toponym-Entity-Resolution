"""Ditto's model and training loop (adapted from megagonlabs/ditto, see LICENSE)."""
import os

import numpy as np
import torch
import torch.nn as nn
from torch.optim import AdamW
from torch.utils import data
from transformers import AutoModel, get_linear_schedule_with_warmup

from entity_matching.metrics import tune_threshold

from .dataset import LANGUAGE_MODELS


class DittoModel(nn.Module):
    """A pre-trained language model with a linear match / no-match layer on the [CLS] token."""

    def __init__(self, device="cuda", lm="distilbert"):
        super().__init__()
        self.bert = AutoModel.from_pretrained(LANGUAGE_MODELS.get(lm, lm))
        self.device = device
        self.fc = nn.Linear(self.bert.config.hidden_size, 2)

    def forward(self, x):
        """Match / no-match logits; the padding at the end of the shorter sequences of a batch is masked out, so a
        pair gets the same prediction whatever it is batched with."""
        x = x.to(self.device)
        mask = (x != self.bert.config.pad_token_id).long()
        return self.fc(self.bert(x, attention_mask=mask)[0][:, 0, :])


def evaluate(model, iterator, beta: float) -> float:
    """The best F-beta over all thresholds, chosen the same way as the threshold used on the test split."""
    probabilities, labels = [], []
    with torch.no_grad():
        for x, y in iterator:
            probabilities += model(x).softmax(dim=1)[:, 1].cpu().numpy().tolist()
            labels += y.cpu().numpy().tolist()

    _, best_f = tune_threshold(np.array(labels), np.array(probabilities), beta)
    return best_f


def train_step(train_iter, model, optimizer, scheduler, hp):
    """One epoch of training."""
    loss_weights = None
    if hp.class_weighted:
        labels = torch.tensor(train_iter.dataset.labels, dtype=torch.long)
        counts = torch.bincount(labels, minlength=2).float()
        if torch.all(counts > 0):
            loss_weights = (len(labels) / (2 * counts)).to(model.device)
    criterion = nn.CrossEntropyLoss(weight=loss_weights)

    for i, (x, y) in enumerate(train_iter):
        optimizer.zero_grad()
        loss = criterion(model(x), y.to(model.device))
        loss.backward()
        optimizer.step()
        scheduler.step()
        if i % 10 == 0:
            print(f"step: {i}, loss: {loss.item()}")


def train(trainset, validset, hp):
    """Train for hp.n_epochs and save the model of the epoch with the best validation F-beta (hp.beta) to
    <hp.logdir>/<hp.task>/model.pt."""
    def loader(dataset, batch_size, shuffle=False):
        return data.DataLoader(dataset=dataset, batch_size=batch_size, shuffle=shuffle, num_workers=0,
                               collate_fn=dataset.pad)

    train_iter = loader(trainset, hp.batch_size, shuffle=True)
    valid_iter = loader(validset, hp.batch_size * 16)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = DittoModel(device=device, lm=hp.lm).to(device)
    optimizer = AdamW(model.parameters(), lr=hp.lr)
    num_steps = ((len(trainset) + hp.batch_size - 1) // hp.batch_size) * hp.n_epochs
    scheduler = get_linear_schedule_with_warmup(optimizer, num_warmup_steps=0, num_training_steps=num_steps)

    best_dev_f = 0.0
    for epoch in range(1, hp.n_epochs + 1):
        model.train()
        train_step(train_iter, model, optimizer, scheduler, hp)

        model.eval()
        dev_f = evaluate(model, valid_iter, hp.beta)
        if dev_f > best_dev_f:
            best_dev_f = dev_f
            directory = os.path.join(hp.logdir, hp.task)
            os.makedirs(directory, exist_ok=True)
            torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                        "scheduler": scheduler.state_dict(), "epoch": epoch}, os.path.join(directory, "model.pt"))
        print(f"epoch {epoch}: dev_f{hp.beta:g}={dev_f}, best_dev_f{hp.beta:g}={best_dev_f}")
