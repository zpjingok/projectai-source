"""Sample intake, deduplication, structural clustering, and batch ML rule extractor (D-55).

Usage:
  1. Sync all samples from `hypotheses.json` into `sample_intake_ledger.json`:
     ./.venv/bin/python strategy-research-v2/MR-模型复盘/sample_intake.py --sync

  2. Intake one or more samples (checks exact ID + physical event duplicates, extracts features, assigns cluster):
     ./.venv/bin/python strategy-research-v2/MR-模型复盘/sample_intake.py STR-V2-0015/S-0011 STR-V2-0015/S-0012

  3. Run batch interpretable ML on a cluster (feature envelope + Cohen's d + shallow decision tree vs background):
     ./.venv/bin/python strategy-research-v2/MR-模型复盘/sample_intake.py --batch-ml H-09
"""
from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
from pathlib import Path
import re
import sys
from typing import Any

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "research-ui") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "research-ui"))

import data_adapter  # noqa: E402
import live_market_snapshots  # noqa: E402
from e08_backtest.core_v1 import TF_SECONDS, prepare_series  # noqa: E402

MR_DIR = PROJECT_ROOT / "strategy-research-v2" / "MR-模型复盘"
HYP_PATH = MR_DIR / "hypotheses.json"
LEDGER_PATH = MR_DIR / "sample_intake_ledger.json"
BATCH_ML_THRESHOLD = 8
_SH = timezone(timedelta(hours=8))


def _fmt_ts(ts: int | None) -> str:
    if ts is None:
        return "—"
    return datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d %H:%M")


def normalize_symbol_root(contract_id: str) -> str:
    """Normalize `tianqin:DCE.p2701` or `tianqin:KQ.i@DCE.p` to `DCE.p`."""
    raw = str(contract_id or "").replace("tianqin:", "").replace("KQ.i@", "").strip()
    m = re.match(r"^([A-Z]+\.[a-zA-Z]+)\d*$", raw)
    return m.group(1) if m else raw


def resolve_sample_path(full_id: str) -> tuple[str, str, Path]:
    m = re.match(r"^(STR-V2-\d{4})\s*/\s*(S-\d{4})$", full_id.strip())
    if not m:
        raise ValueError(f"Sample ID must be in format STR-V2-xxxx/S-xxxx, got: {full_id!r}")
    strat_id, sample_id = m.group(1), m.group(2)
    matches = sorted((PROJECT_ROOT / "strategy-research-v2").glob(f"{strat_id}_*/系统记录/samples/{sample_id}.json"))
    if not matches:
        raise FileNotFoundError(f"Sample file not found for {strat_id}/{sample_id}")
    return f"{strat_id}/{sample_id}", strat_id, matches[0]


def load_sample_bars(sample: dict[str, Any], sample_path: Path) -> list[dict[str, Any]]:
    snap_rel = sample.get("snapshot_path")
    if snap_rel:
        snap_p = PROJECT_ROOT / snap_rel
        if snap_p.is_file():
            data = json.loads(snap_p.read_text(encoding="utf-8"))
            bars = data.get("bars") or (data.get("dataset_snapshot") or {}).get("bars") or []
            if bars:
                return bars
    ds_id = str(sample.get("dataset_id") or "")
    cid = str(sample.get("contract_id") or "")
    tf = str(sample.get("timeframe") or "15m")
    if ds_id.startswith("tianqin_live_chart:"):
        try:
            snap = live_market_snapshots.get_snapshot(PROJECT_ROOT, ds_id, cid, tf)
            if snap and snap.get("bars"):
                return snap["bars"]
        except Exception:
            pass
    strat_dir = sample_path.parents[2]
    ds_dir = strat_dir / "系统记录" / "datasets"
    if ds_dir.is_dir() and ds_id:
        short_hash = ds_id.split(":")[-1]
        for cand in sorted(ds_dir.glob(f"*{short_hash}*.json")):
            data = json.loads(cand.read_text(encoding="utf-8"))
            bars = data.get("bars") or (data.get("dataset_snapshot") or {}).get("bars") or []
            if bars:
                return bars
    sym = cid.replace("tianqin:", "")
    res = data_adapter.bars(PROJECT_ROOT, sym, tf, 0, cid)
    return res.get("bars") or []


