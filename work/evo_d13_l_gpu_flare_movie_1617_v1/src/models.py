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
MAX_EPOCHS = 22
BATCH_SIZE = 128
LR = 1.5e-3
WEIGHT_DECAY = 2e-2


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
    if len(y) == 0 or len(np.unique(y)) < 2:
        return 0.5
    return float(roc_auc_score(y, y_score))


def count_parameters(model: nn.Module) -> int:
    return int(sum(p.numel() for p in model.parameters() if p.requires_grad))


def shuffle_frames_per_sample(
    x: np.ndarray, mask: np.ndarray, seed: int
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Independently permute frames 0..62 per sample; preserve frame 63 and channel multisets."""
    rng = np.random.default_rng(seed)
    n = x.shape[0]
    xo = np.empty_like(x)
    mo = np.empty_like(mask)
    perms = np.empty((n, 63), dtype=np.int16)
    for i in range(n):
        p = rng.permutation(63)
        perms[i] = p
        xo[i, :63] = x[i, p]
        mo[i, :63] = mask[i, p]
    xo[:, 63] = x[:, 63]
    mo[:, 63] = mask[:, 63]
    return xo, mo, perms


def extract_unordered_bag_128(movies: np.ndarray, valid_mask: np.ndarray) -> np.ndarray:
    """Compute per-channel {mean, std, min, max} over valid_mask == True frames -> (N, 128)."""
    n, _, c = movies.shape
    out = np.zeros((n, c * 4), dtype=np.float32)
    for i in range(n):
        vm = valid_mask[i]
        arr = movies[i, vm, :]  # (L, 32)
        out[i, 0:c] = arr.mean(axis=0)
        out[i, c:2 * c] = arr.std(axis=0)
        out[i, 2 * c:3 * c] = arr.min(axis=0)
        out[i, 3 * c:4 * c] = arr.max(axis=0)
    return out


class FlareMovieNet(nn.Module):
    """Lightweight multi-scale 1D-CNN + unidirectional GRU + masked causal attention (~49K-53K params)."""

    def __init__(self, c_in: int = 32, use_tf: bool = True, ctx_dim: int = 0):
        super().__init__()
        self.c3 = nn.Sequential(nn.Conv1d(c_in, 16, 3, padding=1), nn.GroupNorm(4, 16), nn.GELU())
        self.c7 = nn.Sequential(nn.Conv1d(c_in, 16, 7, padding=3), nn.GroupNorm(4, 16), nn.GELU())
        self.c15 = nn.Sequential(nn.Conv1d(c_in, 16, 15, padding=7), nn.GroupNorm(4, 16), nn.GELU())
        self.drop1d = nn.Dropout1d(0.25)
        self.gru = nn.GRU(48, 48, batch_first=True)
        self.attn = nn.Sequential(nn.Linear(48, 24), nn.Tanh(), nn.Linear(24, 1))
        self.use_tf = use_tf
        self.ctx_dim = ctx_dim
        z_dim = 96
        if use_tf:
            self.tf_proj = nn.Linear(4, 8)
            z_dim += 8
        if ctx_dim > 0:
            self.ctx_proj = nn.Sequential(nn.Linear(ctx_dim, 16), nn.LayerNorm(16), nn.GELU())
            z_dim += 16
        self.head_mlp = nn.Sequential(
            nn.Dropout(0.35),
            nn.Linear(z_dim, 128),
            nn.LayerNorm(128),
            nn.GELU(),
            nn.Dropout(0.20),
            nn.Linear(128, 64),
            nn.GELU(),
        )
        self.head_out = nn.Linear(64, 3)

    def forward(
        self,
        x: torch.Tensor,
        mask: torch.Tensor,
        tf_oh: torch.Tensor | None = None,
        ctx: torch.Tensor | None = None,
    ) -> Tuple[torch.Tensor, torch.Tensor, torch.Tensor, torch.Tensor]:
        xt = x.transpose(1, 2)  # [B, C, 64]
        h = torch.cat([self.c3(xt), self.c7(xt), self.c15(xt)], dim=1)
        h = self.drop1d(h).transpose(1, 2)  # [B, 64, 48]
        g, _ = self.gru(h)
        sc = self.attn(g).squeeze(-1).masked_fill(~mask, -1e9)
        alpha = torch.softmax(sc, dim=1)
        h_attn = torch.sum(g * alpha.unsqueeze(-1), dim=1)
        zs = [g[:, -1, :], h_attn]
        if self.use_tf and tf_oh is not None:
            zs.append(self.tf_proj(tf_oh))
        if self.ctx_dim > 0 and ctx is not None:
            zs.append(self.ctx_proj(ctx))
        o = self.head_out(self.head_mlp(torch.cat(zs, dim=1)))
        return o[:, 0], o[:, 1], o[:, 2], alpha


class DualHeadTabularMLP(nn.Module):
    """Regularized dual-head MLP for ARM_A (last frame 32d) and ARM_B (unordered bag 128d)."""

    def __init__(self, in_dim: int, use_tf: bool = True):
        super().__init__()
        self.use_tf = use_tf
        d = in_dim + (8 if use_tf else 0)
        if use_tf:
            self.tf_proj = nn.Linear(4, 8)
        self.net = nn.Sequential(
            nn.Linear(d, 96), nn.LayerNorm(96), nn.GELU(), nn.Dropout(0.35),
            nn.Linear(96, 48), nn.LayerNorm(48), nn.GELU(), nn.Dropout(0.20),
            nn.Linear(48, 3),
        )

    def forward(self, x: torch.Tensor, tf_oh: torch.Tensor | None = None):
        z = torch.cat([x, self.tf_proj(tf_oh)], dim=1) if (self.use_tf and tf_oh is not None) else x
        o = self.net(z)
        return o[:, 0], o[:, 1], o[:, 2]


def joint_loss(
    l2: torch.Tensor, l15: torch.Tensor, r_hat: torch.Tensor,
    y2: torch.Tensor, y15: torch.Tensor, r_true: torch.Tensor,
) -> torch.Tensor:
    r_clip = torch.clamp(r_true, -1.5, 6.0)
    return (
        0.50 * F.binary_cross_entropy_with_logits(l2, y2)
        + 0.20 * F.binary_cross_entropy_with_logits(l15, y15)
        + 0.30 * F.huber_loss(r_hat, r_clip, delta=1.0)
    )


def standardize_movies_train_only(
    m_tr: np.ndarray, v_tr: np.ndarray, arrays_and_masks: List[Tuple[np.ndarray, np.ndarray]]
) -> Tuple[List[np.ndarray], np.ndarray, np.ndarray]:
    """Fit channel mean/std strictly on valid frames of m_tr; clip [-6, 6] and zero invalid frames."""
    vals = m_tr[v_tr]
    mu = vals.mean(axis=0, dtype=np.float64).astype(np.float32)
    sd = np.maximum(vals.std(axis=0, dtype=np.float64), 1e-6).astype(np.float32)
    outs = []
    for arr, msk in arrays_and_masks:
        z = np.clip((arr - mu[None, None, :]) / sd[None, None, :], -6.0, 6.0).astype(np.float32)
        z[~msk] = 0.0
        outs.append(z)
    return outs, mu, sd


def standardize_2d_train_only(
    x_tr: np.ndarray, arrays: List[np.ndarray]
) -> Tuple[List[np.ndarray], np.ndarray, np.ndarray]:
    mu = x_tr.mean(axis=0, dtype=np.float64).astype(np.float32)
    sd = np.maximum(x_tr.std(axis=0, dtype=np.float64), 1e-6).astype(np.float32)
    outs = [np.clip((a - mu[None, :]) / sd[None, :], -6.0, 6.0).astype(np.float32) for a in arrays]
    return outs, mu, sd


def _set_seed(seed: int) -> None:
    np.random.seed(seed)
    torch.manual_seed(seed)


def _eval_movie_batched(
    model: FlareMovieNet, x: np.ndarray, mask: np.ndarray,
    tf_oh: np.ndarray | None, ctx: np.ndarray | None,
    device: torch.device, batch_size: int = 512,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    model.eval()
    n = len(x)
    p2, p15, rh = np.empty(n, dtype=np.float32), np.empty(n, dtype=np.float32), np.empty(n, dtype=np.float32)
    al = np.empty((n, 64), dtype=np.float32)
    with torch.no_grad():
        for st in range(0, n, batch_size):
            ed = min(n, st + batch_size)
            bx = torch.from_numpy(x[st:ed]).to(device)
            bm = torch.from_numpy(mask[st:ed]).to(device)
            bt = torch.from_numpy(tf_oh[st:ed]).to(device) if tf_oh is not None else None
            bc = torch.from_numpy(ctx[st:ed]).to(device) if ctx is not None else None
            l2, l15, r, a = model(bx, bm, bt, bc)
            p2[st:ed] = torch.sigmoid(l2).cpu().numpy()
            p15[st:ed] = torch.sigmoid(l15).cpu().numpy()
            rh[st:ed] = r.cpu().numpy()
            al[st:ed] = a.cpu().numpy()
    return p2, p15, rh, al


def _train_one_movie_seed_core(
    m_tr: np.ndarray, v_tr: np.ndarray, tf_tr: np.ndarray | None, c_tr: np.ndarray | None,
    y2_tr: np.ndarray, y15_tr: np.ndarray, rr_tr: np.ndarray,
    m_va: np.ndarray, v_va: np.ndarray, tf_va: np.ndarray | None, c_va: np.ndarray | None,
    y2_va: np.ndarray, y15_va: np.ndarray, rr_va: np.ndarray,
    use_tf: bool, ctx_dim: int, seed: int, device: torch.device,
    epochs: int = MAX_EPOCHS, early_stop: bool = True,
) -> Tuple[FlareMovieNet, Dict]:
    _set_seed(seed)
    model = FlareMovieNet(c_in=m_tr.shape[2], use_tf=use_tf, ctx_dim=ctx_dim).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

    # Pre-stage tensors on device for high MPS throughput
    tx_tr = torch.from_numpy(m_tr).to(device)
    tv_tr = torch.from_numpy(v_tr).to(device)
    tt_tr = torch.from_numpy(tf_tr).to(device) if (use_tf and tf_tr is not None) else None
    tc_tr = torch.from_numpy(c_tr).to(device) if (ctx_dim > 0 and c_tr is not None) else None
    ty2_tr = torch.from_numpy(y2_tr.astype(np.float32)).to(device)
    ty15_tr = torch.from_numpy(y15_tr.astype(np.float32)).to(device)
    trr_tr = torch.from_numpy(rr_tr.astype(np.float32)).to(device)

    tx_va = torch.from_numpy(m_va).to(device)
    tv_va = torch.from_numpy(v_va).to(device)
    tt_va = torch.from_numpy(tf_va).to(device) if (use_tf and tf_va is not None) else None
    tc_va = torch.from_numpy(c_va).to(device) if (ctx_dim > 0 and c_va is not None) else None
    ty2_va = torch.from_numpy(y2_va.astype(np.float32)).to(device)
    ty15_va = torch.from_numpy(y15_va.astype(np.float32)).to(device)
    trr_va = torch.from_numpy(rr_va.astype(np.float32)).to(device)

    n_tr = len(m_tr)
    best_loss = float("inf")
    best_epoch = 0
    best_state = None
    t0 = time.perf_counter()

    for ep in range(1, epochs + 1):
        model.train()
        perm = torch.randperm(n_tr, device=device)
        for st in range(0, n_tr, BATCH_SIZE):
            bi = perm[st:st + BATCH_SIZE]
            l2, l15, rh, _ = model(
                tx_tr[bi], tv_tr[bi],
                tt_tr[bi] if tt_tr is not None else None,
                tc_tr[bi] if tc_tr is not None else None,
            )
            loss = joint_loss(l2, l15, rh, ty2_tr[bi], ty15_tr[bi], trr_tr[bi])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
        sched.step()

        model.eval()
        with torch.no_grad():
            l2v, l15v, rhv, _ = model(tx_va, tv_va, tt_va, tc_va)
            vloss = float(joint_loss(l2v, l15v, rhv, ty2_va, ty15_va, trr_va).item())
        if (not early_stop) or (vloss < best_loss):
            best_loss = vloss
            best_epoch = ep
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}

    if device.type == "mps":
        torch.mps.synchronize()
    elif device.type == "cuda":
        torch.cuda.synchronize()
    elapsed = time.perf_counter() - t0
    if best_state is not None:
        model.load_state_dict(best_state)
    return model, {
        "best_epoch": int(best_epoch),
        "best_val_loss": round(best_loss, 5),
        "elapsed_s": round(elapsed, 3),
        "n_params": count_parameters(model),
        "device_used": str(device),
    }


def train_one_movie_seed(
    *args, device: torch.device, fallback_log: Path | None = None, **kwargs
) -> Tuple[FlareMovieNet, Dict, torch.device]:
    """Train on device with safe automatic MPS->CPU fallback logging per V1.1 §1."""
    try:
        mdl, info = _train_one_movie_seed_core(*args, device=device, **kwargs)
        return mdl, info, device
    except RuntimeError:
        if device.type != "mps":
            raise
        if fallback_log is not None:
            fallback_log.write_text(traceback.format_exc(), encoding="utf-8")
        cpu_dev = torch.device("cpu")
        mdl, info = _train_one_movie_seed_core(*args, device=cpu_dev, **kwargs)
        info["mps_fallback_to_cpu"] = True
        return mdl, info, cpu_dev


def train_one_tabular_mlp_seed(
    x_tr: np.ndarray, tf_tr: np.ndarray | None,
    y2_tr: np.ndarray, y15_tr: np.ndarray, rr_tr: np.ndarray,
    x_va: np.ndarray, tf_va: np.ndarray | None,
    y2_va: np.ndarray, y15_va: np.ndarray, rr_va: np.ndarray,
    use_tf: bool, seed: int, device: torch.device, epochs: int = MAX_EPOCHS,
) -> Tuple[DualHeadTabularMLP, Dict]:
    _set_seed(seed)
    model = DualHeadTabularMLP(in_dim=x_tr.shape[1], use_tf=use_tf).to(device)
    opt = torch.optim.AdamW(model.parameters(), lr=LR, weight_decay=WEIGHT_DECAY)
    sched = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=epochs)

    tx_tr = torch.from_numpy(x_tr).to(device)
    tt_tr = torch.from_numpy(tf_tr).to(device) if (use_tf and tf_tr is not None) else None
    ty2_tr = torch.from_numpy(y2_tr.astype(np.float32)).to(device)
    ty15_tr = torch.from_numpy(y15_tr.astype(np.float32)).to(device)
    trr_tr = torch.from_numpy(rr_tr.astype(np.float32)).to(device)

    tx_va = torch.from_numpy(x_va).to(device)
    tt_va = torch.from_numpy(tf_va).to(device) if (use_tf and tf_va is not None) else None
    ty2_va = torch.from_numpy(y2_va.astype(np.float32)).to(device)
    ty15_va = torch.from_numpy(y15_va.astype(np.float32)).to(device)
    trr_va = torch.from_numpy(rr_va.astype(np.float32)).to(device)

    n_tr = len(x_tr)
    best_loss, best_ep, best_state = float("inf"), 0, None
    for ep in range(1, epochs + 1):
        model.train()
        perm = torch.randperm(n_tr, device=device)
        for st in range(0, n_tr, BATCH_SIZE):
            bi = perm[st:st + BATCH_SIZE]
            l2, l15, rh = model(tx_tr[bi], tt_tr[bi] if tt_tr is not None else None)
            loss = joint_loss(l2, l15, rh, ty2_tr[bi], ty15_tr[bi], trr_tr[bi])
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step()
        sched.step()
        model.eval()
        with torch.no_grad():
            l2v, l15v, rhv = model(tx_va, tt_va)
            vloss = float(joint_loss(l2v, l15v, rhv, ty2_va, ty15_va, trr_va).item())
        if vloss < best_loss:
            best_loss, best_ep = vloss, ep
            best_state = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    if best_state is not None:
        model.load_state_dict(best_state)
    return model, {"best_epoch": int(best_ep), "best_val_loss": round(best_loss, 5), "n_params": count_parameters(model)}


def eval_tabular_mlp(model: DualHeadTabularMLP, x: np.ndarray, tf_oh: np.ndarray | None, device: torch.device):
    model.eval()
    with torch.no_grad():
        bx = torch.from_numpy(x).to(device)
        bt = torch.from_numpy(tf_oh).to(device) if tf_oh is not None else None
        l2, l15, rh = model(bx, bt)
        return torch.sigmoid(l2).cpu().numpy(), torch.sigmoid(l15).cpu().numpy(), rh.cpu().numpy()


def generate_syn01_arrow_of_time(n: int = 2400, seed: int = 101) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """SYN-01: Forward slow pullback + late smooth turn vs exact time-reversed negative (ARM_B AUC~0.50)."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, 1.0, 64, dtype=np.float32)
    half = n // 2
    # Asymmetric skewed wave that starts & ends near 0: gentle dip in first 70%, smooth surge in last 30%
    base_wave = (-0.8 * np.sin(np.pi * np.power(t, 1.8)) + 0.55 * np.exp(-((t - 0.88) / 0.10) ** 2)).astype(np.float32)
    base_vel = np.gradient(base_wave).astype(np.float32)
    base_acc = np.gradient(base_vel).astype(np.float32)

    X = np.zeros((n, 64, 32), dtype=np.float32)
    y = np.zeros(n, dtype=np.int8)
    for i in range(half):
        amp = float(rng.uniform(0.6, 1.5))
        shift = float(rng.uniform(-0.2, 0.2))
        noise = rng.normal(0.0, 0.25, size=(64, 32)).astype(np.float32)
        seq = noise.copy()
        for ch in range(12):
            seq[:, ch] += amp * (base_wave + shift) * (0.5 + 0.05 * ch)
        for ch in range(12, 20):
            seq[:, ch] += amp * base_vel * 3.0
        for ch in range(24, 29):
            seq[:, ch] += amp * base_acc * 6.0
        X[2 * i] = seq
        y[2 * i] = 1
        X[2 * i + 1] = seq[::-1].copy()  # Exact time reversal -> identical unordered bag stats
        y[2 * i + 1] = 0
    perm = rng.permutation(n)
    mask = np.ones((n, 64), dtype=bool)
    return X[perm], mask, y[perm]


def generate_syn02_smooth_vs_dome(n: int = 2400, seed: int = 202) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """SYN-02: Same frame[63] & unordered bag distribution; differs strictly in causal temporal order."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0.0, 1.0, 63, dtype=np.float32)
    half = n // 2
    # Silky late-turn S vs exact interior time-reversal (early push -> domed fade), identical frame 63
    s_curve = (np.sin(2.0 * np.pi * np.power(t, 1.6)) * (0.4 + 0.9 * t)).astype(np.float32)
    s_vel = np.gradient(s_curve).astype(np.float32)
    s_acc = np.gradient(s_vel).astype(np.float32)

    X = np.zeros((n, 64, 32), dtype=np.float32)
    y = np.zeros(n, dtype=np.int8)
    for i in range(half):
        amp = float(rng.uniform(0.7, 1.4))
        end_frame = rng.normal(0.0, 0.35, size=(32,)).astype(np.float32)
        body = rng.normal(0.0, 0.30, size=(63, 32)).astype(np.float32)
        for ch in range(12):
            body[:, ch] += amp * s_curve * (0.6 + 0.04 * ch)
        for ch in range(12, 20):
            body[:, ch] += amp * s_vel * 3.5
        for ch in range(24, 29):
            body[:, ch] += amp * s_acc * 6.0
        X[2 * i, :63] = body
        X[2 * i, 63] = end_frame
        y[2 * i] = 1
        # Exact reversal on frames 0..62 + identical frame 63 -> ARM_A and ARM_B both have AUC ~0.50
        X[2 * i + 1, :63] = body[::-1].copy()
        X[2 * i + 1, 63] = end_frame.copy()
        y[2 * i + 1] = 0
    perm = rng.permutation(n)
    mask = np.ones((n, 64), dtype=bool)
    return X[perm], mask, y[perm]
