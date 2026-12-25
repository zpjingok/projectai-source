"""Stage P2 step 2a: walk-forward outer forecasts for one Package-03 card (EV10 G1 / EV11 G2 / EV12 descriptive).

HARD GATES (checked BEFORE any full-pool read):
  1. evidence/p1_calibration_<card>.json p1_verdict == CALIBRATION_PASS (EV12: EV10 P1 PASS, knowledge-only).
  2. runs/evolution_ledger.jsonl contains this card's PRE_REGISTERED row (via evidence/ledger_appends.json) with
     the pre-CP-3 and pre-3B prefixes byte-exact.
Per outer year v the Y columns are PHYSICALLY masked (-999) for every row with year >= v before any fit.
Arms run in <= 4 spawned workers, each installing its own audit hook (traces merged into the trace file).
Writes d_only_local/pkg03_<card>_outer_forecasts.parquet + evidence/forecasts_manifest_<card>.json.
ZERO outer scores are computed here.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor
import datetime as dt
import hashlib
import json
import multiprocessing as mp
import os
from pathlib import Path
import resource
import sys
import time
from typing import Any, Dict, List, Tuple

for _k in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS"):
    os.environ[_k] = "1"

SRC_DIR = Path(__file__).resolve().parent
SANDBOX_DIR = SRC_DIR.parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from core_v2.data import require_repo_root  # noqa: E402
from core_v2.guards import AUDIT_CONTROLLER, install_runtime_audit_hook  # noqa: E402
import pkg03_core as pc  # noqa: E402

REPO_ROOT = require_repo_root()
POOL_REL = pc.U20_REL + "/d_only_local/u20_mother_pool.parquet"

CARD_ARMS: Dict[str, List[Tuple[str, str, str]]] = {
    # (arm, task, target)
    "EV10": [("B", "G1", "y_clean_adv"), ("B0", "G1", "y_clean_adv"), ("B1", "G1", "y_clean_adv"),
             ("B1_60m_order_only", "G1", "y_clean_adv"), ("B0_60m_sorted_only", "G1", "y_clean_adv"),
             ("B1_shuffled", "G1", "y_clean_adv"), ("B1_last_seg_only", "G1", "y_clean_adv"),
             ("B0_nc", "G1", "y_clean_adv"), ("B1_nc", "G1", "y_clean_adv"),
             ("B0", "G1", "y_clean_adv_ambig_up"), ("B1", "G1", "y_clean_adv_ambig_up")],
    "EV11": [("B_pace", "G2", "y_fp_4state"), ("EV11_challenger", "G2", "y_fp_4state"), ("EV11_pace_only", "G2", "y_fp_4state"),
             ("EV11_grammar_only", "G2", "y_fp_4state"), ("B_pace_nc", "G2", "y_fp_4state"), ("EV11_challenger_nc", "G2", "y_fp_4state"),
             ("B1", "G2", "y_fp_4state"), ("B0", "G2", "y_fp_4state")],
}

_W: Dict[str, Any] = {}


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _worker_init(card: str, parent_pid: int, wid_holder: Any) -> None:
    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p2_worker_" + card, is_subprocess=True,
        parent_os_pid=parent_pid, allowed_parquet_rels=(), allowed_metadata_rels=(POOL_REL,), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=(), allow_subprocess_spawn=False, mode="production",
    )
    import pandas as pd
    import pkg03_models as pm
    df = pd.read_parquet(REPO_ROOT / POOL_REL)
    rows = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_rows.parquet")
    data = pm.load_model_data(df, rows)
    _W["data"] = data
    _W["card"] = card
    if card == "EV11":
        panel = pd.read_parquet(SANDBOX_DIR / "d_only_local/pkg03_bar_panel.parquet")
        gp = pm.GrammarPanel(panel, data["contract_key"], data["bar_idx"], data["side"])
        gby: Dict[int, Any] = {}
        ginfo = {}
        for yr in range(2018, 2024):
            G, info = gp.features_for_cutoff(pm.year_start_ts(yr))
            gby[yr] = pm.grammar_dict(G)
            ginfo[str(yr)] = info
        _W["grammar"] = gby
        _W["grammar_info"] = ginfo
    else:
        _W["grammar"] = None
        _W["grammar_info"] = {}


def _run_arm(spec: Tuple[str, str, str]) -> Dict[str, Any]:
    import numpy as np
    import pkg03_models as pm
    arm, task, target = spec
    data = _W["data"]
    n = len(data["row_uid"])
    P = np.full((n, 4) if task == "G2" else n, np.nan)
    audits = {}
    for v in pc.OUTER_VAL_YEARS:
        y = data[target].copy()
        y[data["year"] >= v] = -999  # physical outer masking BEFORE fitting / CV / calibration
        r = pm.wf_fit_predict(data, arm, task, v, y, grammar_by_year=_W["grammar"])
        P[r["va_mask"]] = r["prob"]
        audits[str(v)] = r["audit"]
    part = SANDBOX_DIR / "evidence" / "trace_parts" / ("%s_%s_%s_%s.jsonl" % (_W["card"], arm, task, target))
    part.parent.mkdir(parents=True, exist_ok=True)
    AUDIT_CONTROLLER.dump_trace_jsonl(part, append=False)
    AUDIT_CONTROLLER.events.clear()
    return {"arm": arm, "task": task, "target": target, "P": P, "audits": audits, "grammar_info": _W["grammar_info"],
            "worker_audit_summary": AUDIT_CONTROLLER.summary()}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--card", required=True, choices=["EV10", "EV11"])
    card = ap.parse_args().card
    t0 = time.perf_counter()
    ru0 = resource.getrusage(resource.RUSAGE_SELF)
    p1 = json.loads((SANDBOX_DIR / ("evidence/p1_calibration_%s.json" % card.lower())).read_text(encoding="utf-8"))
    if p1.get("p1_verdict") != "CALIBRATION_PASS" or not p1.get("p2_unblinding_authorized"):
        raise SystemExit("HARD GATE BLOCKED P2: P1 verdict " + str(p1.get("p1_verdict")))
    appends = json.loads((SANDBOX_DIR / "evidence/ledger_appends.json").read_text(encoding="utf-8"))["appends"]
    if not any(e["kind"] == card + "_PRE_REGISTERED" for e in appends):
        raise SystemExit("HARD GATE BLOCKED P2: no PRE_REGISTERED row for " + card)
    raw = (REPO_ROOT / "runs/evolution_ledger.jsonl").read_bytes()
    if hashlib.sha256(raw[: pc.LEDGER_PRE_CP3_BYTES]).hexdigest() != pc.LEDGER_PRE_CP3_SHA256 or \
            hashlib.sha256(raw[: pc.LEDGER_PRE_3B_BYTES]).hexdigest() != pc.LEDGER_PRE_3B_SHA256:
        raise SystemExit("ledger prefix mismatch")
    if not any(json.loads(ln).get("kind") == card + "_PRE_REGISTERED" for ln in raw.decode("utf-8").splitlines()[321:]):
        raise SystemExit("HARD GATE BLOCKED P2: PRE_REGISTERED row not in ledger")
    if _sha(REPO_ROOT / POOL_REL) != pc.U20_MOTHER_POOL_SHA256:
        raise SystemExit("mother pool SHA mismatch")

    install_runtime_audit_hook(
        repo_root=REPO_ROOT, sandbox_rel=pc.SANDBOX_REL, proc_tag="run_p2_parent_" + card, is_subprocess=False,
        parent_os_pid=os.getpid(), allowed_parquet_rels=(), allowed_metadata_rels=(POOL_REL,), allowed_static_readonly_rels=(),
        allowed_subprocess_scripts=("multiprocessing.spawn", "multiprocessing.resource_tracker"), allow_subprocess_spawn=True,
        mode="production",
    )
    import numpy as np
    import pandas as pd

    specs = CARD_ARMS[card]
    spawn = mp.get_context("spawn")
    with ProcessPoolExecutor(max_workers=4, mp_context=spawn, initializer=_worker_init, initargs=(card, os.getpid(), None)) as ex:
        results = list(ex.map(_run_arm, specs))
    df = pd.read_parquet(REPO_ROOT / POOL_REL, columns=["row_uid", "symbol", "contract_id", "year", "open_ts", "close_ts", "side",
                                                         "d10_block_32_uid", "sync_30d_block_id", "symbol_30d_block_key"])
    first = results[0]["P"]
    outer = np.isfinite(first) if first.ndim == 1 else np.all(np.isfinite(first), axis=1)
    out = {c: df[c].to_numpy()[outer] for c in df.columns}
    audits = {}
    for r in results:
        P = r["P"]
        ok = np.isfinite(P) if P.ndim == 1 else np.all(np.isfinite(P), axis=1)
        if not bool(np.array_equal(ok, outer)):
            raise RuntimeError("outer row set differs across arms: " + r["arm"])
        tag = r["arm"] + ("" if r["target"] in ("y_clean_adv", "y_fp_4state") else "_ambig")
        if r["task"] == "G1":
            out["p_%s_g1" % tag] = P[outer]
        else:
            for c in range(4):
                out["p_%s_g2_c%d" % (tag, c)] = P[outer, c]
        audits["%s|%s|%s" % (r["arm"], r["task"], r["target"])] = r["audits"]
    fdf = pd.DataFrame(out)
    fpath = SANDBOX_DIR / "d_only_local" / ("pkg03_%s_outer_forecasts.parquet" % card.lower())
    fdf.to_parquet(fpath, index=False, compression="snappy")
    fsha = _sha(fpath)
    # merge worker trace parts into the evidence trace (deterministic order)
    trace = SANDBOX_DIR / "evidence/file_access_trace.jsonl"
    parts = sorted((SANDBOX_DIR / "evidence/trace_parts").glob(card + "_*.jsonl"))
    with trace.open("a", encoding="utf-8") as fo:
        for p in parts:
            fo.write(p.read_text(encoding="utf-8"))
    for p in parts:
        p.unlink()
    AUDIT_CONTROLLER.dump_trace_jsonl(trace, append=True)
    ru1 = resource.getrusage(resource.RUSAGE_SELF); ruc = resource.getrusage(resource.RUSAGE_CHILDREN)
    cpu = (ru1.ru_utime - ru0.ru_utime) + (ru1.ru_stime - ru0.ru_stime) + ruc.ru_utime + ruc.ru_stime
    man = {
        "schema_version": "PKG03_OUTER_FORECASTS_MANIFEST_V1", "card": card,
        "sealed_at_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "mother_pool_sha256": pc.U20_MOTHER_POOL_SHA256, "p1_verdict": p1["p1_verdict"], "outer_scores_computed_in_step2a": False,
        "outer_y_masking": "y[year >= v] = -999 before every fit / CV / calibration of outer fold v",
        "forecasts_parquet": {"path": pc.SANDBOX_REL + "/d_only_local/" + fpath.name, "rows": int(len(fdf)), "columns": list(fdf.columns),
                              "sha256": fsha, "gitignored": True},
        "arms": [list(s) for s in specs], "fold_audits": audits,
        "grammar_fold_fits": results[0]["grammar_info"],
        "worker_audit_summaries": [r["worker_audit_summary"] for r in results],
        "wall_seconds": round(time.perf_counter() - t0, 3), "total_cpu_seconds": round(cpu, 3),
        "peak_rss_bytes_parent": int(ru1.ru_maxrss), "peak_rss_bytes_children_max": int(ruc.ru_maxrss),
        "audit_summary": AUDIT_CONTROLLER.summary(),
    }
    (SANDBOX_DIR / ("evidence/forecasts_manifest_%s.json" % card.lower())).write_text(json.dumps(man, indent=2, sort_keys=True, default=float) + "\n", encoding="utf-8")
    with (SANDBOX_DIR / "ATTEMPT_LEDGER.jsonl").open("a", encoding="utf-8") as f:
        f.write(json.dumps({"seq": 4, "stage": "P2_STEP2A_FORECASTS_%s" % card, "status": "FORECASTS_SEALED_OK", "timestamp_utc": man["sealed_at_utc"],
                            "wall_seconds": man["wall_seconds"], "total_cpu_seconds": man["total_cpu_seconds"], "forecasts_sha256": fsha,
                            "outer_rows": int(len(fdf))}, sort_keys=True) + "\n")
    print(json.dumps({"card": card, "status": "FORECASTS_SEALED_OK", "outer_rows": int(len(fdf)), "sha256": fsha,
                      "wall_seconds": man["wall_seconds"]}, indent=1))


if __name__ == "__main__":
    main()