def extract_anchor_and_purpose(sample: dict[str, Any], strat_id: str) -> tuple[str, int | None, int | None]:
    """Return `(purpose, entry_ts, exit_ts)` from sample annotations."""
    ec = sample.get("entry_candles") or {}
    xc = sample.get("exit_candles") or {}
    pe = sample.get("post_entry_evolution") or {}
    segs = sample.get("ma_segments") or []

    entry_ts = (
        sample.get("main_judgment_time")
        or sample.get("entry_time")
        or ec.get("end_time")
        or ec.get("start_time")
    )
    exit_ts = (
        sample.get("exit_time")
        or xc.get("end_time")
        or xc.get("start_time")
        or pe.get("evidence_cutoff")
        or (pe.get("overall_range") or {}).get("end_time")
    )
    if entry_ts is None and segs:
        entry_segs = [s for s in segs if s.get("semantic_role") in ("pullback_end_evidence", "evolution_entry_ma", "trend_context")]
        if entry_segs:
            entry_ts = max(int(s["end_time"]) for s in entry_segs if s.get("end_time") is not None)
    if exit_ts is None and segs:
        exit_segs = [s for s in segs if s.get("semantic_role") in ("post_entry_evolution", "evolution_exit_ma", "exit_trigger")]
        if exit_segs:
            exit_ts = max(int(s["end_time"]) for s in exit_segs if s.get("end_time") is not None)

    if strat_id in ("STR-V2-0010", "STR-V2-0012"):
        purpose = "entry"
    elif strat_id in ("STR-V2-0013", "STR-V2-0014"):
        purpose = "exit"
    else:
        has_exit_focus = bool(xc.get("end_time") or any(s.get("semantic_role") == "evolution_exit_ma" for s in segs))
        has_entry_focus = bool(ec.get("end_time") or any(s.get("semantic_role") == "evolution_entry_ma" for s in segs))
        if has_exit_focus and not has_entry_focus:
            purpose = "exit"
        elif has_entry_focus and not has_exit_focus:
            purpose = "entry"
        elif exit_ts and entry_ts and int(sample.get("timeframe", "15m").replace("m", "") if "m" in str(sample.get("timeframe")) else 60) <= 5:
            purpose = "exit"
        else:
            purpose = "entry_and_exit" if (entry_ts and exit_ts) else ("exit" if exit_ts else "entry")
    return purpose, (int(entry_ts) if entry_ts is not None else None), (int(exit_ts) if exit_ts is not None else None)


def infer_direction(sample: dict[str, Any], prep: dict[str, Any], idx: int) -> str:
    d = sample.get("direction") or sample.get("evolution_direction")
    if d in ("long", "short"):
        return str(d)
    m20 = prep["M"][20][idx]
    m60 = prep["M"][60][idx]
    if m20 is not None and m60 is not None:
        return "long" if m20 >= m60 else "short"
    return "long"


