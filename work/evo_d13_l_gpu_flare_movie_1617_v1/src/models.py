"""FlareMovieNet, baseline MLPs, per-sample shuffler, synthetic video gates, and MPS/CPU trainer."""
from __future__ import annotations

import math
import time
import traceback
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F
from sklearn.metrics import roc_auc_score

SEEDS = (17, 42, 89)
MAX_EPOCHS, BATCH_SIZE, LR, WEIGHT_DECAY = 22, 128, 1.5e-3, 2e-2


def wilson_ci_pct(k: int, n: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    if n <= 0:
        return 0.0, 0.0
    p = float(k) / float(n)
    den = 1.0 + z * z / float(n)
    ctr = (p + z * z / (2.0 * n)) / den
    rad = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / float(n))) / den
    return round(100.0 * max(0.0, ctr - rad), 2), round(100.0 * min(1.0, ctr + rad), 2)


def safe_auc(y_true: np.ndarray, y_score: np.ndarray) -> float:
    y = np.asarray(y_true, dtype=np.int8)
    return 0.5 if (len(y) == 0 or len(np.unique(y)) < 2) else float(roc_auc_score(y, y_score))


def count_parameters(model: nn.Module) -> int:
    return int(sum(p.numel() for p in model.parameters() if p.requires_grad))


def shuffle_frames_per_sample(x: np.ndarray, mask: np.ndarray, seed: int) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    n = x.shape[0]
    xo, mo, perms = np.empty_like(x), np.empty_like(mask), np.empty((n, 63), dtype=np.int16)
    for i in range(n):
        p = rng.permutation(63)
        perms[i], xo[i, :63], mo[i, :63] = p, x[i, p], mask[i, p]
    xo[:, 63], mo[:, 63] = x[:, 63], mask[:, 63]
    return xo, mo, perms


