"""Refine guide-conditioned CT features across adjacent transverse planes."""

from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from surface_context_data import planes
from surface_context_net import SHIFTS, ContextNet, restore_weights

WEIGHTS = Path(__file__).resolve().parent / "docs/surface-spatial-weights.npz"


class AxialMix(nn.Module):
    """Learn how neighboring feature planes should adjust the current plane."""

    def __init__(self, channels, radius):
        super().__init__()
        self.radius = radius
        self.mix = nn.Conv2d(2 * channels, channels, 1, bias=False)
        nn.init.zeros_(self.mix.weight)

    def forward(self, features, columns):
        shape = features.shape
        charts = features.reshape(-1, columns, *shape[1:])
        positions = torch.arange(columns, device=features.device)
        before = charts[:, (positions - self.radius).clamp_min(0)]
        after = charts[:, (positions + self.radius).clamp_max(columns - 1)]
        signals = torch.cat((before + after - 2 * charts, after - before), dim=2)
        return features + self.mix(signals.flatten(0, 1).contiguous(memory_format=torch.channels_last))


class SpatialNet(ContextNet):
    """A transverse CT network with multiscale communication along the guide."""

    def __init__(self):
        super().__init__()
        self.mix1 = AxialMix(20, 1)
        self.mix2 = AxialMix(28, 2)
        self.mix3 = AxialMix(36, 1)
        self.mix_up = AxialMix(16, 1)
        self.column_head = nn.Conv2d(12, len(SHIFTS), 1)

    def forward(self, x):
        batch, cols = x.shape[:2]
        flat = x.flatten(0, 1).contiguous(memory_format=torch.channels_last)
        level0 = self.stem(flat)
        level1 = self.mix1(self.down1(level0), cols)
        level2 = self.mix2(self.down2(level1), cols)
        coarse = self.mix3(self.down3(level2), cols)
        coarse = coarse + self.context(coarse)
        stage2 = self.up2(torch.cat((F.interpolate(coarse, size=level2.shape[-2:], mode="nearest"), level2), dim=1))
        stage1 = self.mix_up(self.up1(
            torch.cat((F.interpolate(stage2, size=level1.shape[-2:], mode="nearest"), level1), dim=1)), cols)
        stage0 = self.up0(torch.cat((F.interpolate(stage1, size=level0.shape[-2:], mode="nearest"), level0), dim=1))
        return torch.cat((self.head(stage0), self.column_head(stage0)), dim=1).reshape(batch, cols, -1, *x.shape[-2:])


@lru_cache(maxsize=2)
def fitted(path=WEIGHTS):
    torch.set_num_threads(1)
    return restore_weights(SpatialNet().to(memory_format=torch.channels_last), path).eval()


def reflect_columns(x):
    """Reverse the along-guide order and keep the CT context channels aligned."""
    reflected = x.flip(1)
    channels = [2, 1, 0, *range(3, x.shape[2])]
    return reflected[:, :, channels]


@torch.inference_mode()
def probabilities(model, slab, tracks, ensemble):
    """Combine evidence in a shared coordinate frame before decoding any depths."""
    features = torch.from_numpy(planes(slab, tracks))[None]
    logits = model(features)[0]
    membership = logits[:, :3].softmax(dim=1)
    across = logits[:, 3:8].sigmoid()
    if ensemble >= 2:
        other = model(features.flip(-1))[0]
        membership = membership + other[:, :3].softmax(dim=1).flip(-1)
        across = across + other[:, 3:8].sigmoid().flip((1, -1))
    if ensemble == 3:
        other = model(reflect_columns(features))[0]
        membership = membership + other[:, :3].softmax(dim=1).flip(0)
        across = across + other[:, 3:8].sigmoid().flip(0)
    return tuple(np.ascontiguousarray((values / ensemble).numpy().transpose(2, 0, 3, 1))
                 for values in (membership, across))