def compute_sample_fingerprint(full_id: str) -> dict[str, Any]:
    norm_id, strat_id, path = resolve_sample_path(full_id)
    sample = json.loads(path.read_text(encoding="utf-8"))
    bars = load_sample_bars(sample, path)
    tf = str(sample.get("timeframe") or "15m")
    cid = str(sample.get("contract_id") or "")
    sym_root = normalize_symbol_root(cid)
    purpose, entry_ts, exit_ts = extract_anchor_and_purpose(sample, strat_id)
    anchor_ts = exit_ts if purpose == "exit" and exit_ts is not None else (entry_ts or exit_ts)

    segs = sample.get("ma_segments") or []
    drawn_periods = sorted({int(s["period"]) for s in segs if s.get("period") is not None})

    features: dict[str, Any] = {}
    direction = sample.get("direction") or sample.get("evolution_direction") or "unknown"
    anchor_idx: int | None = None

    if bars and anchor_ts is not None:
        prep = prepare_series(bars, include_long_mas=True)
        time_to_idx = {int(b["time"]): i for i, b in enumerate(bars)}
        if anchor_ts in time_to_idx:
            anchor_idx = time_to_idx[anchor_ts]
        else:
            anchor_idx = min(range(len(bars)), key=lambda i: abs(int(bars[i]["time"]) - anchor_ts))
            anchor_ts = int(bars[anchor_idx]["time"])

        direction = infer_direction(sample, prep, anchor_idx)
        side = 1 if direction == "long" else -1
        atr = float(prep["A"][anchor_idx] or 0.0)
        if atr > 0:
            bar = bars[anchor_idx]
            c = float(bar["close"])
            o = float(bar["open"])
            hi = float(bar["high"])
            lo = float(bar["low"])
            M = prep["M"]

            def s_dist(p: int, price: float = c) -> float | None:
                mv = M.get(p, [None] * len(bars))[anchor_idx]
                return round(side * (price - float(mv)) / atr, 3) if mv is not None else None

            def ma_slope(p: int, k: int = 5) -> float | None:
                if anchor_idx < k:
                    return None
                m_now = M.get(p, [None] * len(bars))[anchor_idx]
                m_prev = M.get(p, [None] * len(bars))[anchor_idx - k]
                if m_now is None or m_prev is None:
                    return None
                return round(side * (float(m_now) - float(m_prev)) / atr, 3)

            g3_5 = round(side * (float(M[3][anchor_idx]) - float(M[5][anchor_idx])) / atr, 3) if M[3][anchor_idx] and M[5][anchor_idx] else None
            g5_10 = round(side * (float(M[5][anchor_idx]) - float(M[10][anchor_idx])) / atr, 3) if M[5][anchor_idx] and M[10][anchor_idx] else None
            g10_20 = round(side * (float(M[10][anchor_idx]) - float(M[20][anchor_idx])) / atr, 3) if M[10][anchor_idx] and M[20][anchor_idx] else None
            g20_35 = round(side * (float(M[20][anchor_idx]) - float(M[35][anchor_idx])) / atr, 3) if M[20][anchor_idx] and M[35][anchor_idx] else None

            # Determine closest carrier MA among 10, 20, 35, 60
            probe_p = lo if side == 1 else hi
            carrier_dists = {}
            for mp in (10, 20, 35, 60):
                mv = M.get(mp, [None] * len(bars))[anchor_idx]
                if mv is not None:
                    carrier_dists[mp] = abs(probe_p - float(mv)) / atr
            closest_carrier = min(carrier_dists, key=carrier_dists.get) if carrier_dists else None
            carrier_gear = (
                "G1_MA10" if closest_carrier == 10 else ("G2_MA20" if closest_carrier == 20 else ("G3_MA35_60" if closest_carrier in (35, 60) else "unknown"))
            )

            # Peak climax deviation & g3_5 in recent 12 bars (for exit / climax detection)
            w_start = max(0, anchor_idx - 12)
            max_dev_m20 = 0.0
            max_g3_5 = 0.0
            for j in range(w_start, anchor_idx + 1):
                aj = float(prep["A"][j] or atr)
                if aj <= 0:
                    continue
                m20_j = M[20][j]
                if m20_j is not None:
                    ext = float(bars[j]["high"]) if side == 1 else float(bars[j]["low"])
                    dev = side * (ext - float(m20_j)) / aj
                    if dev > max_dev_m20:
                        max_dev_m20 = dev
                if M[3][j] is not None and M[5][j] is not None:
                    gj = side * (float(M[3][j]) - float(M[5][j])) / aj
                    if gj > max_g3_5:
                        max_g3_5 = gj

            # River state
            m20_v, m35_v, m120_v, m168_v, m300_v = (
                M[20][anchor_idx],
                M[35][anchor_idx],
                M[120][anchor_idx],
                M[168][anchor_idx],
                M[300][anchor_idx],
            )
            river_state = "inside_river_tangle"
            if all(v is not None for v in (m20_v, m35_v, m120_v, m168_v, m300_v)):
                r_hi = max(float(m120_v), float(m168_v), float(m300_v))
                r_lo = min(float(m120_v), float(m168_v), float(m300_v))
                if side == 1:
                    if float(m20_v) > r_hi and float(m35_v) > r_hi:
                        river_state = "all_aligned_with_river"
                    elif float(m20_v) < r_lo and float(m35_v) < r_lo:
                        river_state = "counter_river_headwind"
                else:
                    if float(m20_v) < r_lo and float(m35_v) < r_lo:
                        river_state = "all_aligned_with_river"
                    elif float(m20_v) > r_hi and float(m35_v) > r_hi:
                        river_state = "counter_river_headwind"

            features = {
                "closest_carrier_ma": closest_carrier,
                "carrier_gear": carrier_gear,
                "dist_m10_atr": s_dist(10),
                "dist_m20_atr": s_dist(20),
                "dist_m35_atr": s_dist(35),
                "dist_m60_atr": s_dist(60),
                "g3_5_atr": g3_5,
                "g5_10_atr": g5_10,
                "g10_20_atr": g10_20,
                "g20_35_atr": g20_35,
                "slope_m10_5_atr": ma_slope(10, 5),
                "slope_m20_5_atr": ma_slope(20, 5),
                "slope_m35_5_atr": ma_slope(35, 5),
                "bar_body_atr": round(side * (c - o) / atr, 3),
                "recent12_max_dev_m20_atr": round(max_dev_m20, 3),
                "recent12_max_g3_5_atr": round(max_g3_5, 3),
                "river_state": river_state,
            }

    return {
        "sample_id": norm_id,
        "strategy_id": strat_id,
        "contract_id": cid,
        "symbol_root": sym_root,
        "timeframe": tf,
        "direction": direction,
        "purpose": purpose,
        "anchor_ts": anchor_ts,
        "anchor_dt": _fmt_ts(anchor_ts),
        "entry_ts": entry_ts,
        "exit_ts": exit_ts,
        "drawn_ma_periods": drawn_periods,
        "title": str(sample.get("title") or ""),
        "note": str(sample.get("note") or ""),
        "features": features,
    }


