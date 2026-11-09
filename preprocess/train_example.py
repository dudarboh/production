"""Minimal MLPF training example: Parquet events -> PyTorch Lightning -> tiny MaskFormer-style model.

Each event becomes one point cloud of nodes: calorimeter hits followed by tracks.
A batch is (inputs, targets), each concatenating the events of the batch (no padding):
    inputs:  pos (N, 3), energy (N,), time (N,), node_type (N,), node_event (N,)
    targets: node_label (N,): index of the node's particle within its own event, -1 for noise
             particle_p (K, 3), particle_E (K,), particle_pid (K,), particle_event (K,)

Usage: python train.py --train-files "data/train/*.parquet" --val-files "data/val/*.parquet"
"""

import argparse
import glob
import random

import awkward as ak
import numpy as np
import pytorch_lightning as pl
import torch
import torch.nn.functional as F
from scipy.optimize import linear_sum_assignment
from torch.nn.utils.rnn import pad_sequence
from torch.utils.data import DataLoader, IterableDataset, get_worker_info

TRACK_NODE_TYPE = 4
EVENTS_PER_FILE = 100


def event_to_tensors(event):
    hits = {field: ak.to_numpy(event.hits[field]) for field in event.hits.fields}
    tracks = {field: ak.to_numpy(event.tracks[field]) for field in event.tracks.fields}
    truth = {field: ak.to_numpy(event.truth_particles[field]) for field in event.truth_particles.fields}
    n_tracks = len(tracks["id"])
    inputs = {
        "pos": torch.tensor(np.stack([np.concatenate([hits[c], tracks[c + "_calo"]]) for c in "xyz"], axis=1)),
        "energy": torch.tensor(np.concatenate([hits["E"], np.hypot(np.hypot(tracks["px_calo"], tracks["py_calo"]), tracks["pz_calo"])])),
        "time": torch.tensor(np.concatenate([hits["t"], np.zeros(n_tracks, np.float32)])),
        "node_type": torch.tensor(np.concatenate([hits["subdet"], np.full(n_tracks, TRACK_NODE_TYPE, np.int8)])),
    }
    targets = {
        "node_label": torch.tensor(np.concatenate([hits["truth_id"], tracks["truth_id"]])),
        "particle_p": torch.tensor(np.stack([truth["px"], truth["py"], truth["pz"]], axis=1)),
        "particle_E": torch.tensor(truth["E"]),
        "particle_pid": torch.tensor(truth["pid"]),
    }
    return inputs, targets


class EventDataset(IterableDataset):
    def __init__(self, files):
        self.files = files

    def __len__(self):
        return len(self.files) * EVENTS_PER_FILE

    def __iter__(self):
        worker = get_worker_info()
        files = self.files if worker is None else self.files[worker.id :: worker.num_workers]
        while files:
            for file in random.sample(files, len(files)):
                events = ak.from_parquet(file)
                for index in random.sample(range(len(events)), len(events)):
                    yield event_to_tensors(events[index])


def collate(events):
    event_inputs = [inputs for inputs, targets in events]
    event_targets = [targets for inputs, targets in events]
    inputs = {key: torch.cat([e[key] for e in event_inputs]) for key in event_inputs[0]}
    targets = {key: torch.cat([t[key] for t in event_targets]) for key in event_targets[0]}
    inputs["node_event"] = torch.cat([torch.full((len(e["energy"]),), i) for i, e in enumerate(event_inputs)])
    targets["particle_event"] = torch.cat([torch.full((len(t["particle_E"]),), i) for i, t in enumerate(event_targets)])
    return inputs, targets


class EventDataModule(pl.LightningDataModule):
    def __init__(self, train_files, val_files, batch_size):
        super().__init__()
        self.train_files, self.val_files, self.batch_size = train_files, val_files, batch_size

    def make_dataloader(self, files):
        # Every GPU must get the same number of files, so that all GPUs have the same epoch length; otherwise DDP hangs.
        n_files = len(files) // self.trainer.world_size * self.trainer.world_size
        files_of_this_gpu = files[:n_files][self.trainer.global_rank :: self.trainer.world_size]
        return DataLoader(EventDataset(files_of_this_gpu), batch_size=self.batch_size, collate_fn=collate, num_workers=2)

    def train_dataloader(self):
        return self.make_dataloader(self.train_files)

    def val_dataloader(self):
        return self.make_dataloader(self.val_files)


