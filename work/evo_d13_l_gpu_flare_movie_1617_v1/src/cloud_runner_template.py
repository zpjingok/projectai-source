"""Standalone zero-repo-dependency cloud GPU runner (requires only stdlib + numpy + torch)."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Tuple

import numpy as np
import torch
import torch.nn as nn
import torch.nn.functional as F

SEEDS, EPOCHS, BATCH_SIZE = (17, 42, 89), 22, 128


def auc_numpy(y_true: np.ndarray, y_score: np.ndarray) -> float:
    y = y_true.astype(np.int8)
    n1, n0 = int(np.sum(y == 1)), int(np.sum(y == 0))
    if n1 == 0 or n0 == 0:
        return 0.5
    order = np.argsort(y_score, kind="mergesort")
    ys, ranks, i = y_score[order], np.empty(len(y), dtype=np.float64), 0
    while i < len(ys):
        j = i + 1
        while j < len(ys) and ys[j] == ys[i]:
            j += 1
        ranks[i:j] = 0.5 * (i + j - 1) + 1.0
        i = j
    return float((float(np.sum(ranks[y[order] == 1])) - n1 * (n1 + 1) / 2.0) / (n1 * n0))


def shuffle_frames_per_sample(x: np.ndarray, mask: np.ndarray, seed: int) -> Tuple[np.ndarray, np.ndarray]:
    rng = np.random.default_rng(seed)
    xo, mo = np.empty_like(x), np.empty_like(mask)
    for i in range(x.shape[0]):
        p = rng.permutation(63)
        xo[i, :63], mo[i, :63] = x[i, p], mask[i, p]
    xo[:, 63], mo[:, 63] = x[:, 63], mask[:, 63]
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
        self.use_tf, self.ctx_dim, z_dim = use_tf, ctx_dim, 96
        if use_tf:
            self.tf_proj = nn.Linear(4, 8); z_dim += 8
        if ctx_dim > 0:
            self.ctx_proj = nn.Sequential(nn.Linear(ctx_dim, 16), nn.LayerNorm(16), nn.GELU()); z_dim += 16
        self.head = nn.Sequential(
            nn.Dropout(0.35), nn.Linear(z_dim, 128), nn.LayerNorm(128), nn.GELU(),
            nn.Dropout(0.20), nn.Linear(128, 64), nn.GELU(), nn.Linear(64, 3),
        )

    def forward(self, x, mask, tf_oh=None, ctx=None):
        xt = x.transpose(1, 2)
        h = self.drop1d(torch.cat([self.c3(xt), self.c7(xt), self.c15(xt)], dim=1)).transpose(1, 2)
        g, _ = self.gru(h)
        alpha = torch.softmax(self.attn(g).squeeze(-1).masked_fill(~mask, -1e9), dim=1)
        zs = [g[:, -1, :], torch.sum(g * alpha.unsqueeze(-1), dim=1)]
        if self.use_tf and tf_oh is not None:
            zs.append(self.tf_proj(tf_oh))
        if self.ctx_dim > 0 and ctx is not None:
            zs.append(self.ctx_proj(ctx))
        o = self.head(torch.cat(zs, dim=1))
        return o[:, 0], o[:, 1], o[:, 2], alpha


def _loss(l2, l15, rh, y2, y15, rr):
    return 0.5 * F.binary_cross_entropy_with_logits(l2, y2) + 0.2 * F.binary_cross_entropy_with_logits(l15, y15) + 0.3 * F.huber_loss(rh, torch.clamp(rr, -1.5, 6.0), delta=1.0)


def _fit_logit(X_tr, y_tr, X_te, C: float = 0.2):
    mu, sd = X_tr.mean(0, keepdims=True), np.maximum(X_tr.std(0, keepdims=True), 1e-6)
    ztr = torch.tensor(np.clip((X_tr - mu) / sd, -6, 6), dtype=torch.float32)
    zte = torch.tensor(np.clip((X_te - mu) / sd, -6, 6), dtype=torch.float32)
    yt = torch.tensor(y_tr.astype(np.float32))
    w, b, lam = nn.Parameter(torch.zeros(ztr.shape[1])), nn.Parameter(torch.zeros(1)), 1.0 / (C * len(y_tr))
    opt = torch.optim.LBFGS([w, b], lr=0.5, max_iter=80)
    opt.step(lambda: (opt.zero_grad(), (l := F.binary_cross_entropy_with_logits(ztr @ w + b, yt) + 0.5 * lam * (w * w).sum()).backward(), l)[2])
    with torch.no_grad():
        return torch.sigmoid(zte @ w + b).numpy()


def main() -> None:
    t0 = time.time()
    dev = torch.device("cuda" if torch.cuda.is_available() else ("mps" if hasattr(torch.backends, "mps") and torch.backends.mps.is_available() else "cpu"))
    z = np.load("desensitized_flare_movies_1617.npz", allow_pickle=False)
    M, V, C, X66, tf_oh = z["movies_32"], z["valid_mask"], z["c_ctx_14"], z["x_tab_66"], np.eye(4, dtype=np.float32)[z["tf_idx"]]
    fy, emb, iv16, iv17 = z["fold_year"], z["embargo_ok"], z["inner_val_2016"], z["inner_val_2017"]
    y2, y15, rr = z["y1_win_2r"].astype(np.float32), z["y1_win_15r"].astype(np.float32), z["r_runner_64b"].astype(np.float32)
    out = {"device": str(dev), "n_rows": int(len(y2)), "arms": {}}
    folds = [("2016_to_2017", iv16 == 0, iv16 == 1, fy == 1), ("2017_to_2016", iv17 == 0, iv17 == 1, (fy == 0) & (emb == 1))]
    for arm in ("ARM_0_CLEAN_TABULAR", "ARM_C_PURE_MOVIE_NET", "ARM_D_SHUFFLED_FRAMES", "ARM_E_MOVIE_FUSION_NET"):
        out["arms"][arm] = {}
        for ftag, tr, va, te in folds:
            if arm == "ARM_0_CLEAN_TABULAR":
                X = np.concatenate([X66, tf_oh], axis=1)
                out["arms"][arm][ftag] = {"auc_pooled": round(auc_numpy(y2[te], _fit_logit(X[tr], y2[tr], X[te])), 4)}
                continue
            M_tr, V_tr, M_va, V_va, M_te, V_te = M[tr].copy(), V[tr].copy(), M[va].copy(), V[va].copy(), M[te].copy(), V[te].copy()
            if arm == "ARM_D_SHUFFLED_FRAMES":
                sb = 7001 if ftag == "2016_to_2017" else 8001
                M_tr, V_tr = shuffle_frames_per_sample(M_tr, V_tr, sb)
                M_va, V_va = shuffle_frames_per_sample(M_va, V_va, sb + 1)
                M_te, V_te = shuffle_frames_per_sample(M_te, V_te, sb + 2)
            mu, sd = M_tr[V_tr].mean(0, keepdims=True), np.maximum(M_tr[V_tr].std(0, keepdims=True), 1e-6)
            for a, m in ((M_tr, V_tr), (M_va, V_va), (M_te, V_te)):
                a[:] = np.clip((a - mu) / sd, -6, 6); a[~m] = 0.0
            cmu, csd = C[tr].mean(0, keepdims=True), np.maximum(C[tr].std(0, keepdims=True), 1e-6)
            C_tr, C_va, C_te = [np.clip((C[m] - cmu) / csd, -6, 6) for m in (tr, va, te)]
            p2s = np.zeros(int(te.sum()), dtype=np.float64)
            ctx_d = 14 if arm == "ARM_E_MOVIE_FUSION_NET" else 0
            for sdi in SEEDS:
                torch.manual_seed(sdi); np.random.seed(sdi)
                mdl = FlareMovieNet(32, True, ctx_d).to(dev)
                opt = torch.optim.AdamW(mdl.parameters(), lr=1.5e-3, weight_decay=2e-2)
                sch = torch.optim.lr_scheduler.CosineAnnealingLR(opt, T_max=EPOCHS)
                tx, tv, tt = torch.from_numpy(M_tr).to(dev), torch.from_numpy(V_tr).to(dev), torch.from_numpy(tf_oh[tr]).to(dev)
                tc = torch.from_numpy(C_tr).to(dev) if ctx_d else None
                ty2, ty15, trr = torch.from_numpy(y2[tr]).to(dev), torch.from_numpy(y15[tr]).to(dev), torch.from_numpy(rr[tr]).to(dev)
                vx, vv, vt = torch.from_numpy(M_va).to(dev), torch.from_numpy(V_va).to(dev), torch.from_numpy(tf_oh[va]).to(dev)
                vc = torch.from_numpy(C_va).to(dev) if ctx_d else None
                vy2, vy15, vrr = torch.from_numpy(y2[va]).to(dev), torch.from_numpy(y15[va]).to(dev), torch.from_numpy(rr[va]).to(dev)
                best_l, best_st = 1e9, None
                for _ in range(EPOCHS):
                    mdl.train(); perm = torch.randperm(len(M_tr), device=dev)
                    for st in range(0, len(M_tr), BATCH_SIZE):
                        bi = perm[st:st + BATCH_SIZE]
                        l2, l15, rh, _ = mdl(tx[bi], tv[bi], tt[bi], tc[bi] if tc is not None else None)
                        loss = _loss(l2, l15, rh, ty2[bi], ty15[bi], trr[bi])
                        opt.zero_grad(set_to_none=True); loss.backward(); opt.step()
                    sch.step(); mdl.eval()
                    with torch.no_grad():
                        vl = float(_loss(*mdl(vx, vv, vt, vc)[:3], vy2, vy15, vrr).item())
                        if vl < best_l:
                            best_l, best_st = vl, {k: v.detach().cpu().clone() for k, v in mdl.state_dict().items()}
                mdl.load_state_dict(best_st); mdl.eval()
                with torch.no_grad():
                    l2t = mdl(torch.from_numpy(M_te).to(dev), torch.from_numpy(V_te).to(dev), torch.from_numpy(tf_oh[te]).to(dev), torch.from_numpy(C_te).to(dev) if ctx_d else None)[0]
                    p2s += torch.sigmoid(l2t).cpu().numpy() / len(SEEDS)
            out["arms"][arm][ftag] = {"auc_pooled": round(auc_numpy(y2[te], p2s), 4)}
    out["elapsed_seconds"] = round(time.time() - t0, 2)
    Path("gpu_results.json").write_text(json.dumps(out, indent=2), encoding="utf-8")
    md = ["# GPU Flare Movie Cloud Reproduction (2016-2017)", f"- Device: `{dev}`, Measured Elapsed: `{out['elapsed_seconds']}s`"]
    md += [f"- `{a}`: 2016->2017 AUC=`{d['2016_to_2017']['auc_pooled']}`, 2017->2016 AUC=`{d['2017_to_2016']['auc_pooled']}`" for a, d in out["arms"].items()]
    Path("GPU_FLARE_MOVIE_TRUTH_TABLE_2016_2017.md").write_text("\n".join(md) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