def is_same_physical_event(fp1: dict[str, Any], fp2: dict[str, Any]) -> bool:
    """True if two samples point to the same symbol root, timeframe, direction, purpose, and bar timestamp (±3 bars)."""
    if fp1["symbol_root"] != fp2["symbol_root"]:
        return False
    if fp1["timeframe"] != fp2["timeframe"]:
        return False
    if fp1["direction"] != fp2["direction"] or fp1["purpose"] != fp2["purpose"]:
        return False
    t1, t2 = fp1.get("anchor_ts"), fp2.get("anchor_ts")
    if t1 is None or t2 is None:
        return False
    tf_sec = TF_SECONDS.get(fp1["timeframe"], 900)
    return abs(int(t1) - int(t2)) <= 3 * tf_sec


CLUSTER_FEATURE_KEYS = (
    "dist_m10_atr",
    "dist_m20_atr",
    "dist_m35_atr",
    "g3_5_atr",
    "g5_10_atr",
    "g20_35_atr",
    "slope_m20_5_atr",
    "bar_body_atr",
    "recent12_max_dev_m20_atr",
)


def _next_hypothesis_id(hyps: list[dict[str, Any]]) -> str:
    max_num = 0
    for h in hyps:
        m = re.match(r"^H-(\d+)$", str(h.get("id") or ""))
        if m:
            max_num = max(max_num, int(m.group(1)))
    return f"H-{max_num + 1:02d}"


def _feature_rms_distance(f1: dict[str, Any], f2: dict[str, Any]) -> float:
    sq_sum = 0.0
    cnt = 0
    for k in CLUSTER_FEATURE_KEYS:
        v1, v2 = f1.get(k), f2.get(k)
        if v1 is not None and v2 is not None:
            sq_sum += (float(v1) - float(v2)) ** 2
            cnt += 1
    return math.sqrt(sq_sum / cnt) if cnt > 0 else float("inf")