def extract_unordered_bag_128(movies: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    n, _, c = movies.shape
    out = np.zeros((n, c * 4), dtype=np.float32)
    for i in range(n):
        arr = movies[i, valid_mask[i], :]
        out[i, 0:c], out[i, c:2 * c] = arr.mean(axis=0), arr.std(axis=0)
        out[i, 2 * c:3 * c], out[i, 3 * c:4 * c] = arr.min(axis=0), arr.max(axis=0)
    return out


class FlareMovieNet(nn.Module):
    """Multi-scale 1D-CNN + unidirectional GRU + masked causal attention (~49K-53K params)."""

    def __init__(self, c_in: int = 32, use_tf: bool = True, ctx_dim: int = 0):
        super().__init__()
        self.c3 = nn.Sequential(nn.Conv1d(c_in, 16, 3, padding=1), nn.GroupNorm(4, 16), nn.GELU())
        self.c7 = nn.Sequential(nn.Conv1d(c_in, 16, 7, padding=3), nn.GroupNorm(4, 16), nn.GELU())
        self.c15 = nn.Sequential(nn.Conv1d(c_in, 16, 15, padding=7), nn.GroupNorm(4, 16), nn.GELU())
        self.drop1d = nn.Dropout1d(0.25)
        self.gru = nn.GRU(48, 48, batch_first=True)
        self.attn = nn.Sequential(nn.Linear(48, 24), nn.Tanh(), nn.Linear(24, 1))
        self.use_tf, self.ctx_dim, z_dim = use_tf, ctx_dim, 96
        if use_tf:
            self.tf_proj = nn.Linear(4, 8); z_dim += 8
        if ctx_dim > 0:
            self.ctx_proj = nn.Sequential(nn.Linear(ctx_dim, 16), nn.LayerNorm(16), nn.GELU()); z_dim += 16
        self.head_mlp = nn.Sequential(
            nn.Dropout(0.35), nn.Linear(z_dim, 128), nn.LayerNorm(128), nn.GELU(),
            nn.Dropout(0.20), nn.Linear(128, 64), nn.GELU(),
        )
        self.head_out = nn.Linear(64, 3)

    def forward(self, x: torch.Tensor, mask: torch.Tensor, tf_oh: torch.Tensor | None = None, ctx: torch.Tensor | None = None):
        xt = x.transpose(1, 2)
        h = self.drop1d(torch.cat([self.c3(xt), self.c7(xt), self.c15(xt)], dim=1)).transpose(1, 2)
        g, _ = self.gru(h)
        alpha = torch.softmax(self.attn(g).squeeze(-1).masked_fill(~mask, -1e9), dim=1)
        zs = [g[:, -1, :], torch.sum(g * alpha.unsqueeze(-1), dim=1)]
        if self.use_tf and tf_oh is not None:
            zs.append(self.tf_proj(tf_oh))
        if self.ctx_dim > 0 and ctx is not None:
            zs.append(self.ctx_proj(ctx))
        o = self.head_out(self.head_mlp(torch.cat(zs, dim=1)))
        return o[:, 0], o[:, 1], o[:, 2], alpha


class DualHeadTabularMLP(nn.Module):
    def __init__(self, in_dim: int, use_tf: bool = True):
        super().__init__()
        self.use_tf = use_tf
        d = in_dim + (8 if use_tf else 0)
        if use_tf:
            self.tf_proj = nn.Linear(4, 8)
        self.net = nn.Sequential(
            nn.Linear(d, 96), nn.LayerNorm(96), nn.GELU(), nn.Dropout(0.35),
            nn.Linear(96, 48), nn.LayerNorm(48), nn.GELU(), nn.Dropout(0.20), nn.Linear(48, 3),
        )

    def forward(self, x: torch.Tensor, tf_oh: torch.Tensor | None = None):
        z = torch.cat([x, self.tf_proj(tf_oh)], dim=1) if (self.use_tf and tf_oh is not None) else x
        o = self.net(z)
        return o[:, 0], o[:, 1], o[:, 2]


def joint_loss(l2, l15, r_hat, y2, y15, r_true) -> torch.Tensor:
    return (
        0.50 * F.binary_cross_entropy_with_logits(l2, y2)
        + 0.20 * F.binary_cross_entropy_with_logits(l15, y15)
        + 0.30 * F.huber_loss(r_hat, torch.clamp(r_true, -1.5, 6.0), delta=1.0)
    )


def standardize_movies_train_only(m_tr: np.ndarray, v_tr: np.ndarray, pairs: List[Tuple[np.ndarray, np.ndarray]]):
    vals = m_tr[v_tr]
    mu = vals.mean(axis=0, dtype=np.float64).astype(np.float32)
    sd = np.maximum(vals.std(axis=0, dtype=np.float64), 1e-6).astype(np.float32)
    outs = []
    for arr, msk in pairs:
        z = np.clip((arr - mu[None, None, :]) / sd[None, None, :], -6.0, 6.0).astype(np.float32)
        z[~msk] = 0.0
        outs.append(z)
    return outs, mu, sd


def standardize_2d_train_only(x_tr: np.ndarray, arrays: List[np.ndarray]):
    mu = x_tr.mean(axis=0, dtype=np.float64).astype(np.float32)
    sd = np.maximum(x_tr.std(axis=0, dtype=np.float64), 1e-6).astype(np.float32)
    return [np.clip((a - mu[None, :]) / sd[None, :], -6.0, 6.0).astype(np.float32) for a in arrays], mu, sd


def eval_movie_batched(model: FlareMovieNet, x: np.ndarray, mask: np.ndarray, tf_oh, ctx, device: torch.device, bs: int = 512):
    model.eval(); n = len(x)
    p2, p15, rh = np.empty(n, dtype=np.float32), np.empty(n, dtype=np.float32), np.empty(n, dtype=np.float32)
    al = np.empty((n, 64), dtype=np.float32)
    with torch.no_grad():
        for st in range(0, n, bs):
            ed = min(n, st + bs)
            l2, l15, r, a = model(
                torch.from_numpy(x[st:ed]).to(device), torch.from_numpy(mask[st:ed]).to(device),
                torch.from_numpy(tf_oh[st:ed]).to(device) if tf_oh is not None else None,
                torch.from_numpy(ctx[st:ed]).to(device) if ctx is not None else None,
            )
            p2[st:ed], p15[st:ed], rh[st:ed], al[st:ed] = torch.sigmoid(l2).cpu().numpy(), torch.sigmoid(l15).cpu().numpy(), r.cpu().numpy(), a.cpu().numpy()
    return p2, p15, rh, al


def _train_movie_core(
    m_tr, v_tr, tf_tr, c_tr, y2_tr, y15_tr, rr_tr, m_va, v_va, tf_va, c_va, y2_va, y15_va, rr_va,
    use_tf: bool, ctx_dim: int, seed: int, device: torch.device, epochs: int = MAX_EPOCHS, early_stop: bool = True,
):
    np.random.seed(seed); torch.manual_seed(seed)
    model = FlareMovieNet(c_in=m_tr.shape[2], use_tf=use_tf, ctx_dim=ctx_dim).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    tx_tr, tv_tr = torch.from_numpy(m_tr).to(device), torch.from_numpy(v_tr).to(device)
    tt_tr = torch.from_numpy(tf_tr).to(device) if (use_tf and tf_tr is not None) else None
    tc_tr = torch.from_numpy(c_tr).to(device) if (ctx_dim > 0 and c_tr is not None) else None
    ty2_tr, ty15_tr, trr_tr = [torch.from_numpy(a.astype(np.float32)).to(device) for a in (y2_tr, y15_tr, rr_tr)]
    tx_va, tv_va = torch.from_numpy(m_va).to(device), torch.from_numpy(v_va).to(device)
    tt_va = torch.from_numpy(tf_va).to(device) if (use_tf and tf_va is not None) else None
    tc_va = torch.from_numpy(c_va).to(device) if (ctx_dim > 0 and c_va is not None) else None
    ty2_va, ty15_va, trr_va = [torch.from_numpy(a.astype(np.float32)).to(device) for a in (y2_va, y15_va, rr_va)]
    n_tr, best_loss, best_ep, best_st = len(m_tr), float("inf"), 0, None
    t0 = time.perf_counter()
    for ep in range(1, epochs + 1):
        model.train(); perm = torch.randperm(n_tr, device=device)
        for st in range(0, n_tr, BATCH_SIZE):
            bi = perm[st:st + BATCH_SIZE]
            l2, l15, rh, _ = model(tx_tr[bi], tv_tr[bi], tt_tr[bi] if tt_tr is not None else None, tc_tr[bi] if tc_tr is not None else None)
            loss = joint_loss(l2, l15, rh, ty2_tr[bi], ty15_tr[bi], trr_tr[bi])
            opt.zero_grad(set_to_none=True); loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0); opt.step()
        sched.step(); model.eval()
        with torch.no_grad():
            vl = float(joint_loss(*model(tx_va, tv_va, tt_va, tc_va)[:3], ty2_va, ty15_va, trr_va).item())
        if (not early_stop) or (vl < best_loss):
            best_loss, best_ep = vl, ep
            best_st = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    if device.type == "mps":
        torch.mps.synchronize()
    elif device.type == "cuda":
        torch.cuda.synchronize()
    dt = time.perf_counter() - t0
    if best_st is not None:
        model.load_state_dict(best_st)
    return model, {"best_epoch": best_ep, "best_val_loss": round(best_loss, 5), "elapsed_s": round(dt, 3), "n_params": count_parameters(model), "device_used": str(device)}


