"""Replay entry: python3 src/run_all.py <outdir>   (offline, stdlib only, deterministic)."""
import json, os, sys, time, resource, random, platform
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from ev00 import iface as I, cases as C, wiring as W, truth as TR


def dump(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, indent=1, sort_keys=True, default=str)


def views_checks():
    base = C.warm(300, seed=21)
    t_idx = 260
    fills = [{"action": "open", "bal": 0.0, "res": 0.5, "used": 0.5}]
    t0 = W.make_tables(base, t_idx)
    ws0 = W.world_stream(t0)
    out = []
    def rec(name, exp_same, tbl, exp_rej=None, fn=None):
        if fn is not None:
            got = C.rej(fn)
            out.append({"check": name, "expected_reject": exp_rej, "actual_reject": got, "ok": got == exp_rej}); return
        same = W.world_stream(tbl) == ws0
        out.append({"check": name, "world_stream_same_expected": exp_same, "world_stream_same": same, "ok": same == exp_same})
    W.validate_tables(t0)
    trunc = base[:t_idx + 1] + [dict(b) for b in base[t_idx + 1:]]
    rec("truncate_vs_full_future", True, W.make_tables(base[:t_idx + 1 + 40], t_idx))
    nb = list(base); nb[t_idx + 1] = dict(nb[t_idx + 1], H=nb[t_idx + 1]["H"] + 9, C=nb[t_idx + 1]["C"] + 5, L=nb[t_idx + 1]["L"])
    nb[t_idx + 1]["H"] = max(nb[t_idx + 1]["H"], nb[t_idx + 1]["C"])
    tn = W.make_tables(nb, t_idx); rec("replace_next_bar", True, tn)
    out.append({"check": "replace_next_bar_truth_changes", "ok": tn["path_truth"] != t0["path_truth"]})
    rec("fills_and_account_change", True, W.make_tables(base, t_idx, fills=fills, account={"dep": 0.5, "L": 0.2, "lots": 3, "eq": -0.2}))
    rec("manual_fake_field", False, None, "FORBIDDEN_WORLD_INPUT", lambda: I.world_input(base[:t_idx + 1], manual={"anchor": 1}))
    rec("exit_flag_as_feature", False, None, "FORBIDDEN_WORLD_INPUT", lambda: I.world_input(base[:t_idx + 1], exit_flag=1))
    kids = C.flat(0, 8, period=900)
    p = [I.aggregate(kids[:4], 4), I.aggregate(kids[4:], 4)]
    rec("unclosed_parent", False, None, "UNCLOSED_PARENT", lambda: I.asof_parent(p, kids[5]["close_at"], 1))
    kb = list(base); kb[t_idx - 3] = dict(kb[t_idx - 3], H=kb[t_idx - 3]["H"] + 2)
    rec("known_field_change_anti_constant", False, W.make_tables(kb, t_idx))
    bad = W.make_tables(base, t_idx); bad["trace"][0]["first_s"] = 1
    rec("future_field_into_trace", False, None, "FUTURE_FIELD_IN_INPUT", lambda: W.validate_tables(bad))
    dup = W.make_tables(base, t_idx); dup["opportunity"].append(dict(dup["opportunity"][0]))
    rec("dup_key", False, None, "DUP_KEY", lambda: W.validate_tables(dup))
    rec("multi_writer", False, None, "MULTI_WRITER", lambda: W.validate_tables(t0, writers={"path_truth": ["scorer", "trainer"]}))
    clk = {"feature_end": 10, "signal_close": 10, "available_at": 10, "decision_at": 11, "order_at": 11, "fill_at": 12,
           "seq": {"feature_end": 0, "signal_close": 1, "available_at": 2, "decision_at": 0, "order_at": 1}}
    out.append({"check": "clock_same_second_ordered", "ok": I.check_clock(clk) is True})
    clk2 = dict(clk, seq={})
    rec("clock_same_second_unordered", False, None, "SAME_SECOND_UNORDERED", lambda: I.check_clock(clk2))
    rec("clock_fill_before_order", False, None, "CLOCK_ORDER", lambda: I.check_clock(dict(clk, fill_at=10)))
    # mirror: same group & fold; normalised float error
    pre = base[:t_idx + 1]; ct = pre[-1]["C"]; A = I.atr(pre, 60)
    m = I.mirror_bars(base, ct)
    l1 = I.label_path(base[t_idx + 1:], ct, A, 1); l2 = I.label_path(m[t_idx + 1:], ct, I.atr(m[:t_idx + 1], 60), -1)
    errs = [abs((l1[k] or 0) - (l2[k] or 0)) for k in ("D8", "D32", "r", "peak_giveback")]
    out.append({"check": "mirror_label_equal", "max_err": max(errs), "ok": max(errs) <= 1e-12 and l1["state"] == l2["state"], "A_err": abs(A - I.atr(m[:t_idx + 1], 60))})
    tm = W.make_tables(m, t_idx)
    out.append({"check": "mirror_same_group_fold", "ok": [r["fold"] for r in tm["opportunity"]] == [r["fold"] for r in t0["opportunity"]] and [r["parent_block"] for r in tm["opportunity"]] == [r["parent_block"] for r in t0["opportunity"]]})
    return out, t0


