"""Compact two-dimensional network for CT sheet membership and cross-row affinity."""

from functools import lru_cache
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F

from surface_context_data import CHANNELS, planes

SHIFTS = tuple(range(-2, 3))
WEIGHTS = Path(__file__).resolve().parent / "docs/surface-context-weights.npz"


def conv(in_channels, out_channels, stride=1, dilation=1, kernel=3):
    return nn.Sequential(
        nn.Conv2d(in_channels, out_channels, kernel, stride, padding=dilation * (kernel // 2),
                  dilation=dilation, bias=False),
        nn.BatchNorm2d(out_channels),
        nn.SiLU(),
    )


class ContextNet(nn.Module):
    """Combine local texture with a receptive field spanning both sides of the guide."""

    def __init__(self):
        super().__init__()
        self.stem = conv(CHANNELS, 12)
        self.down1 = conv(12, 20, stride=2)
        self.down2 = conv(20, 28, stride=2)
        self.down3 = conv(28, 36, stride=2)
        self.context = nn.Sequential(conv(36, 36, dilation=2), conv(36, 36))
        self.up2 = conv(36 + 28, 24)
        self.up1 = conv(24 + 20, 16)
        self.up0 = conv(16 + 12, 12)
        self.head = nn.Conv2d(12, 3 + len(SHIFTS), 1)

    def forward(self, x):
        level0 = self.stem(x)
        level1 = self.down1(level0)
        level2 = self.down2(level1)
        coarse = self.down3(level2)
        coarse = coarse + self.context(coarse)
        for skip, block in ((level2, self.up2), (level1, self.up1), (level0, self.up0)):
            coarse = F.interpolate(coarse, size=skip.shape[-2:], mode="nearest")
            coarse = block(torch.cat((coarse, skip), dim=1))
        return self.head(coarse)


def save_weights(model, path):
    """Store tensor arrays without serializing executable objects."""
    arrays = {name: tensor.detach().cpu().numpy() for name, tensor in model.state_dict().items()}
    with path.open("wb") as handle:
        np.savez_compressed(handle, **arrays)


def restore_weights(model, path):
    with np.load(path, allow_pickle=False) as archive:
        model.load_state_dict({name: torch.from_numpy(archive[name]) for name in archive.files})
    return model


@lru_cache(maxsize=2)
def load_weights(path=WEIGHTS):
    torch.set_num_threads(1)
    model = ContextNet().to(memory_format=torch.channels_last)
    return restore_weights(model, path).eval()


@torch.inference_mode()
def predict_sections(model, slab, tracks, *, reflect=False):
    features = torch.from_numpy(planes(slab, tracks)).to(memory_format=torch.channels_last)
    output = model(features)
    classes = output[:, :3].softmax(dim=1)
    affinity = torch.sigmoid(output[:, 3:])
    if reflect:
        reversed_depth = model(features.flip(-1).contiguous(memory_format=torch.channels_last))
        classes = .5 * (classes + reversed_depth[:, :3].softmax(dim=1).flip(-1))
        affinity = .5 * (affinity + torch.sigmoid(reversed_depth[:, 3:]).flip((1, -1)))
    classes = classes.numpy().transpose(2, 0, 3, 1)
    affinity = affinity.numpy().transpose(2, 0, 3, 1)
    return np.ascontiguousarray(classes), np.ascontiguousarray(affinity)
