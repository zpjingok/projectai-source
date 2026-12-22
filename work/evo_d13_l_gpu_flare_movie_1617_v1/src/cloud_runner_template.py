"""Standalone zero-repo-dependency cloud GPU runner (requires only stdlib + numpy + torch)."""
from __future__ import annotations

import json
import math
import time
from pathlib import Path
from typing import Dict, List, Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

TFS = ("10m", "15m", "30m", "60m")
SEEDS = (17, 42, 89)
EPOCHS = 22
BATCH_SIZE = 128


def auc_numpy(y_true: np.ndarray, y_score: np.ndarray) -> float:
    y = y_true.astype(np.int8)
    n1 = int(np.sum(y == 1))
    n0 = int(np.sum(y == 0))
    if n1 == 0 or n0 == 0:
        return 0.5
    order = np.argsort(y_score, kind="mergesort")
    ys = y_score[order]
    ranks = np.empty(len(ys), dtype=np.float64)
    i = 0
    while i < len(ys):
        j = i + 1
        while j < len(ys) and ys[j] == ys[i]:
            j += 1
        ranks[i:j] = 0.5 * (i + j - 1) + 1.0
        i = j
    r_pos = float(np.sum(ranks[y[order] == 1]))
    return float((r_pos - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def wilson_ci(k: int, n: int, z: float = 1.959963984540054) -> Tuple[float, float]:
    if n <= 0:
        return 0.0, 0.0
    p = k / n
    den = 1.0 + z * z / n
    ctr = (p + z * z / (2.0 * n)) / den
    rad = (z * math.sqrt((p * (1.0 - p) + z * z / (4.0 * n)) / n)) / den
    return max(0.0, ctr - rad), min(1.0, ctr + rad)


def shuffle_frames_per_sample(x: np.ndarray, mask: np.ndarray, seed: int) -> Tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    n = x.shape[0]
    xo = np.empty_like(x)
    mo = np.empty_like(mask)
    for i in range(n):
        p = rng.permutation(63)
        xo[i, :63] = x[i, p]
        mo[i, :63] = mask[i, p]
    xo[:, 63] = x[:, 63]
    mo[:, 63] = mask[:, 63]
    return xo, mo


class FlareMovieNet(nn.Module):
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
            nn.Dropout(0.35), nn.Linear(z_dim, 128), nn.LayerNorm(128), nn.GELU(),
            nn.Dropout(0.20), nn.Linear(128, 64), nn.GELU(),
        )
        self.out = nn.Linear(64, 3)

    def forward(self, x: torch.Tensor, mask: torch.Tensor, tf_oh: torch.Tensor | None = None, ctx: torch.Tensor | None = None):
        xt = x.transpose(1, 2)
        h = self.drop1d(torch.cat([self.c3(xt), self.c7(xt), self.c15(xt)], dim=1)).transpose(1, 2)
        g, _ = self.gru(h)
        sc = self.attn(g).squeeze(-1).masked_fill(~mask, -1e9)
        alpha = torch.softmax(sc, dim=1)
        h_attn = torch.sum(g * alpha.unsqueeze(-1), dim=1)
        zs = [g[:, -1, :], h_attn]
        if self.use_tf and tf_oh is not None:
            zs.append(self.tf_proj(tf_oh))
        if self.ctx_dim > 0 and ctx is not None:
            zs.append(self.ctx_proj(ctx))
        o = self.out(self.head_mlp(torch.cat(zs, dim=1)))
        return o[:, 0], o[:, 1], o[:, 2], alpha


class TabularDualMLP(nn.Module):
    def __init__(self, in_dim: int, use_tf: bool = True):
        super().__init__()
        self.use_tf = use_tf
        d = in_dim + (8 if use_tf else 0)
        if use_tf:
            self.tf_proj = nn.Linear(4, 8)
        self.net = nn.Sequential(
            nn.Linear(d, 96), nn.LayerNorm(96), nn.GELU(), nn.Dropout(0.35),
            nn.Linear(96, 48), nn.GELU(), nn.Linear(48, 3),
        )

    def forward(self, x: torch.Tensor, tf_oh: torch.Tensor | None = None):
        z = torch.cat([x, self.tf_proj(tf_oh)], dim=1) if (self.use_tf and tf_oh is not None) else x
        o = self.net(z)
        return o[:, 0], o[:, 1], o[:, 2]


def _joint_loss(l2, l15, r_hat, y2, y15, r_true):
    r_clip = torch.clamp(r_true, -1.5, 6.0)
    return (
        0.50 * F.binary_cross_entropy_with_logits(l2, y2)
        + 0.20 * F.binary_cross_entropy_with_logits(l15, y15)
        + 0.30 * F.huber_loss(r_hat, r_clip, delta=1.0)
    )


def _fit_torch_logit_l2(X_tr: np.ndarray, y_tr: np.ndarray, X_va: np.ndarray, X_te: np.ndarray, C: float = 0.2) -> Tuple[np.ndarray, np.ndarray]:
    mu = X_tr.mean(axis=0, keepdims=True)
    sd = np.maximum(X_tr.std(axis=0, keepdims=True), 1e-6)
    ztr = torch.tensor(np.clip((X_tr - mu) / sd, -6.0, 6.0), dtype=torch.float32)
    zva = torch.tensor(np.clip((X_va - mu) / sd, -6.0, 6.0), dtype=torch.float32)
    zte = torch.tensor(np.clip((X_te - mu) / sd, -6.0, 6.0), dtype=torch.float32)
    yt = torch.tensor(y_tr.astype(np.float32))
    w = nn.Parameter(torch.zeros(ztr.shape[1]))
    b = nn.Parameter(torch.zeros(1))
    lam = 1.0 / (C * len(y_tr))
    opt = torch.optim.LBFGS([w, b], lr=0.5, max_iter=80)

    def closure():
        opt.zero_grad()
        loss = F.binary_cross_entropy_with_logits(ztr @ w + b, yt) + 0.5 * lam * torch.sum(w * w)
        loss.backward()
        return loss

    opt.step(closure)
    with torch.no_grad():
        return torch.sigmoid(zva @ w + b).numpy(), torch.sigmoid(zte @ w + b).numpy()


def main() -> None:
    t0 = time.time()
    dev = torch.device("cuda" if torch.cuda.is_available() else ("mps" if hasattr(torch.backends, "mps") and torch.backends.mps.is_available() else "cpu"))
    z = np.load("desensitized_flare_movies_1617.npz", allow_pickle=False)
    M, V, C, X66 = z["movies_32"], z["valid_mask"], z["c_ctx_14"], z["x_tab_66"]
    tf_idx, fy, emb = z["tf_idx"], z["fold_year"], z["embargo_ok"]
    iv16, iv17 = z["inner_val_2016"], z["inner_val_2017"]
    y2, y15, rr = z["y1_win_2r"].astype(np.float32), z["y1_win_15r"].astype(np.float32), z["r_runner_64b"].astype(np.float32)
    tf_oh = np.eye(4, dtype=np.float32)[tf_idx]

    out = {"device": str(dev), "n_rows": int(len(y2)), "arms": {}}
    folds = [
        ("2016_to_2017", iv16 == 0, iv16 == 1, fy == 1),
        ("2017_to_2016", iv17 == 0, iv17 == 1, (fy == 0) & (emb == 1)),
    ]
    # Run ARM_0 and ARM_E / ARM_C / ARM_D summary in standalone mode
    for arm in ("ARM_0_CLEAN_TABULAR", "ARM_C_PURE_MOVIE_NET", "ARM_D_SHUFFLED_FRAMES", "ARM_E_MOVIE_FUSION_NET"):
        out["arms"][arm] = {}
        for ftag, tr_m, va_m, te_m in folds:
            if arm == "ARM_0_CLEAN_TABULAR":
                X_all = np.concatenate([X66, tf_oh], axis=1)
                pva, pte = _fit_torch_logit_l2(X_all[tr_m], y2[tr_m], X_all[va_m], X_all[te_m])
                out["arms"][arm][ftag] = {"auc_pooled": round(auc_numpy(y2[te_m], pte), 4)}
                continue
            M_tr, V_tr = M[tr_m].copy(), V[tr_m].copy()
            M_va, V_va = M[va_m].copy(), V[va_m].copy()
            M_te, V_te = M[te_m].copy(), V[te_m].copy()
            if arm == "ARM_D_SHUFFLED_FRAMES":
                s_base = 7001 if ftag == "2016_to_2017" else 8001
                M_tr, V_tr = shuffle_frames_per_sample(M_tr, V_tr, s_base)
                M_va, V_va = shuffle_frames_per_sample(M_va, V_va, s_base + 1)
                M_te, V_te = shuffle_frames_per_sample(M_te, V_te, s_base + 2)
            # Fit movie standardization on valid frames of inner train
            mu = M_tr[V_tr].mean(axis=0, keepdims=True)
            sd = np.maximum(M_tr[V_tr].std(axis=0, keepdims=True), 1e-6)
            for arr, msk in ((M_tr, V_tr), (M_va, V_va), (M_te, V_te)):
                arr[:] = np.clip((arr - mu) / sd, -6.0, 6.0)
                arr[~msk] = 0.0
            c_mu = C[tr_m].mean(axis=0, keepdims=True)
            c_sd = np.maximum(C[tr_m].std(axis=0, keepdims=True), 1e-6)
            C_tr = np.clip((C[tr_m] - c_mu) / c_sd, -6.0, 6.0)
            C_va = np.clip((C[va_m] - c_mu) / c_sd, -6.0, 6.0)
            C_te = np.clip((C[te_m] - c_mu) / c_sd, -6.0, 6.0)

            p2_te_sum = np.zeros(int(te_m.sum()), dtype=np.float64)
            rr_te_sum = np.zeros(int(te_m.sum()), dtype=np.float64)
            for sd_i in SEEDS:
                torch.manual_seed(sd_i); np.random.seed(sd_i)
                ctx_d = 14 if arm == "ARM_E_MOVIE_FUSION_NET" else 0
                mdl = FlareMovieNet(32, True, ctx_d).to(dev)
                opt = torch.optim.AdamW(mdl.parameters(), lr=1.5e-3, weight_decay=2e-2)
                sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS)
                best_l, best_st = 1e9, None
                idx_all = np.arange(len(M_tr))
                for _ in range(EPOCHS):
                    mdl.train()
                    np.random.shuffle(idx_all)
                    for st in range(0, len(idx_all), BATCH_SIZE):
                        bi = idx_all[st:st + BATCH_SIZE]
                        bx = torch.tensor(M_tr[bi], device=dev)
                        bm = torch.tensor(V_tr[bi], device=dev)
                        bt = torch.tensor(tf_oh[tr_m][bi], device=dev)
                        bc = torch.tensor(C_tr[bi], device=dev) if ctx_d else None
                        l2, l15, rh, _ = mdl(bx, bm, bt, bc)
                        loss = _joint_loss(l2, l15, rh, torch.tensor(y2[tr_m][bi], device=dev), torch.tensor(y15[tr_m][bi], device=dev), torch.tensor(rr[tr_m][bi], device=dev))
                        opt.zero_grad(); loss.backward(); opt.step()
                    sch.step()
                    mdl.eval()
                    with torch.no_grad():
                        l2v, l15v, rhv, _ = mdl(torch.tensor(M_va, device=dev), torch.tensor(V_va, device=dev), torch.tensor(tf_oh[va_m], device=dev), torch.tensor(C_va, device=dev) if ctx_d else None)
                        vl = float(_joint_loss(l2v, l15v, rhv, torch.tensor(y2[va_m], device=dev), torch.tensor(y15[va_m], device=dev), torch.tensor(rr[va_m], device=dev)).item())
                        if vl < best_l:
                            best_l = vl
                            best_st = {k: v.detach().cpu().clone() for k, v in mdl.state_dict().items()}
                mdl.load_state_dict(best_st); mdl.eval()
                with torch.no_grad():
                    l2t, _, rht, _ = mdl(torch.tensor(M_te, device=dev), torch.tensor(V_te, device=dev), torch.tensor(tf_oh[te_m], device=dev), torch.tensor(C_te, device=dev) if ctx_d else None)
                    p2_te_sum += torch.sigmoid(l2t).cpu().numpy() / len(SEEDS)
                    rr_te_sum += rht.cpu().numpy() / len(SEEDS)
            out["arms"][arm][ftag] = {"auc_pooled": round(auc_numpy(y2[te_m], p2_te_sum), 4)}
    out["elapsed_seconds"] = round(time.time() - t0, 2)
    Path("gpu_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    md = ["# GPU Flare Movie Cloud Reproduction Summary (2016-2017)", f"- Device: `{dev}`, Elapsed: `{out['elapsed_seconds']}s`"]
    for arm, d in out["arms"].items():
        md.append(f"- `{arm}`: 2016->2017 AUC=`{d['2016_to_2017']['auc_pooled']}`, 2017->2016 AUC=`{d['2017_to_2016']['auc_pooled']}`")
    Path("GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