def wilson_manual():
    rows = []
    for k, exp in TR.TRUTH["WILSON_FP"].items():
        lo, hi = I.wilson(k, 2000); nlo, nhi = TR.naive_wilson_bounds(k, 2000)
        rows.append({"kind": "false_positive", "k": k, "n": 2000, "lo": lo, "hi": hi, "indep_lo": nlo, "indep_hi": nhi, "expected": exp, "vote": I.calib_vote(k, 2000, "fp"), "is_manual_count": True, "counts_as_measured": False})
    for k, exp in TR.TRUTH["WILSON_PW"].items():
        lo, hi = I.wilson(k, 2000); nlo, nhi = TR.naive_wilson_bounds(k, 2000)
        rows.append({"kind": "power", "k": k, "n": 2000, "lo": lo, "hi": hi, "indep_lo": nlo, "indep_hi": nhi, "expected": exp, "vote": I.calib_vote(k, 2000, "pw"), "is_manual_count": True, "counts_as_measured": False})
    for r in rows:
        r["ok"] = r["vote"] == r["expected"] and abs(r["lo"] - r["indep_lo"]) < 1e-15 and abs(r["hi"] - r["indep_hi"]) < 1e-15
    neg = [("mixed_env", lambda: I.calib_vote(100, 2000, "fp", env_ids=["N0", "N1"]), "NO_FORMAL_VOTE_MIXED_ENV"),
           ("n200", lambda: I.calib_vote(10, 200, "fp"), "NO_FORMAL_VOTE_N"),
           ("dup_rounds", lambda: I.calib_vote(100, 2000, "fp", rounds=list(range(1999)) + [0]), "NO_FORMAL_VOTE_ROUNDS"),
           ("missing_rounds", lambda: I.calib_vote(100, 2000, "fp", rounds=list(range(1999))), "NO_FORMAL_VOTE_ROUNDS")]
    for name, fn, exp in neg:
        got = C.rej(fn); rows.append({"kind": "no_vote", "case": name, "expected_reject": exp, "actual_reject": got, "ok": got == exp, "is_manual_count": True})
    return rows


