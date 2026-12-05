import torch

from data_loader import DatasetName, Record
from entity_matching.methods.ditto.ditto import serialize
from entity_matching.methods.ditto.model import evaluate


def test_serialize_keeps_only_non_empty_attributes_on_one_line():
    record = Record(DatasetName.KIMA, "k1", title="Cairo", lat="30.04", description="a city\ton the\nNile")

    assert serialize(record) == "COL title VAL Cairo COL lat VAL 30.04 COL description VAL a city on the Nile"


def test_evaluate_scores_epochs_with_the_given_f_beta():
    # match probabilities 0.9, 0.6, 0.3, 0.2 for labels 1, 0, 1, 0: the best threshold is 0.3
    # (precision 2/3, recall 1), giving F1 = 0.8 and F5 = 0.981
    logits = torch.log(torch.tensor([[0.1, 0.9], [0.4, 0.6], [0.7, 0.3], [0.8, 0.2]]))
    batches = [(logits, torch.tensor([1, 0, 1, 0]))]

    assert round(evaluate(lambda x: x, batches, beta=1.0), 3) == 0.8
    assert round(evaluate(lambda x: x, batches, beta=5.0), 3) == 0.981


def test_a_pair_gets_the_same_prediction_whatever_it_is_batched_with():
    from entity_matching.methods.ditto.dataset import DittoDataset
    from entity_matching.methods.ditto.model import DittoModel

    torch.manual_seed(0)
    model = DittoModel(device="cpu").eval()
    dataset = DittoDataset(["COL title VAL Cairo\tCOL title VAL Al-Qahira\t1",
                            "COL title VAL Alexandria on the Mediterranean coast of Egypt\tCOL title VAL Iskandariya\t0"])
    alone, _ = dataset.pad([dataset[0]])
    batched, _ = dataset.pad([dataset[0], dataset[1]])

    with torch.no_grad():
        assert batched.shape[1] > alone.shape[1]  # the short pair is padded in the batch
        assert torch.allclose(model(alone)[0], model(batched)[0], atol=1e-5)
