"""Shared classroom kit for run 20 (students induce entry / exit scores from ZPJ's samples).

Read-only helpers. Every student imports this file; nobody edits it.
Phase 1 rule: there is NO forward-return helper here on purpose. A score at bar t may use bars <= t only.

    import sys; from pathlib import Path
    KIT = Path(__file__).resolve().parents[2]          # .../2026-11-04_20_学生归纳入场离场_claude
    sys.path.insert(0, str(KIT)); import kit

    d = kit.load("tianqin:KQ.i@SHFE.rb", "15m")      # numpy arrays, see load()
    for sm in kit.entry_samples(): ...               # ZPJ's drawn entry bars
    for sm in kit.exit_samples(): ...                # ZPJ's drawn exit bars / exit windows
"""
from __future__ import annotations

import bisect
import json
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))
sys.dont_write_bytecode = True
import data_adapter  # noqa: E402

HERE = Path(__file__).resolve().parent
SAMPLES = PROJECT_ROOT / "strategy-research-v2"
MA_PERIODS = (3, 5, 10, 20, 35, 50, 60, 120, 168)
TF_GROUP = {"1m": "1m-3m", "3m": "1m-3m", "5m": "5m-15m", "10m": "5m-15m", "15m": "5m-15m",
            "30m": "30m-240m", "60m": "30m-240m", "120m": "30m-240m", "240m": "30m-240m"}
GROUPS = ["1m-3m", "5m-15m", "30m-240m", "1d+"]
INTRADAY = ["1m", "3m", "5m", "10m", "15m", "30m", "60m", "120m", "240m"]


def tf_group(tf: str) -> str:
    return TF_GROUP.get(tf, "1d+")


# ---------------------------------------------------------------- bars
@lru_cache(maxsize=64)
def load(contract_id: str, tf: str) -> dict:
    """One dataset as numpy arrays. Keys:
    T (epoch s), O H L C, ma[p] for p in MA_PERIODS (SMA, reset at gaps, NaN before warm-up),
    atr (ATR14, simple mean of TR, NaN first 14), u (= max(ATR14, 0.5*ATR100), the project's unit), n."""
    symbol = contract_id.split(":", 1)[1]
    bars = data_adapter.bars(PROJECT_ROOT, symbol, tf, contract_id=contract_id, copy_result=False)["bars"]
    O = np.array([b["open"] for b in bars], float)
    H = np.array([b["high"] for b in bars], float)
    L = np.array([b["low"] for b in bars], float)
    C = np.array([b["close"] for b in bars], float)
    T = np.array([b["time"] for b in bars], np.int64)
    ma = {p: np.array([np.nan if b.get(f"ma{p}") is None else b[f"ma{p}"] for b in bars], float) for p in MA_PERIODS}
    n = len(C)
    prevC = np.r_[np.nan, C[:-1]]
    tr = np.fmax(H - L, np.fmax(np.abs(H - prevC), np.abs(L - prevC)))
    tr[0] = H[0] - L[0]

    def sma(x, w):
        c = np.cumsum(np.r_[0.0, x])
        out = np.full(n, np.nan)
        if n >= w:
            out[w - 1:] = (c[w:] - c[:-w]) / w
        return out

    atr = sma(tr, 14)
    u = np.fmax(atr, 0.5 * sma(tr, 100))
    u[np.isnan(u)] = atr[np.isnan(u)]
    for x in (atr, u):
        x[x <= 0] = np.nan
    return {"contract_id": contract_id, "tf": tf, "T": T, "O": O, "H": H, "L": L, "C": C, "ma": ma,
            "atr": atr, "u": u, "n": n}


def bar_index(d: dict, t: int) -> int:
    """Index of the bar at or just left of time t (-1 if before the first bar)."""
    return bisect.bisect_right(d["T"].tolist(), int(t)) - 1


def datasets(kinds=("weighted_index", "market_index", "futures_contract"), tfs=None) -> list[tuple[str, str]]:
    """(contract_id, tf) pairs available on disk."""
    out = []
    for c in data_adapter.contracts(PROJECT_ROOT):
        if c.get("series_kind") not in kinds:
            continue
        for tf, st in (c.get("period_status") or {}).items():
            if st == "available" and (tfs is None or tf in tfs):
                out.append((c["id"], tf))
    return sorted(out)


def in_trend(d: dict, s: int) -> np.ndarray:
    """Project's plain trend context for direction s (+1 long / -1 short):
    MA20 on the trend side of MA60, and MA60 sloping that way over 3 bars. Bars <= t only."""
    m20, m60 = d["ma"][20], d["ma"][60]
    lag60 = np.r_[np.full(3, np.nan), m60[:-3]]
    with np.errstate(invalid="ignore"):
        return (s * (m20 - m60) > 0) & (s * (m60 - lag60) > 0)