def main(out):
    os.makedirs(out, exist_ok=True)
    t_start = time.time()
    results = {"source_ids": {}, "boundary_ids": {}}
    crashes = []
    for group, lst in (("source_ids", C.SOURCE_IDS), ("boundary_ids", C.BOUNDARY_IDS)):
        for cid, fn in lst:
            try:
                rows = fn()
                results[group][cid] = {"subs": rows, "n_sub": len(rows), "ok": all(r["ok"] for r in rows), "replay": f"python3 src/run_all.py OUT  # case {cid}", "science": "NOT_RUN"}
            except Exception as e:
                crashes.append({"id": cid, "error": repr(e)})
                results[group][cid] = {"subs": [], "ok": False, "crash": repr(e)}
    views, t0 = views_checks()
    wiring = [W.run_wiring(e, r) for e in W.ENVS for r in range(1, 6)]
    wm = W.wiring_mutations()
    wil = wilson_manual()
    replay_hash = I.h12([W.run_wiring("N0", 1), W.run_wiring("N0", 1)][0]) == I.h12(W.run_wiring("N0", 1))
    checks = {
        "n_source_ids": len(results["source_ids"]), "n_boundary_ids": len(results["boundary_ids"]),
        "source_pass": sum(v["ok"] for v in results["source_ids"].values()),
        "boundary_pass": sum(v["ok"] for v in results["boundary_ids"].values()),
        "n_sub_total": sum(v.get("n_sub", 0) for g in results.values() for v in g.values()),
        "n_sub_ok": sum(r["ok"] for g in results.values() for v in g.values() for r in v["subs"]),
        "failed_ids": [k for g in results.values() for k, v in g.items() if not v["ok"]],
        "crashes": crashes,
        "views_pass": sum(v["ok"] for v in views), "views_total": len(views),
        "wiring_ids": len(wiring), "wiring_unique": len({w["id"] for w in wiring}), "wiring_seeds_unique": len({w["seed"] for w in wiring}),
        "wiring_mut_pass": sum(m["ok"] for m in wm), "wiring_mut_total": len(wm),
        "wilson_pass": sum(r["ok"] for r in wil), "wilson_total": len(wil),
        "replay_same_seed_identical": replay_hash,
        "fs_calls_from_guard": I.FS_CALLS["n"],
        "P1_nonzero_all": all(w.get("P1_nonzero_injection") for w in wiring if w["env"] == "P1"),
        "P2_never_positive_control": all(w["P2_positive_control"] is False for w in wiring if w["env"] == "P2"),
    }
    checks["all_green"] = (checks["source_pass"] == 44 and checks["boundary_pass"] == 7 and not crashes and
                           checks["views_pass"] == checks["views_total"] and checks["wiring_unique"] == 40 and
                           checks["wiring_mut_pass"] == checks["wiring_mut_total"] and checks["wilson_pass"] == checks["wilson_total"] and
                           replay_hash and checks["fs_calls_from_guard"] == 0 and checks["P1_nonzero_all"] and checks["P2_never_positive_control"])
    checks["self_status"] = "INTERFACE_PASS_PENDING_REVIEW / CALIBRATION_NOT_RUN / NEXT_NONE" if checks["all_green"] else "HOLD_OR_ERROR"
    dump(os.path.join(out, "results.json"), {"cases": results, "views": views, "wilson_manual": wil})
    dump(os.path.join(out, "checks.json"), checks)
    dump(os.path.join(out, "schema_map.json"), {"common_fields": W.COMMON, "tables": W.SCHEMA, "reject_reasons": W.REJECTS,
                                                 "time": "int64 seconds, synthetic clock", "price": "float64", "lots": "int", "side": "+1/-1"})
    dump(os.path.join(out, "fixture_truth.json"), {k: (str(v) if not isinstance(v, (int, float, str, list, dict, tuple, bool)) else v) for k, v in TR.TRUTH.items()})
    dump(os.path.join(out, "mutation_diff.json"), {"case_mutations": [{"id": k, "sub": r["sub"], "mutation": r["mutation"], "expected_reject": r["expected_reject"], "actual_reject": r["actual_reject"], "ok": r["ok"]}
                                                                      for g in results.values() for k, v in g.items() for r in v["subs"] if r["expected_reject"]],
                                                   "view_mutations": [v for v in views if "expected_reject" in v or "world_stream_same_expected" in v],
                                                   "wiring_mutations": wm})
    with open(os.path.join(out, "smoke_trace.jsonl"), "w") as f:
        for w in wiring:
            f.write(json.dumps(w, sort_keys=True) + "\n")
    dump(os.path.join(out, "min_tables.json"), t0)
    ru = resource.getrusage(resource.RUSAGE_SELF)
    dump(os.path.join(out, "run_meta.json"), {"wall_s": round(time.time() - t_start, 3), "cpu_user_s": ru.ru_utime, "cpu_sys_s": ru.ru_stime, "maxrss_bytes": ru.ru_maxrss,
                                              "python": platform.python_version(), "deps": "stdlib only", "nondeterministic_fields": ["wall_s", "cpu_user_s", "cpu_sys_s", "maxrss_bytes"]})
    print(json.dumps(checks, indent=1))
    return 0 if checks["all_green"] else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else "out"))
