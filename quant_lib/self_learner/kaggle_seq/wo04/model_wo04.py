"""WO-04 mirror-decoupled causal TCN encoder.

128D = [112D even-symmetric shape | 16D odd-antisymmetric direction].
Same parameter count and causal dilated TCN backbone as kaggle_seq.model.Encoder;
only the mirror combination changes from full averaging to even/odd decoupling.
"""
import torch
from torch import nn
import torch.nn.functional as F

SHAPE_DIM = 112
DIR_DIM = 16


def mirror_transform(x):
    """Mirror channels: negate signed channels, swap upper/lower wick (2<->3),
    keep range channel (4) positive. Works for 5ch (price) and 33ch (full)."""
    parity = torch.ones(x.shape[-1], device=x.device, dtype=x.dtype)
    parity[:2] = -1
    if x.shape[-1] > 5:
        parity[5:] = -1
    permutation = torch.arange(x.shape[-1], device=x.device)
    permutation[2] = 3
    permutation[3] = 2
    return x[..., permutation] * parity, permutation, parity


class EncoderWO04(nn.Module):
    def __init__(self, channels, width=64):
        super().__init__()
        self.channels = channels
        self.input = nn.Conv1d(channels * 2, width, 1)
        self.blocks = nn.ModuleList(
            [nn.Conv1d(width, width, 3, dilation=2 ** i) for i in range(8)])
        self.projection = nn.Linear(width, 128)
        self.reconstruction = nn.Conv1d(width, channels, 1)

    def _encode(self, x, mask):
        h = self.input(torch.cat([x, mask.to(x.dtype)], -1).transpose(1, 2))
        for i, layer in enumerate(self.blocks):
            h = h + F.gelu(layer(F.pad(h, (2 * 2 ** i, 0))))
        z = self.projection(h[:, :, -1])
        return z, self.reconstruction(h).transpose(1, 2)

    def forward(self, x, mask):
        xm, permutation, parity = mirror_transform(x)
        mm = mask[..., permutation]
        z, r = self._encode(x, mask)
        zm, rm = self._encode(xm, mm)
        z_shape = (z[:, :SHAPE_DIM] + zm[:, :SHAPE_DIM]) / 2
        z_dir = (z[:, SHAPE_DIM:] - zm[:, SHAPE_DIM:]) / 2
        z_out = torch.cat([z_shape, z_dir], dim=-1)
        reconstruction = (r + rm[..., permutation] * parity) / 2
        return z_out, F.normalize(z_out, dim=-1), reconstruction


def vicreg(a, b):
    invariance = F.mse_loss(a, b)
    variance = sum(
        F.relu(1 - torch.sqrt(z.var(0, unbiased=False) + 1e-4)).mean()
        for z in (a, b))
    covariance = 0
    for z in (a, b):
        z = z - z.mean(0)
        cov = z.T @ z / max(len(z) - 1, 1)
        covariance += (cov.square().sum() - cov.diag().square().sum()) / z.shape[1]
    return 25 * invariance + 25 * variance + covariance