def train_one_movie_seed(*args, device: torch.device, fallback_log: Path | None = None, **kwargs):
    try:
        mdl, info = _train_movie_core(*args, device=device, **kwargs)
        return mdl, info, device
    except RuntimeError:
        if device.type != "mps":
            raise
        if fallback_log is not None:
            fallback_log.write_text(traceback.format_exc(), encoding="utf-8")
        cpu = torch.device("cpu")
        mdl, info = _train_movie_core(*args, device=cpu, **kwargs)
        info["mps_fallback_to_cpu"] = True
        return mdl, info, cpu


def train_one_tabular_mlp_seed(x_tr, tf_tr, y2_tr, y15_tr, rr_tr, x_va, tf_va, y2_va, y15_va, rr_va, use_tf: bool, seed: int, device: torch.device, epochs: int = MAX_EPOCHS):
    np.random.seed(seed); torch.manual_seed(seed)
    model = DualHeadTabularMLP(in_dim=x_tr.shape[1], use_tf=use_tf).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)
    tx_tr = torch.from_numpy(x_tr).to(device)
    tt_tr = torch.from_numpy(tf_tr).to(device) if (use_tf and tf_tr is not None) else None
    ty2_tr, ty15_tr, trr_tr = [torch.from_numpy(a.astype(np.float32)).to(device) for a in (y2_tr, y15_tr, rr_tr)]
    tx_va = torch.from_numpy(x_va).to(device)
    tt_va = torch.from_numpy(tf_va).to(device) if (use_tf and tf_va is not None) else None
    ty2_va, ty15_va, trr_va = [torch.from_numpy(a.astype(np.float32)).to(device) for a in (y2_va, y15_va, rr_va)]
    best_l, best_ep, best_st = float("inf"), 0, None
    for ep in range(1, epochs + 1):
        model.train(); perm = torch.randperm(len(x_tr), device=device)
        for st in range(0, len(x_tr), BATCH_SIZE):
            bi = perm[st:st + BATCH_SIZE]
            loss = joint_loss(*model(tx_tr[bi], tt_tr[bi] if tt_tr is not None else None), ty2_tr[bi], ty15_tr[bi], trr_tr[bi])
            opt.zero_grad(set_to_none=True); loss.backward(); nn.utils.clip_grad_norm_(model.parameters(), 2.0); opt.step()
        sched.step(); model.eval()
        with torch.no_grad():
            vl = float(joint_loss(*model(tx_va, tt_va), ty2_va, ty15_va, trr_va).item())
        if vl < best_l:
            best_l, best_ep, best_st = vl, ep, {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    if best_st is not None:
        model.load_state_dict(best_st)
    return model, {"best_epoch": best_ep, "best_val_loss": round(best_l, 5), "n_params": count_parameters(model)}


def eval_tabular_mlp(model: DualHeadTabularMLP, x: np.ndarray, tf_oh, device: torch.device):
    model.eval()
    with torch.no_grad():
        l2, l15, rh = model(torch.from_numpy(x).to(device), torch.from_numpy(tf_oh).to(device) if tf_oh is not None else None)
        return torch.sigmoid(l2).cpu().numpy(), torch.sigmoid(l15).cpu().numpy(), rh.cpu().numpy()


def generate_syn01_arrow_of_time(n: int = 2400, seed: int = 101):
    rng, t, half = np.random.default_rng(seed), np.linspace(0.0, 1.0, 64, dtype=np.float32), n // 2
    bw = (-0.8 * np.sin(np.pi * np.power(t, 1.8)) + 0.55 * np.exp(-((t - 0.88) / 0.10) ** 2)).astype(np.float32)
    bv, ba = np.gradient(bw).astype(np.float32), np.gradient(np.gradient(bw)).astype(np.float32)
    X, y = np.zeros((n, 64, 32), dtype=np.float32), np.zeros(n, dtype=np.int8)
    for i in range(half):
        amp, sh = float(rng.uniform(0.6, 1.5)), float(rng.uniform(-0.2, 0.2))
        seq = rng.normal(0.0, 0.25, size=(64, 32)).astype(np.float32)
        for ch in range(12):
            seq[:, ch] += amp * (bw + sh) * (0.5 + 0.05 * ch)
        seq[:, 12:20] += (amp * bv * 3.0)[:, None]; seq[:, 24:29] += (amp * ba * 6.0)[:, None]
        X[2 * i], y[2 * i], X[2 * i + 1], y[2 * i + 1] = seq, 1, seq[::-1].copy(), 0
    p = rng.permutation(n)
    return X[p], np.ones((n, 64), dtype=bool), y[p]


def generate_syn02_smooth_vs_dome(n: int = 2400, seed: int = 202):
    rng, t, half = np.random.default_rng(seed), np.linspace(0.0, 1.0, 63, dtype=np.float32), n // 2
    sc = (np.sin(2.0 * np.pi * np.power(t, 1.6)) * (0.4 + 0.9 * t)).astype(np.float32)
    sv, sa = np.gradient(sc).astype(np.float32), np.gradient(np.gradient(sc)).astype(np.float32)
    X, y = np.zeros((n, 64, 32), dtype=np.float32), np.zeros(n, dtype=np.int8)
    for i in range(half):
        amp = float(rng.uniform(0.7, 1.4))
        end_f = rng.normal(0.0, 0.35, size=(32,)).astype(np.float32)
        body = rng.normal(0.0, 0.30, size=(63, 32)).astype(np.float32)
        for ch in range(12):
            body[:, ch] += amp * sc * (0.6 + 0.04 * ch)
        body[:, 12:20] += (amp * sv * 3.5)[:, None]; body[:, 24:29] += (amp * sa * 6.0)[:, None]
        X[2 * i, :63], X[2 * i, 63], y[2 * i] = body, end_f, 1
        X[2 * i + 1, :63], X[2 * i + 1, 63], y[2 * i + 1] = body[::-1].copy(), end_f.copy(), 0
    p = rng.permutation(n)
    return X[p], np.ones((n, 64), dtype=bool), y[p]