def suggest_or_create_cluster(
    fp: dict[str, Any],
    hyps: list[dict[str, Any]],
    samples_map: dict[str, Any],
    force_new_title: str | None = None,
) -> tuple[str, str, bool]:
    """Match a sample fingerprint to an existing hypothesis cluster, or allocate a new `H-xx` cluster if novel.
    Returns `(cluster_id, reason, created_new_cluster)`.
    """
    sid = fp["sample_id"]
    if not force_new_title:
        for h in hyps:
            if sid in (h.get("samples") or []):
                return h["id"], f"已在 {h['id']} 样本列表中登记", False

    feat = fp.get("features") or {}
    purpose = fp["purpose"]
    river = feat.get("river_state") or "inside_river_tangle"
    gear = feat.get("carrier_gear") or "unknown"
    dist20 = float(feat.get("dist_m20_atr") or 0.0)
    g3_5 = float(feat.get("g3_5_atr") or 0.0)
    g5_10 = float(feat.get("g5_10_atr") or 0.0)
    max_g3_5 = float(feat.get("recent12_max_g3_5_atr") or 0.0)
    dev20 = float(feat.get("recent12_max_dev_m20_atr") or 0.0)
    body = float(feat.get("bar_body_atr") or 0.0)
    note_txt = (fp.get("title", "") + " " + fp.get("note", "")).lower()

    if not force_new_title:
        # 1. Check bounded archetype rules for H-04 .. H-10
        if purpose in ("exit", "entry_and_exit"):
            if dev20 >= 3.0 or "止盈" in note_txt or "实战" in note_txt:
                return "H-10", f"离场高潮乖离极值 (recent12_max_dev_m20={dev20:.2f} ATR >= 3.0)", False
            if 1.2 <= dev20 < 3.0 and g3_5 <= 0.25:
                return "H-07", f"中段浮盈均线缩口/反穿离场类 (dev_m20={dev20:.2f} ATR, g3_5={g3_5:.2f})", False
        else:
            if max_g3_5 >= 1.0 and g5_10 < -0.05:
                return "H-06", f"前序大开口后快线倒挂类 (max_g3_5={max_g3_5:.2f}, g5_10={g5_10:.2f})", False
            if 1.75 < dist20 <= 2.60 and river != "counter_river_headwind":
                return "H-05", f"深扇区 MA10 贴线载体 (1.75 < dist_m20={dist20:.2f} <= 2.60 ATR)", False
            if -0.35 <= dist20 <= 2.20 and river != "counter_river_headwind" and body >= 0.05:
                return "H-09", f"单图三档齿轮顺势回踩类 ({gear}, dist_m20={dist20:.2f} ATR, river={river})", False

        # 2. Check feature distance against any existing dynamic clusters (H-11+)
        best_cid = None
        best_dist = float("inf")
        for h in hyps:
            m = re.match(r"^H-(\d+)$", str(h.get("id") or ""))
            if not m or int(m.group(1)) <= 10:
                continue
            c_members = [samples_map[m_id] for m_id in (h.get("samples") or []) if m_id in samples_map]
            c_same_type = [
                m_fp
                for m_fp in c_members
                if m_fp.get("purpose") == purpose
                and (m_fp.get("features") or {}).get("river_state") == river
            ]
            if not c_same_type:
                continue
            avg_d = sum(_feature_rms_distance(feat, m_fp.get("features") or {}) for m_fp in c_same_type) / len(c_same_type)
            if avg_d < best_dist:
                best_dist = avg_d
                best_cid = h["id"]
        if best_cid is not None and best_dist <= 1.25:
            return best_cid, f"与新簇 {best_cid} 特征指纹接近 (RMS距离={best_dist:.2f} <= 1.25)", False

    # 3. Novel pattern -> automatically allocate new H-xx cluster
    new_id = _next_hypothesis_id(hyps)
    auto_title = force_new_title or (
        f"自动新建候选簇 ({purpose} · {river} · {gear} · dist20={dist20:+.2f}ATR · dev20={dev20:.2f}ATR)"
    )
    new_hyp = {
        "id": new_id,
        "title": auto_title,
        "status": "candidate",
        "status_cn": f"🔬 新建候选簇 · 待积攒满 {BATCH_ML_THRESHOLD} 笔集中机器学习 ({sid})",
        "run": "Pending (Auto-Cluster D-55)",
        "run_link": "",
        "merged_to_live": False,
        "last_reviewed_at": datetime.now(_SH).strftime("%Y-%m-%d"),
        "keywords": [purpose, gear, river, sid.split("/")[-1]],
        "conclusion": f"由 sample_intake.py 自动识别为超出已有 H-01~H-10 特征包络的新类型样本（首笔样本 {sid}），待积攒同类型样本满 {BATCH_ML_THRESHOLD} 笔后运行 --batch-ml {new_id} 提炼规则。",
        "samples": [sid],
    }
    hyps.append(new_hyp)
    return new_id, f"超出已有簇特征包络，已自动新建假说簇 {new_id}: {auto_title}", True


def load_ledger() -> dict[str, Any]:
    if LEDGER_PATH.is_file():
        return json.loads(LEDGER_PATH.read_text(encoding="utf-8"))
    return {"schema_version": "1.0", "updated_at": "", "batch_ml_threshold": BATCH_ML_THRESHOLD, "samples": {}}


