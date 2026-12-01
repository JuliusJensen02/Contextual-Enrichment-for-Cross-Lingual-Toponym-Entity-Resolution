"""Ditto's model and training loop (adapted from megagonlabs/ditto, see LICENSE)."""
import os

import numpy as np
import sklearn.metrics as metrics
import torch
import torch.nn as nn
from torch.optim import AdamW
from torch.utils import data
from transformers import AutoModel, get_linear_schedule_with_warmup

from .dataset import LANGUAGE_MODELS


class DittoModel(nn.Module):
    """A pre-trained language model with a linear match / no-match layer on the [CLS] token."""

    def __init__(self, device="cuda", lm="distilbert"):
        super().__init__()
        self.bert = AutoModel.from_pretrained(LANGUAGE_MODELS.get(lm, lm))
        self.device = device
        self.fc = nn.Linear(self.bert.config.hidden_size, 2)

    def forward(self, x):
        return self.fc(self.bert(x.to(self.device))[0][:, 0, :])


def evaluate(model, iterator, threshold=None):
    """F1 at the given threshold, or (best F1, its threshold) when no threshold is given."""
    probabilities, labels = [], []
    with torch.no_grad():
        for x, y in iterator:
            probabilities += model(x).softmax(dim=1)[:, 1].cpu().numpy().tolist()
            labels += y.cpu().numpy().tolist()

    if threshold is not None:
        return metrics.f1_score(labels, [p > threshold for p in probabilities])
    best_threshold, best_f1 = 0.5, 0.0
    for candidate in np.arange(0.0, 1.0, 0.05):
        f1 = metrics.f1_score(labels, [p > candidate for p in probabilities])
        if f1 > best_f1:
            best_threshold, best_f1 = candidate, f1
    return best_f1, best_threshold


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


def train(trainset, validset, testset, hp):
    """Train for hp.n_epochs and save the model of the epoch with the best validation F1 to
    <hp.logdir>/<hp.task>/model.pt."""
    def loader(dataset, batch_size, shuffle=False):
        return data.DataLoader(dataset=dataset, batch_size=batch_size, shuffle=shuffle, num_workers=0,
                               collate_fn=dataset.pad)

    train_iter = loader(trainset, hp.batch_size, shuffle=True)
    valid_iter = loader(validset, hp.batch_size * 16)
    test_iter = loader(testset, hp.batch_size * 16)

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model = DittoModel(device=device, lm=hp.lm).to(device)
    optimizer = AdamW(model.parameters(), lr=hp.lr)
    num_steps = ((len(trainset) + hp.batch_size - 1) // hp.batch_size) * hp.n_epochs
    scheduler = get_linear_schedule_with_warmup(optimizer, num_warmup_steps=0, num_training_steps=num_steps)

    best_dev_f1 = best_test_f1 = 0.0
    for epoch in range(1, hp.n_epochs + 1):
        model.train()
        train_step(train_iter, model, optimizer, scheduler, hp)

        model.eval()
        dev_f1, threshold = evaluate(model, valid_iter)
        test_f1 = evaluate(model, test_iter, threshold=threshold)
        if dev_f1 > best_dev_f1:
            best_dev_f1, best_test_f1 = dev_f1, test_f1
            directory = os.path.join(hp.logdir, hp.task)
            os.makedirs(directory, exist_ok=True)
            torch.save({"model": model.state_dict(), "optimizer": optimizer.state_dict(),
                        "scheduler": scheduler.state_dict(), "epoch": epoch}, os.path.join(directory, "model.pt"))
        print(f"epoch {epoch}: dev_f1={dev_f1}, f1={test_f1}, best_f1={best_test_f1}")