def mask_cost(logits, truth_masks):
    """BCE + Dice between every predicted mask (Q, n) and every truth mask (K, n): returns (Q, K)."""
    probabilities = logits.sigmoid()
    n_nodes = logits.shape[1]
    bce = (F.softplus(-logits) / n_nodes) @ truth_masks.T + (F.softplus(logits) / n_nodes) @ (1 - truth_masks).T
    dice = 1 - (2 * probabilities @ truth_masks.T + 1) / (probabilities.sum(1)[:, None] + truth_masks.sum(1)[None, :] + 1)
    return bce + dice


class TinyMaskFormer(pl.LightningModule):
    def __init__(self, dim=32, n_queries=300):
        super().__init__()
        self.node_net = torch.nn.Sequential(torch.nn.Linear(9, dim), torch.nn.ReLU(), torch.nn.Linear(dim, dim))
        self.queries = torch.nn.Parameter(torch.randn(n_queries, dim))
        self.cross_attention = torch.nn.MultiheadAttention(dim, num_heads=4, batch_first=True)
        self.objectness_head = torch.nn.Linear(dim, 1)
        self.log_energy_head = torch.nn.Linear(dim, 1)

    def forward(self, inputs):
        features = torch.cat([
            inputs["pos"] / 1000,
            torch.log1p(inputs["energy"])[:, None],
            F.one_hot(inputs["node_type"].long(), TRACK_NODE_TYPE + 1),
        ], dim=1)
        nodes_per_event = torch.bincount(inputs["node_event"]).tolist()
        nodes = pad_sequence(torch.split(self.node_net(features), nodes_per_event), batch_first=True)
        is_real_node = pad_sequence(torch.split(torch.ones_like(inputs["energy"], dtype=torch.bool), nodes_per_event), batch_first=True)
        queries, _ = self.cross_attention(self.queries.expand(len(nodes), -1, -1), nodes, nodes, key_padding_mask=~is_real_node)
        mask_logits = queries @ nodes.transpose(1, 2)
        return mask_logits, self.objectness_head(queries).squeeze(-1), self.log_energy_head(queries).squeeze(-1)

    def compute_loss(self, batch):
        inputs, targets = batch
        mask_logits, objectness_logits, log_energy = self(inputs)
        loss = 0
        for event in range(len(mask_logits)):
            label = targets["node_label"][inputs["node_event"] == event]
            truth_E = targets["particle_E"][targets["particle_event"] == event]
            truth_masks = (label[None, :] == torch.arange(len(truth_E), device=self.device)[:, None]).float()
            logits = mask_logits[event, :, : len(label)]
            query_index, truth_index = linear_sum_assignment(mask_cost(logits, truth_masks).detach().float().cpu().numpy())
            is_matched = torch.zeros_like(objectness_logits[event])
            is_matched[query_index] = 1
            loss = loss + mask_cost(logits[query_index], truth_masks[truth_index]).diagonal().mean()
            loss = loss + F.binary_cross_entropy_with_logits(objectness_logits[event], is_matched)
            loss = loss + F.l1_loss(log_energy[event, query_index], truth_E[truth_index].log())
        return loss / len(mask_logits)

    def training_step(self, batch, batch_index):
        loss = self.compute_loss(batch)
        self.log("train_loss", loss, prog_bar=True, batch_size=int(batch[0]["node_event"].max()) + 1)
        return loss

    def validation_step(self, batch, batch_index):
        self.log("val_loss", self.compute_loss(batch), sync_dist=True, batch_size=int(batch[0]["node_event"].max()) + 1)

    def configure_optimizers(self):
        return torch.optim.Adam(self.parameters(), lr=1e-3)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Train a tiny MaskFormer-style MLPF model on Parquet events.")
    parser.add_argument("--train-files", required=True, help='glob pattern, e.g. "data/train/*.parquet"')
    parser.add_argument("--val-files", required=True, help='glob pattern, e.g. "data/val/*.parquet"')
    parser.add_argument("--batch-size", type=int, default=4)
    parser.add_argument("--max-epochs", type=int, default=2)
    parser.add_argument("--precision", default="bf16-mixed", help="e.g. bf16-mixed, 16-mixed (for T4/V100), 32")
    args = parser.parse_args()

    model = TinyMaskFormer()
    data_module = EventDataModule(sorted(glob.glob(args.train_files)), sorted(glob.glob(args.val_files)), args.batch_size)
    trainer = pl.Trainer(max_epochs=args.max_epochs, accelerator="auto", devices="auto", precision=args.precision)
    trainer.fit(model, data_module)