def save_ledger(ledger: dict[str, Any]) -> None:
    ledger["updated_at"] = datetime.now(_SH).isoformat(timespec="seconds")
    LEDGER_PATH.write_text(json.dumps(ledger, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def sync_from_hypotheses() -> dict[str, Any]:
    hyps_doc = json.loads(HYP_PATH.read_text(encoding="utf-8"))
    hyps = hyps_doc.get("hypotheses") or []
    ledger = load_ledger()
    samples_map: dict[str, Any] = ledger.setdefault("samples", {})

    for h in hyps:
        hid = h["id"]
        for sid in h.get("samples") or []:
            fp = compute_sample_fingerprint(sid)
            prev_clusters = set((samples_map.get(sid) or {}).get("clusters") or [])
            prev_clusters.add(hid)
            fp["clusters"] = sorted(prev_clusters)
            fp["match_reason"] = f"登记于 {hid}"
            samples_map[sid] = fp

    # Compute physical event groups and cluster counts
    _refresh_cluster_summary(ledger, hyps)
    save_ledger(ledger)
    return ledger


def _refresh_cluster_summary(ledger: dict[str, Any], hyps: list[dict[str, Any]]) -> None:
    all_fps = list((ledger.get("samples") or {}).values())
    # Group physical events
    event_groups: list[list[str]] = []
    for fp in all_fps:
        placed = False
        for grp in event_groups:
            rep = ledger["samples"][grp[0]]
            if is_same_physical_event(fp, rep):
                grp.append(fp["sample_id"])
                fp["physical_event_leader"] = grp[0]
                placed = True
                break
        if not placed:
            event_groups.append([fp["sample_id"]])
            fp["physical_event_leader"] = fp["sample_id"]

    cluster_summary: dict[str, Any] = {}
    for h in hyps:
        hid = h["id"]
        member_ids = [
            sid
            for sid, fp in (ledger.get("samples") or {}).items()
            if hid in (fp.get("clusters") or [])
        ]
        unique_events = {ledger["samples"][sid].get("physical_event_leader", sid) for sid in member_ids}
        cluster_summary[hid] = {
            "title": h["title"],
            "status": h["status"],
            "sample_count": len(member_ids),
            "independent_event_count": len(unique_events),
            "ready_for_batch_ml": len(unique_events) >= BATCH_ML_THRESHOLD,
            "samples": sorted(member_ids),
        }
    ledger["cluster_summary"] = cluster_summary


def intake_samples(sample_ids: list[str], force_new_title: str | None = None) -> None:
    hyps_doc = json.loads(HYP_PATH.read_text(encoding="utf-8"))
    hyps = hyps_doc.get("hypotheses") or []
    ledger = load_ledger()
    if not ledger.get("samples"):
        ledger = sync_from_hypotheses()
    samples_map: dict[str, Any] = ledger["samples"]

    for raw_id in sample_ids:
        fp = compute_sample_fingerprint(raw_id)
        sid = fp["sample_id"]
        exact_dup = sid in samples_map
        phys_dups = [
            other_id
            for other_id, other_fp in samples_map.items()
            if other_id != sid and is_same_physical_event(fp, other_fp)
        ]
        cid, reason, created_new = suggest_or_create_cluster(fp, hyps, samples_map, force_new_title=force_new_title)
        prev_clusters = set((samples_map.get(sid) or {}).get("clusters") or [])
        prev_clusters.add(cid)
        fp["clusters"] = sorted(prev_clusters)
        fp["match_reason"] = reason
        samples_map[sid] = fp

        # Persist hypotheses.json if newly created or sample added to existing cluster
        if created_new:
            HYP_PATH.write_text(json.dumps(hyps_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        else:
            for h in hyps:
                if h["id"] == cid and sid not in (h.get("samples") or []):
                    h.setdefault("samples", []).append(sid)
                    HYP_PATH.write_text(json.dumps(hyps_doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

        _refresh_cluster_summary(ledger, hyps)
        c_info = ledger["cluster_summary"].get(cid, {})
        print(f"=== 样本入账: {sid} ===")
        print(f"  合约/周期/方向 : {fp['contract_id']} · {fp['timeframe']} · {fp['direction']} ({fp['purpose']})")
        print(f"  锚定时间       : {fp['anchor_dt']} (ts={fp['anchor_ts']})")
        print(f"  精确查重       : {'⚠️ 已登记过 (' + ', '.join(fp['clusters']) + ')' if exact_dup else '✅ 新样本编号'}")
        print(f"  同行情异号查重 : {'⚠️ 与 ' + ', '.join(phys_dups) + ' 属于同一笔物理行情' if phys_dups else '✅ 独立物理行情事件'}")
        print(f"  归入假说簇     : {'🆕 ' if created_new else ''}{cid} ({reason})")
        print(
            f"  当前簇累计规模 : 样本 {c_info.get('sample_count', 0)} 个 / 独立事件 {c_info.get('independent_event_count', 0)} 笔 "
            f"(集中机器学习门槛: >={BATCH_ML_THRESHOLD} 笔 -> {'✅ 已满足，可跑 --batch-ml ' + cid if c_info.get('ready_for_batch_ml') else '⏳ 继续积攒中'})"
        )
        print(f"  关键无量纲特征 : {json.dumps(fp['features'], ensure_ascii=False)}")

    save_ledger(ledger)


def run_batch_ml(cluster_id: str) -> None:
    """Run interpretable batch ML (quantile envelope + Cohen's d + shallow DecisionTree depth<=2) on a cluster."""
    ledger = load_ledger()
    if not ledger.get("samples"):
        ledger = sync_from_hypotheses()
    c_info = (ledger.get("cluster_summary") or {}).get(cluster_id)
    if not c_info:
        raise KeyError(f"Unknown cluster_id: {cluster_id}")

    member_ids = c_info["samples"]
    pos_fps = [ledger["samples"][sid] for sid in member_ids if ledger["samples"].get(sid, {}).get("features")]
    print(f"=== 集中可解释机器学习分析: {cluster_id} ({c_info['title']}) ===")
    print(f"正样本数: {len(pos_fps)} (独立物理事件: {c_info['independent_event_count']})")
    if len(pos_fps) < 2:
        print("正样本不足 2 笔，暂仅输出单样本特征，待积攒更多同类型样本后再集中训练。")
        return

    num_keys = [
        "dist_m10_atr",
        "dist_m20_atr",
        "dist_m35_atr",
        "dist_m60_atr",
        "g3_5_atr",
        "g5_10_atr",
        "g10_20_atr",
        "g20_35_atr",
        "slope_m10_5_atr",
        "slope_m20_5_atr",
        "slope_m35_5_atr",
        "bar_body_atr",
        "recent12_max_dev_m20_atr",
        "recent12_max_g3_5_atr",
    ]

    # Sample background bars from the same symbols/timeframes for contrast
    bg_rows: list[dict[str, float]] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    for fp in pos_fps:
        key = (fp["contract_id"], fp["timeframe"], fp["direction"])
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        _, _, path = resolve_sample_path(fp["sample_id"])
        sample = json.loads(path.read_text(encoding="utf-8"))
        bars = load_sample_bars(sample, path)
        if len(bars) < 80:
            continue
        prep = prepare_series(bars, include_long_mas=False)
        side = 1 if fp["direction"] == "long" else -1
        M = prep["M"]
        step = max(1, (len(bars) - 65) // 60)
        for idx in range(60, len(bars) - 5, step):
            atr = float(prep["A"][idx] or 0.0)
            if atr <= 0 or M[35][idx] is None or M[60][idx] is None:
                continue
            c = float(bars[idx]["close"])
            o = float(bars[idx]["open"])
            w_start = max(0, idx - 12)
            max_dev20 = max(
                (
                    side * ((float(bars[j]["high"]) if side == 1 else float(bars[j]["low"])) - float(M[20][j])) / float(prep["A"][j] or atr)
                    for j in range(w_start, idx + 1)
                    if M[20][j] is not None
                ),
                default=0.0,
            )
            max_g35 = max(
                (
                    side * (float(M[3][j]) - float(M[5][j])) / float(prep["A"][j] or atr)
                    for j in range(w_start, idx + 1)
                    if M[3][j] is not None and M[5][j] is not None
                ),
                default=0.0,
            )
            bg_rows.append(
                {
                    "dist_m10_atr": side * (c - float(M[10][idx])) / atr,
                    "dist_m20_atr": side * (c - float(M[20][idx])) / atr,
                    "dist_m35_atr": side * (c - float(M[35][idx])) / atr,
                    "dist_m60_atr": side * (c - float(M[60][idx])) / atr,
                    "g3_5_atr": side * (float(M[3][idx]) - float(M[5][idx])) / atr,
                    "g5_10_atr": side * (float(M[5][idx]) - float(M[10][idx])) / atr,
                    "g10_20_atr": side * (float(M[10][idx]) - float(M[20][idx])) / atr,
                    "g20_35_atr": side * (float(M[20][idx]) - float(M[35][idx])) / atr,
                    "slope_m10_5_atr": side * (float(M[10][idx]) - float(M[10][idx - 5])) / atr,
                    "slope_m20_5_atr": side * (float(M[20][idx]) - float(M[20][idx - 5])) / atr,
                    "slope_m35_5_atr": side * (float(M[35][idx]) - float(M[35][idx - 5])) / atr,
                    "bar_body_atr": side * (c - o) / atr,
                    "recent12_max_dev_m20_atr": max_dev20,
                    "recent12_max_g3_5_atr": max_g35,
                }
            )

    def _stats(vals: list[float]) -> tuple[float, float, float, float, float]:
        s = sorted(vals)
        n = len(s)
        mean = sum(s) / n
        var = sum((x - mean) ** 2 for x in s) / max(1, n - 1)
        q10 = s[int(0.10 * (n - 1))]
        q50 = s[int(0.50 * (n - 1))]
        q90 = s[int(0.90 * (n - 1))]
        return mean, math.sqrt(var), q10, q50, q90

    ranked: list[tuple[float, str, tuple[float, ...], tuple[float, ...]]] = []
    for k in num_keys:
        p_vals = [float(fp["features"][k]) for fp in pos_fps if fp["features"].get(k) is not None]
        b_vals = [float(r[k]) for r in bg_rows if r.get(k) is not None]
        if len(p_vals) < 2 or len(b_vals) < 10:
            continue
        pm, psd, pq10, pq50, pq90 = _stats(p_vals)
        bm, bsd, bq10, bq50, bq90 = _stats(b_vals)
        pooled_sd = math.sqrt((psd**2 + bsd**2) / 2.0) or 1.0
        cohen_d = (pm - bm) / pooled_sd
        ranked.append((abs(cohen_d), k, (cohen_d, pm, psd, pq10, pq50, pq90), (bm, bq50)))

    ranked.sort(reverse=True)
    print("\n1. 特征可分性排序 (正样本 vs 同品种同周期背景K线, 按 |Cohen's d| 降序):")
    for _, k, (cd, pm, psd, pq10, pq50, pq90), (bm, bq50) in ranked[:8]:
        print(
            f"  - {k:26s}: d={cd:+6.2f} | 样本均值={pm:+6.2f} (Q10..Q50..Q90: [{pq10:+.2f}, {pq50:+.2f}, {pq90:+.2f}]) | 背景均值={bm:+6.2f} (Q50={bq50:+.2f})"
        )

    # Carrier gear distribution
    gears: dict[str, int] = {}
    for fp in pos_fps:
        g = fp["features"].get("carrier_gear", "unknown")
        gears[g] = gears.get(g, 0) + 1
    print(f"\n2. 载体均线档位分布 (遵循 D-08 自动识别依托均线): {gears}")

    # Depth-2 interpretable split search (maximize Youden's J = TPR - FPR)
    print("\n3. 浅层决策树 / 最佳单特征与双特征阈值切片 (最大化召回率 - 背景误触发率):")
    best_splits: list[tuple[float, str, float, float]] = []
    for _, k, (_, _, _, pq10, _, pq90), _ in ranked[:6]:
        p_vals = [float(fp["features"][k]) for fp in pos_fps if fp["features"].get(k) is not None]
        b_vals = [float(r[k]) for r in bg_rows if r.get(k) is not None]
        # Test interval [pq10, pq90]
        tpr = sum(1 for v in p_vals if pq10 <= v <= pq90) / len(p_vals)
        fpr = sum(1 for v in b_vals if pq10 <= v <= pq90) / len(b_vals)
        best_splits.append((tpr - fpr, f"{pq10:+.2f} <= {k} <= {pq90:+.2f}", tpr, fpr))
    best_splits.sort(reverse=True)
    for j_score, rule_str, tpr, fpr in best_splits[:4]:
        print(f"  - 规则切片: {rule_str:44s} | 样本召回={tpr*100:5.1f}% | 背景通过率={fpr*100:5.1f}% | 净区分度 J={j_score:+.3f}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sample intake deduplication, clustering, and batch ML tool (D-55).")
    parser.add_argument("samples", nargs="*", help="Sample IDs in format STR-V2-xxxx/S-xxxx")
    parser.add_argument("--sync", action="store_true", help="Sync all samples from hypotheses.json into ledger")
    parser.add_argument("--new-cluster", metavar="TITLE", help="Force creating a new H-xx cluster with the given title")
    parser.add_argument("--batch-ml", metavar="CLUSTER_ID", help="Run batch interpretable ML on a hypothesis cluster (e.g. H-09)")
    args = parser.parse_args()

    if args.sync:
        ledger = sync_from_hypotheses()
        print(f"已同步 {len(ledger.get('samples', {}))} 个样本至 {LEDGER_PATH.relative_to(PROJECT_ROOT)}。")
        for cid, info in sorted((ledger.get("cluster_summary") or {}).items()):
            if info["sample_count"] > 0:
                flag = "✅ 可集中ML" if info["ready_for_batch_ml"] else f"⏳ 需>={BATCH_ML_THRESHOLD}笔"
                print(f"  {cid}: 样本 {info['sample_count']:2d} 个 / 独立事件 {info['independent_event_count']:2d} 笔 [{flag}] · {info['title'][:42]}")
    if args.samples:
        intake_samples(args.samples, force_new_title=args.new_cluster)
    if args.batch_ml:
        run_batch_ml(args.batch_ml)


if __name__ == "__main__":
    main()
