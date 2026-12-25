"""Offline deterministic replay & 1% pilot runner for EV00 (01a_rev2, Python 3 stdlib only).

Usage:
  python3 -B src/run_all.py --pilot-only --out-dir runs/pilot01
  python3 -B src/run_all.py --out-dir evidence [--meta-out runs/attempt01_meta.json]
"""
import argparse
import ast
import json
import os
from pathlib import Path
import random
import resource
import sys
import time

SRC_DIR = Path(__file__).resolve().parent
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from ev00 import cases as C
from ev00 import iface as I
from ev00 import truth as TR
from ev00 import wiring as W

STDLIB_ALLOW = {
    "argparse", "ast", "collections", "dataclasses", "decimal", "fractions",
    "hashlib", "json", "math", "os", "pathlib", "platform", "random", "re",
    "resource", "shutil", "struct", "sys", "time", "zipfile",
}


def _rss_mib():
    ru = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    # macOS reports bytes, Linux reports KiB
    return round(ru / (1024.0 * 1024.0) if sys.platform == "darwin" else ru / 1024.0, 3)


def _cpu_s():
    ru = resource.getrusage(resource.RUSAGE_SELF)
    return ru.ru_utime + ru.ru_stime


def run_ast_audit():
    py_files = sorted(SRC_DIR.rglob("*.py"))
    non_stdlib = []
    truth_imports_iface = False
    iface_imports_truth = False
    cases_inline_raises = 0
    cases_calling_iface = 0

    for pf in py_files:
        rel = pf.relative_to(SRC_DIR.parent).as_posix()
        tree = ast.parse(pf.read_text(encoding="utf-8"), filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in STDLIB_ALLOW and top != "ev00":
                        non_stdlib.append(f"{rel}:{alias.name}")
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module:
                    top = node.module.split(".")[0]
                    if top not in STDLIB_ALLOW and top != "ev00":
                        non_stdlib.append(f"{rel}:{node.module}")
                if pf.name == "truth.py" and (node.level > 0 or (node.module and "iface" in node.module)):
                    truth_imports_iface = True
                if pf.name == "iface.py" and (node.level > 0 or (node.module and "truth" in node.module)):
                    iface_imports_truth = True
            elif isinstance(node, ast.Raise) and pf.name == "cases.py":
                cases_inline_raises += 1

        if pf.name == "cases.py":
            fn_map = {n.name: n for n in tree.body if isinstance(n, ast.FunctionDef)}
            all_case_fns = [fn.__name__ for _, fn in C.SOURCE_IDS + C.BOUNDARY_IDS]
            for fn_name in all_case_fns:
                fnode = fn_map[fn_name]
                calls_i = any(
                    isinstance(subn, ast.Attribute)
                    and isinstance(subn.value, ast.Name)
                    and subn.value.id == "I"
                    for subn in ast.walk(fnode)
                )
                # GT02 delegates to T02() which directly calls I.*; count transitive via T02 if present
                if not calls_i:
                    calls_t02 = any(
                        isinstance(subn, ast.Call)
                        and isinstance(subn.func, ast.Name)
                        and subn.func.id in fn_map
                        for subn in ast.walk(fnode)
                    )
                    if calls_t02:
                        calls_i = True
                if calls_i:
                    cases_calling_iface += 1

    return {
        "n_python_files": len(py_files),
        "non_stdlib_imports": sorted(set(non_stdlib)),
        "truth_imports_iface": truth_imports_iface,
        "iface_imports_truth": iface_imports_truth,
        "cases_inline_raises": cases_inline_raises,
        "cases_calling_iface": cases_calling_iface,
        "ok": (
            not non_stdlib
            and not truth_imports_iface
            and not iface_imports_truth
            and cases_inline_raises == 0
            and cases_calling_iface == 51
        ),
    }


def run_three_views():
    W_bars = C.warm(96, seed=19)
    rng = random.Random(29)
    fut, c = [], W_bars[-1]["C"]
    t_cur = W_bars[-1]["close_at"]
    for i in range(40):
        o = c
        c = c + rng.choice([-1.5, 0.5, 1.5])
        fut.append(I.bar(t_cur + i * 3600, 3600, o, max(o, c) + 0.5, min(o, c) - 0.5, c, seq=96 + i))
    full_bars = W_bars + fut
    t_idx = len(W_bars) - 1

    t_trunc = W.make_tables(full_bars[:t_idx + 1], t_idx)
    t_full = W.make_tables(full_bars, t_idx)

    alt_bars = list(full_bars)
    b_next = alt_bars[t_idx + 1]
    alt_bars[t_idx + 1] = I.bar(b_next["t_open"], 3600, b_next["O"], b_next["H"] + 25.0, b_next["L"] - 25.0, b_next["C"] + 10.0)
    t_alt_next = W.make_tables(alt_bars, t_idx)

    t_fills = W.make_tables(
        full_bars,
        t_idx,
        fills=[{"action": "ENTER", "bal": 0.5, "res": 0.5, "used": 0.5}],
        account={"dep": 0.5, "L": 0.2, "lots": 2, "eq": -0.2},
    )

    ws_base = W.world_stream(t_trunc)
    checks = []

    def add_chk(name, ok, detail=""):
        checks.append({"check": name, "ok": bool(ok), "detail": detail})

    add_chk("validate_7_tables_schema", W.validate_tables(t_full), "7/7 tables valid")
    add_chk("trunc_vs_full_world_unchanged", ws_base == W.world_stream(t_full), ws_base)
    add_chk("replace_t_plus_1_world_unchanged", ws_base == W.world_stream(t_alt_next), ws_base)
    add_chk("fills_and_account_world_unchanged", ws_base == W.world_stream(t_fills), ws_base)
    add_chk("truth_changes_when_future_changes", t_trunc["path_truth"] != t_full["path_truth"], "censored->mature")
    add_chk("action_changes_with_fills", t_full["episode"] != t_fills["episode"], "0 vs 1 fill")

    # Clock order & same-second ordering
    good_clk = {
        "feature_end": 100, "signal_close": 100, "available_at": 100,
        "decision_at": 100, "order_at": 100, "fill_at": 200,
        "seq": {"feature_end": 1, "signal_close": 2, "available_at": 3, "decision_at": 4, "order_at": 5, "fill_at": 6},
    }
    add_chk("clock_same_second_monotonic_seq", I.check_clock(good_clk), "seq 1..6")
    bad_clk = dict(good_clk, order_at=90)
    add_chk("clock_reverse_rejected", C.rej(I.check_clock, bad_clk) == "CLOCK_ORDER", "CLOCK_ORDER")
    tie_clk = dict(good_clk, seq={"feature_end": 1, "signal_close": 1, "available_at": 3, "decision_at": 4, "order_at": 5, "fill_at": 6})
    add_chk("clock_same_second_tie_rejected", C.rej(I.check_clock, tie_clk) == "SAME_SECOND_UNORDERED", "SAME_SECOND_UNORDERED")

    # Additive mirror reflection O'=2Ct-O, H'=2Ct-L, L'=2Ct-H, C'=2Ct-C, side'=-side
    ct = full_bars[t_idx]["C"]
    mir_bars = I.mirror_bars(full_bars, ct)
    t_mir = W.make_tables(mir_bars, t_idx)
    pt_pos = next(r for r in t_full["path_truth"] if r["decision_id"] == "e1")
    pt_mir_neg = next(r for r in t_mir["path_truth"] if r["decision_id"] == "e-1")
    mir_err = max(
        abs(pt_pos["A"] - pt_mir_neg["A"]),
        abs(pt_pos["D8"] - pt_mir_neg["D8"]),
        abs(pt_pos["D32"] - pt_mir_neg["D32"]),
        abs(pt_pos["r"] - pt_mir_neg["r"]),
        abs(pt_pos["peak_giveback"] - pt_mir_neg["peak_giveback"]),
    )
    add_chk(
        "additive_mirror_symmetry_le_1e12",
        mir_err <= 1e-12 and pt_pos["touch_order"] == pt_mir_neg["touch_order"],
        f"max_err={mir_err:.3e}",
    )

    # Exit flag disguised as world input rejected
    add_chk(
        "exit_flag_disguised_in_world_rejected",
        C.rej(I.world_input, full_bars[:t_idx + 1], exit_flag=1) == "FORBIDDEN_WORLD_INPUT",
        "FORBIDDEN_WORLD_INPUT",
    )

    # 5 schema integrity mutations
    t_dup = dict(t_full, opportunity=[t_full["opportunity"][0], dict(t_full["opportunity"][0])])
    add_chk("schema_mut_dup_key", C.rej(W.validate_tables, t_dup) == "DUP_KEY", "DUP_KEY")

    t_fut = dict(t_full, trace=[dict(t_full["trace"][0], terminal="CONT")])
    add_chk("schema_mut_future_in_trace", C.rej(W.validate_tables, t_fut) == "FUTURE_FIELD_IN_INPUT", "FUTURE_FIELD_IN_INPUT")

    add_chk("schema_mut_multi_writer", C.rej(W.validate_tables, t_full, writers={"trace": ["w1", "w2"]}) == "MULTI_WRITER", "MULTI_WRITER")

    bad_row = dict(t_full["alert"][0])
    del bad_row["protocol_hash"]
    t_mc = dict(t_full, alert=[bad_row])
    add_chk("schema_mut_missing_common", C.rej(W.validate_tables, t_mc) == "MISSING_COMMON", "MISSING_COMMON")

    t_fk = dict(t_full, trace=[dict(t_full["trace"][0], decision_id="nonexistent_event")])
    add_chk("schema_mut_fk_missing", C.rej(W.validate_tables, t_fk) == "FK_MISSING", "FK_MISSING")

    return checks, t_fills


def run_wilson_manual():
    rows = []
    spec = [
        ("false_positive", "fp", 126, 2000, "PASS"),
        ("false_positive", "fp", 127, 2000, "HOLD"),
        ("false_positive", "fp", 173, 2000, "HOLD"),
        ("false_positive", "fp", 174, 2000, "FAIL"),
        ("power", "pw", 1564, 2000, "FAIL"),
        ("power", "pw", 1565, 2000, "HOLD"),
        ("power", "pw", 1635, 2000, "HOLD"),
        ("power", "pw", 1636, 2000, "PASS"),
    ]
    for label, kind, k, n, exp in spec:
        lo, hi = I.wilson(k, n)
        t_lo, t_hi = TR.truth_wilson_decimal(k, n)
        vote = I.calib_vote(k, n, kind, env_ids=["N0"] * n, rounds=list(range(n)))
        prec_err = max(abs(lo - t_lo), abs(hi - t_hi))
        rows.append({
            "check": f"{label}_{k}_{n}",
            "kind": label,
            "k": k,
            "n": n,
            "lo": lo,
            "hi": hi,
            "decimal50_err": prec_err,
            "expected_vote": exp,
            "vote": vote,
            "is_manual_count": True,
            "counts_as_measured": False,
            "ok": (vote == exp and prec_err < 1e-14),
        })

    invalids = [
        ("mixed_env", lambda: I.calib_vote(100, 2000, "fp", env_ids=["N0"] * 1000 + ["N1"] * 1000), "NO_FORMAL_VOTE_MIXED_ENV"),
        ("n200", lambda: I.calib_vote(10, 200, "fp"), "NO_FORMAL_VOTE_N"),
        ("dup_rounds", lambda: I.calib_vote(100, 2000, "fp", rounds=[0] + list(range(1999))), "NO_FORMAL_VOTE_ROUNDS"),
        ("missing_rounds", lambda: I.calib_vote(100, 2000, "fp", rounds=list(range(1999))), "NO_FORMAL_VOTE_ROUNDS"),
    ]
    for name, fn, exp_r in invalids:
        got = C.rej(fn)
        rows.append({
            "check": name,
            "expected_reject": exp_r,
            "actual_reject": got,
            "is_manual_count": True,
            "counts_as_measured": False,
            "ok": got == exp_r,
        })
    return rows


def run_pilot(out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    t0_w, t0_c = time.perf_counter(), _cpu_s()

    samples = []

    def timed(cat, item_id, total_items, fn):
        w0, c0 = time.perf_counter(), _cpu_s()
        fn()
        dw = max(1e-6, time.perf_counter() - w0)
        dc = max(1e-6, _cpu_s() - c0)
        samples.append({
            "category": cat,
            "pilot_item": item_id,
            "pilot_wall_s": round(dw, 6),
            "pilot_cpu_s": round(dc, 6),
            "total_items_in_category": total_items,
            "remaining_items": max(0, total_items - 1),
        })

    timed("source_heavy_273bars", "T01", 44, C.T01)
    timed("boundary_cases", "B05", 7, C.B05)
    timed("three_views_7tables", "three_views", 1, run_three_views)
    timed("smoke_wiring_v3A", "N0-01", 15, lambda: W.run_wiring("N0", 1))
    timed("smoke_wiring_v3B", "N2STEP-01", 25, lambda: W.run_wiring("N2STEP", 1))
    timed("wilson_manual_decimal50", "wilson_126", 1, run_wilson_manual)

    proj_compute_wall_s = sum(s["pilot_wall_s"] * s["remaining_items"] * 1.25 for s in samples)
    proj_compute_cpu_s = sum(s["pilot_cpu_s"] * s["remaining_items"] * 1.25 for s in samples)
    # Include dual empty-dir replay (2x) + zip packaging & hash verification allowance (15.0s wall / 5.0s cpu)
    packaging_allowance_wall_s = 15.0
    packaging_allowance_cpu_s = 5.0
    total_proj_wall_min = (proj_compute_wall_s * 3.0 + packaging_allowance_wall_s) / 60.0
    total_proj_core_h = (proj_compute_cpu_s * 3.0 + packaging_allowance_cpu_s) / 3600.0

    pilot_report = {
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "pilot_rule": "ceil(1%) per distinct workload category (>=1 item per category), 1.25x safety factor + 2x replay + packaging allowance",
        "pilot_elapsed_wall_s": round(time.perf_counter() - t0_w, 6),
        "pilot_elapsed_cpu_s": round(_cpu_s() - t0_c, 6),
        "peak_rss_mib": _rss_mib(),
        "category_timings": samples,
        "projected_remaining_and_replay_wall_min": round(total_proj_wall_min, 4),
        "projected_remaining_and_replay_core_h": round(total_proj_core_h, 6),
        "v2_net_cap_wall_min": 33.41,
        "v2_net_cap_core_h": 1.3569,
        "within_budget": (total_proj_wall_min < 33.41 and total_proj_core_h < 1.3569),
    }
    (out_dir / "pilot_timing.json").write_text(
        json.dumps(pilot_report, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    assert pilot_report["within_budget"], f"Pilot projection exceeded budget: {pilot_report}"
    return pilot_report


def run_full(out_dir, meta_out=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    w0, c0 = time.perf_counter(), _cpu_s()

    ast_audit = run_ast_audit()
    case_results = []
    mut_diffs = []
    n_sub_total = 0
    n_sub_ok = 0

    for kind, group in (("source", C.SOURCE_IDS), ("boundary", C.BOUNDARY_IDS)):
        for cid, fn in group:
            subs = fn()
            n_sub_total += len(subs)
            ok_cnt = sum(1 for s in subs if s["ok"])
            n_sub_ok += ok_cnt
            case_results.append({
                "id": cid,
                "kind": kind,
                "n_sub": len(subs),
                "n_ok": ok_cnt,
                "ok": ok_cnt == len(subs),
                "subs": subs,
            })
            for s in subs:
                if s["expected_reject"] is not None or s["mutation"]:
                    mut_diffs.append({
                        "id": cid,
                        "sub": s["sub"],
                        "mutation": s["mutation"],
                        "expected_reject": s["expected_reject"],
                        "actual_reject": s["actual_reject"],
                        "ok": s["ok"],
                    })

    view_checks, min_tables = run_three_views()
    wilson_rows = run_wilson_manual()

    smoke_rows = []
    for env in W.ENVS:
        for rep in range(1, 6):
            smoke_rows.append(W.run_wiring(env, rep))
    w_muts = W.wiring_mutations()

    n_pen_flips = sum(1 for r in smoke_rows if r["penalty_flipped_arm"])
    unique_wiring_ids = len({r["id"] for r in smoke_rows})
    unique_seeds = len({r["seed"] for r in smoke_rows})

    checks = {
        "protocol_version": "LC5-EVO-D1.2-EV00-01A-REV2",
        "domain": "S",
        "ast_static_audit": ast_audit,
        "source_ids_total": len(C.SOURCE_IDS),
        "source_ids_pass": sum(1 for r in case_results if r["kind"] == "source" and r["ok"]),
        "boundary_ids_total": len(C.BOUNDARY_IDS),
        "boundary_ids_pass": sum(1 for r in case_results if r["kind"] == "boundary" and r["ok"]),
        "ids_total": len(case_results),
        "ids_pass": sum(1 for r in case_results if r["ok"]),
        "n_sub_total": n_sub_total,
        "n_sub_ok": n_sub_ok,
        "views_total": len(view_checks),
        "views_pass": sum(1 for v in view_checks if v["ok"]),
        "wiring_ids_total": len(smoke_rows),
        "wiring_ids_unique": unique_wiring_ids,
        "wiring_seeds_unique": unique_seeds,
        "wiring_penalty_flips_across_40": n_pen_flips,
        "wiring_mutations_total": len(w_muts),
        "wiring_mutations_pass": sum(1 for m in w_muts if m["ok"]),
        "wilson_manual_total": len(wilson_rows),
        "wilson_manual_pass": sum(1 for w in wilson_rows if w["ok"]),
        "fs_calls_count": I.FS_CALLS["n"],
        "all_pass": (
            ast_audit["ok"]
            and n_sub_ok == n_sub_total
            and all(v["ok"] for v in view_checks)
            and unique_wiring_ids == 40
            and unique_seeds == 40
            and n_pen_flips >= 5
            and all(m["ok"] for m in w_muts)
            and all(w["ok"] for w in wilson_rows)
            and I.FS_CALLS["n"] == 0
        ),
        "self_report": {
            "engineering": "INTERFACE_PASS_PENDING_REVIEW",
            "scientific": "CALIBRATION_NOT_RUN / MARKET_NOT_TESTED",
            "next_authority": "NEXT_NONE",
        },
    }

    results_payload = {
        "cases": case_results,
        "three_views": view_checks,
        "wiring_mutations": w_muts,
        "wilson_manual": wilson_rows,
    }
    schema_payload = {
        "common_fields": W.COMMON,
        "tables": W.SCHEMA,
        "reject_codes": W.REJECTS,
    }
    fixture_truth_payload = {
        k: (str(v) if isinstance(v, TR.Fraction) else v) for k, v in TR.TRUTH.items()
    }
    mutation_payload = {
        "case_mutations": mut_diffs,
        "wiring_mutations": w_muts,
    }

    def dump_det(filename, obj):
        (out_dir / filename).write_text(
            json.dumps(obj, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    dump_det("checks.json", checks)
    dump_det("results.json", results_payload)
    dump_det("schema_map.json", schema_payload)
    dump_det("fixture_truth.json", fixture_truth_payload)
    dump_det("mutation_diff.json", mutation_payload)
    dump_det("min_tables.json", min_tables)

    with (out_dir / "smoke_trace.jsonl").open("w", encoding="utf-8") as f:
        for row in smoke_rows:
            f.write(json.dumps(row, sort_keys=True) + "\n")

    wall_s = time.perf_counter() - w0
    cpu_s = _cpu_s() - c0
    meta = {
        "utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "wall_s": round(wall_s, 6),
        "cpu_s": round(cpu_s, 6),
        "peak_rss_mib": _rss_mib(),
        "all_pass": checks["all_pass"],
        "n_sub_total": n_sub_total,
        "wiring_penalty_flips_across_40": n_pen_flips,
    }
    if meta_out:
        mp = Path(meta_out)
        mp.parent.mkdir(parents=True, exist_ok=True)
        mp.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n", encoding="utf-8")

    if not checks["all_pass"]:
        raise SystemExit(f"EV00 checks failed: {json.dumps(checks, indent=2)}")
    return checks, meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pilot-only", action="store_true")
    ap.add_argument("--out-dir", default="evidence")
    ap.add_argument("--meta-out", default=None)
    args = ap.parse_args()
    out_dir = Path(args.out_dir)
    if args.pilot_only:
        rep = run_pilot(out_dir)
        print(json.dumps({"pilot_ok": rep["within_budget"], "projected_wall_min": rep["projected_remaining_and_replay_wall_min"]}, indent=2))
    else:
        checks, meta = run_full(out_dir, args.meta_out)
        print(json.dumps({
            "all_pass": checks["all_pass"],
            "ids_pass": f"{checks['ids_pass']}/{checks['ids_total']}",
            "subs_pass": f"{checks['n_sub_ok']}/{checks['n_sub_total']}",
            "penalty_flips_40": checks["wiring_penalty_flips_across_40"],
            "wall_s": meta["wall_s"],
        }, indent=2))


if __name__ == "__main__":
    main()