# ---------------------------------------------------------------- samples
def _load_dir(name: str) -> list[dict]:
    out = []
    for f in sorted((SAMPLES / name / "系统记录" / "samples").glob("S-*.json")):
        x = json.loads(f.read_text(encoding="utf-8"))
        if not x.get("deleted"):
            out.append(x)
    return out


def _row(study, x, t, **extra):
    return dict({"study": study, "id": x["id"], "contract_id": x["contract_id"], "tf": x["timeframe"],
                 "group": tf_group(x["timeframe"]), "s": 1 if x["direction"] == "long" else -1,
                 "t": int(t) if t else None, "raw": x}, **extra)


def entry_samples() -> list[dict]:
    """ZPJ's drawn entry bars.
    0012 (S-Trend-Pullback-Resume, ~261): t = main_judgment_time (drawn by eye, treat as a +-3 bar window);
         raw['ma_segments'] = the MAs ZPJ highlighted (role ma_attention).
    0010 (K-好K, ~101): t = entry_time (= decision bar); raw['entry_candles'] = highlighted K range.
    258/261 of 0012 are labelled success: they were picked after seeing the outcome."""
    out = [_row("0012", x, x.get("main_judgment_time")) for x in _load_dir("STR-V2-0012_入场研究_S-Trend-Pullback-Resume")]
    out += [_row("0010", x, x.get("entry_time") or x.get("decision_time"),
                 candles=x.get("entry_candles")) for x in _load_dir("STR-V2-0010_入场研究_K-好K")]
    return [r for r in out if r["t"]]


def exit_samples() -> list[dict]:
    """ZPJ's drawn exits (few, mostly 30m and up).
    0013 (危险K, 33): t = exit_time (= last bar of raw['exit_candles'] highlighted range).
    0014 (均线离场, 12): no exit_time. raw['post_entry_evolution'] has 'state' (adverse / healthy) and
         'overall_range' {start_time, end_time}; raw['ma_segments'] = highlighted MAs. t = end of overall_range."""
    out = [_row("0013", x, x.get("exit_time"), candles=x.get("exit_candles"))
           for x in _load_dir("STR-V2-0013_离场研究_危险K")]
    for x in _load_dir("STR-V2-0014_离场研究_均线离场"):
        pe = x.get("post_entry_evolution") or {}
        rng = pe.get("overall_range") or {}
        out.append(_row("0014", x, rng.get("end_time"), state=pe.get("state"), range=rng))
    return [r for r in out if r["t"]]


# ---------------------------------------------------------------- checks
def check_no_lookahead(score_fn, d: dict, s: int, n_checks: int = 20, seed: int = 0) -> bool:
    """score_fn(d, s) -> {name: array}. Recomputes on data truncated at random t; values at t must match."""
    full = score_fn(d, s)
    rng = np.random.default_rng(seed)
    for t in rng.integers(300, d["n"] - 1, n_checks):
        cut = {k: (v[:t + 1] if isinstance(v, np.ndarray) else v) for k, v in d.items() if k != "ma"}
        cut["ma"] = {p: v[:t + 1] for p, v in d["ma"].items()}
        cut["n"] = t + 1
        part = score_fn(cut, s)
        for k, v in full.items():
            a, b = v[t], part[k][t]
            if not ((np.isnan(a) and np.isnan(b)) or abs(a - b) <= 1e-9 * max(1.0, abs(a))):
                print(f"LOOKAHEAD in {k} at t={t}: full={a} truncated={b}")
                return False
    return True


def auc(pos, neg) -> float:
    """P(pos > neg) + 0.5 P(tie). NaNs dropped."""
    pos = np.asarray(pos, float); neg = np.asarray(neg, float)
    pos = pos[~np.isnan(pos)]; neg = neg[~np.isnan(neg)]
    if len(pos) == 0 or len(neg) == 0:
        return float("nan")
    allv = np.r_[pos, neg]
    order = allv.argsort(kind="mergesort")
    ranks = np.empty(len(allv)); ranks[order] = np.arange(1, len(allv) + 1)
    _, inv, cnt = np.unique(allv, return_inverse=True, return_counts=True)
    sums = np.bincount(inv, ranks); ranks = (sums / cnt)[inv]
    return float((ranks[:len(pos)].sum() - len(pos) * (len(pos) + 1) / 2) / (len(pos) * len(neg)))
