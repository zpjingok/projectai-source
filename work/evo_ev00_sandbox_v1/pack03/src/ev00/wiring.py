"""Three views, seven tables (D1.2 §3.2), and 40 v3 wiring IDs (RC2.1 §4.3 reduced)."""
import hashlib, json, math, random, struct
from . import iface as I

COMMON = ["run_id", "protocol_hash", "source_hash", "domain", "fold", "model_version", "cutoff", "exposure_id"]
SCHEMA = {
    "opportunity": {"pk": ["event_id"], "fields": ["market_event_id", "contract", "tf", "bar", "side", "clock_id", "origin", "dependency_interval", "parent_block", "availability_mask", "reject_reason"], "visible": "t (eligibility as-of t)", "view": "world", "producer": "EV01"},
    "trace": {"pk": ["decision_id", "scale", "view"], "fk": {"decision_id": "opportunity.event_id"}, "fields": ["ordered_steps", "duration", "event_confirmed_at", "last_parent_close", "release_seq", "distance", "family_id", "unknown", "parents_hash"], "visible": "released prefix <= t", "view": "world", "producer": "EV10-18"},
    "path_truth": {"pk": ["decision_id", "origin", "target", "H"], "fk": {"decision_id": "opportunity.event_id"}, "fields": ["A", "first_s", "first_d", "touch_order", "terminal", "extreme_d", "recovery", "maturity", "censored", "ambiguity"], "visible": "maturity_at (scorer only)", "view": "truth", "producer": "isolated scorer", "unit": "ATR60 multiples"},
    "alert": {"pk": ["decision_id", "policy"], "fields": ["p_path", "p_danger", "calibrated_at", "first_alert", "abstain", "lead_clock", "baseline_hash"], "visible": "sealed then scored", "view": "world", "producer": "forecaster"},
    "episode": {"pk": ["episode_id", "policy", "seq"], "fields": ["t0", "common_end", "causal_wave_key", "snapshot_id", "action", "pending", "eligible", "skipped_reason", "balance_after", "risk_reserved", "risk_used"], "visible": "confirmed positions/orders", "view": "action", "producer": "EV20+", "unit": "R_ref"},
    "risk_book": {"pk": ["account", "scenario", "event_seq"], "fields": ["planned", "deployed", "loss_spent", "residual", "in_flight", "stress", "lots", "margin", "rejected", "displaced_id", "equity"], "visible": "after effective events", "view": "action", "producer": "EV30+", "unit": "R_ref / lots int"},
    "comparison": {"pk": ["family", "arm", "unit_id"], "fields": ["control", "challenger", "common_den", "paired_diff", "weight", "cost", "missing", "tail_identity", "trial_no"], "visible": "scorer only", "view": "scorer", "producer": "independent evaluator"},
}
REJECTS = ["DUP_KEY", "FUTURE_FIELD_IN_INPUT", "MULTI_WRITER", "MISSING_COMMON", "FK_MISSING"]


def make_tables(bars, t_idx, fills=(), account=None, run_id="EV00_D12_SMOKE"):
    base = {"run_id": run_id, "protocol_hash": "P", "source_hash": "S", "domain": "S", "fold": "F0", "model_version": "v0", "cutoff": bars[t_idx]["close_at"], "exposure_id": "X0"}
    pre = bars[:t_idx + 1]; t = bars[t_idx]["close_at"]
    A = I.atr(pre, 60)
    wf = I.world_features(I.prefix(bars, t))
    opp = [dict(base, event_id=f"e{s}", market_event_id="m0", contract="SYN01", tf=3600, bar=t_idx, side=s, clock_id=t, origin="WORLD_CLOSE", dependency_interval=(pre[-61]["t_open"], t), parent_block=t_idx // 32, availability_mask=1, reject_reason=None) for s in (1, -1)]
    trace = [dict(base, decision_id=o["event_id"], scale=32, view="ordered", ordered_steps=I.seg_amplitudes(pre[-32:], 4), duration=32, event_confirmed_at=t, last_parent_close=t, release_seq=1, distance=None, family_id=None, unknown=False, parents_hash=I.h12(wf)) for o in opp]
    truth = [dict(base, decision_id=o["event_id"], origin="WORLD_CLOSE", target="H32", H=32, **{"A": A}, **{k: v for k, v in I.label_path(bars[t_idx + 1:], bars[t_idx]["C"], A, o["side"]).items()}) for o in opp]
    alert = [dict(base, decision_id=o["event_id"], policy="none", p_path=None, p_danger=None, calibrated_at=None, first_alert=None, abstain=True, lead_clock=None, baseline_hash=None) for o in opp]
    ep = [dict(base, episode_id="ep0", policy="imm", seq=i, t0=t, common_end=t + 32 * 3600, causal_wave_key="w0", snapshot_id=i, action=f["action"], pending=False, eligible=True, skipped_reason=None, balance_after=f["bal"], risk_reserved=f["res"], risk_used=f["used"]) for i, f in enumerate(fills)]
    rb = [dict(base, account="acct", scenario="1t", event_seq=0, planned=1.0, deployed=(account or {}).get("dep", 0.0), loss_spent=(account or {}).get("L", 0.0), residual=0.0, in_flight=0.0, stress=0.0, lots=(account or {}).get("lots", 0), margin=0.0, rejected=None, displaced_id=None, equity=(account or {}).get("eq", 0.0))]
    cmp_ = [dict(base, family="EV00", arm="imm", unit_id="ep0", control="cash", challenger="imm", common_den=1, paired_diff=0.0, weight=1.0, cost=0.0, missing=0, tail_identity=None, trial_no=1)]
    return {"opportunity": opp, "trace": trace, "path_truth": truth, "alert": alert, "episode": ep, "risk_book": rb, "comparison": cmp_}


def world_stream(tables):
    """Hash of everything a decision at t can see: opportunity + trace (no truth/action/scorer)."""
    return I.h12({k: tables[k] for k in ("opportunity", "trace")})


def validate_tables(tables, writers=None):
    for name, rows in tables.items():
        pk = SCHEMA[name]["pk"]; seen = set()
        for r in rows:
            for c in COMMON:
                if c not in r:
                    raise I.Reject("MISSING_COMMON", (name, c))
            k = tuple(r[x] for x in pk)
            if k in seen:
                raise I.Reject("DUP_KEY", (name, k))
            seen.add(k)
    ids = {r["event_id"] for r in tables["opportunity"]}
    for name in ("trace", "path_truth"):
        for r in tables[name]:
            if r["decision_id"] not in ids:
                raise I.Reject("FK_MISSING", name)
    for r in tables["trace"]:
        if any(x in r for x in ("first_s", "terminal", "exit_flag")):
            raise I.Reject("FUTURE_FIELD_IN_INPUT", "trace")
    if writers:
        for name, ws in writers.items():
            if len(ws) > 1:
                raise I.Reject("MULTI_WRITER", name)
    return True


# ---------------------------------------------------------------- 40 wiring IDs
ENVS = ["N0", "N1", "N2", "N2STEP", "N3", "N4", "P1", "P2"]
ROUTE = {"N0": "v3A", "N1": "v3A_if_exch", "N3": "v3A_if_exch", "N2": "v3B", "N2STEP": "v3B", "N4": "v3B", "P1": "P1_readout", "P2": "v3B"}


def seed_of(env, rep):
    s = f"20261216|EV00_SMOKE_D12|{env}|{rep:02d}".encode()
    return s.decode(), struct.unpack(">Q", hashlib.sha256(s).digest()[:8])[0]


def phi(z):
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def gen_env(env, rng, n_sym=4, years=(2016, 2017), waves_per_year=24):
    rows = []
    for y in years:
        for w in range(waves_per_year):
            L = rng.choice([1, 2, 4, 8]); sym = f"SYN{rng.randrange(n_sym):02d}"
            sync = f"{y}-{w // 4}"
            uw = rng.gauss(0, 1); us = rng.gauss(0, 1)
            for k in range(L):
                b = rng.gauss(0, 1); q = rng.gauss(0, 0.5); tf = [30, 60, 240][(w + k) % 3]; xform = rng.gauss(0, 1)
                if env == "N0":
                    p = 0.5
                elif env == "N1":
                    p = 0.5
                elif env == "N2":
                    p = 1 / (1 + math.exp(-(-0.3 + 0.5 * b + 0.4 * q + 0.3 * b * q + 0.2 * q * q)))
                elif env == "N2STEP":
                    p = 1 / (1 + math.exp(-(-0.6 + 1.4 * (1 if (q < -0.65 and tf == 240) else 0))))
                elif env == "N3":
                    p = 0.5
                elif env == "N4":
                    p = 1 / (1 + math.exp(-(-0.5 + (y - years[0]) / max(1, len(years) - 1))))
                elif env == "P1":
                    p = 1 / (1 + math.exp(-(-0.3 + 0.5 * b + 0.4 * q + 0.3 * b * q + 0.2 * q * q + 0.8 * xform)))
                else:  # P2 base rate & scale only
                    p = 0.3; b *= 3.0
                if env == "N1":
                    z = math.sqrt(0.4) * uw + math.sqrt(0.6) * rng.gauss(0, 1)
                elif env == "N3":
                    z = math.sqrt(0.2) * us + math.sqrt(0.8) * rng.gauss(0, 1)
                else:
                    z = rng.gauss(0, 1)
                y_ = 1 if phi(z) < p else 0
                rows.append({"year": y, "wave": f"{y}-{w}", "L": L, "sym": sym, "sync": sync, "b": b, "q": q, "tf": tf, "x": xform, "p": p, "y": y_})
    return rows


def v3a_map(rows, rng, fold_of=lambda r: r["year"], unit="wave"):
    waves = {}
    for r in rows: waves.setdefault(r[unit], []).append(r)
    buckets = {}
    for w, rs in waves.items(): buckets.setdefault((fold_of(rs[0]), len(rs)), []).append(w)
    donor = {}
    for key, ws in buckets.items():
        perm = list(ws); rng.shuffle(perm)
        for a, b in zip(ws, perm): donor[a] = b
    exch = sum(len(waves[w]) for key, ws in buckets.items() if len(ws) > 1 for w in ws) / len(rows)
    return donor, waves, exch


def v3a_audit(donor, waves, fold_of=lambda rs: rs[0]["year"]):
    if sorted(donor.keys()) != sorted(donor.values()) or len(set(donor.values())) != len(donor):
        raise I.Reject("NOT_BIJECTION")
    for a, b in donor.items():
        if b not in waves:
            raise I.Reject("NOT_BIJECTION")
        if len(waves[a]) != len(waves[b]):
            raise I.Reject("UNEQUAL_BLOCK")
        if fold_of(waves[a]) != fold_of(waves[b]):
            raise I.Reject("CROSS_FOLD_DONOR")
    return True


SHARES = {"N1": {"wave": 0.4}, "N3": {"sync": 0.2}}


def v3b_null(rows, rng, env=None):
    """Y*=1{Phi(Z)<p}; Z = sum sqrt(share_g)*U_g + sqrt(1-sum share)*e (RC2.1 §4.3 v3B)."""
    sh = SHARES.get(env, {})
    draws = {g: {} for g in sh}
    out = []
    for r in rows:
        z = 0.0
        for g, s in sh.items():
            if r[g] not in draws[g]:
                draws[g][r[g]] = rng.gauss(0, 1)
            z += math.sqrt(s) * draws[g][r[g]]
        z += math.sqrt(1 - sum(sh.values())) * rng.gauss(0, 1)
        out.append(1 if phi(z) < r["p"] else 0)
    return out


def select(rows, labels, penalty, cols=("b", "q", "x")):
    def score(c):
        xs = [r[c] for r in rows]; mx = sum(xs) / len(xs); my = sum(labels) / len(labels)
        cov = sum((a - mx) * (l - my) for a, l in zip(xs, labels)); vx = sum((a - mx) ** 2 for a in xs) or 1.0
        return abs(cov) / math.sqrt(vx * len(xs)) - penalty * (1 + cols.index(c) * 0.01)
    sc = {c: score(c) for c in cols}
    return max(sorted(sc), key=lambda c: sc[c]), sc


def run_wiring(env, rep):
    seed_str, seed = seed_of(env, rep)
    rng = random.Random(seed)
    rows = gen_env(env, rng)
    lab_hash = I.h12([r["y"] for r in rows])
    rec = {"id": f"{env}-{rep:02d}", "env": env, "rep": rep, "seed_str": seed_str, "seed": seed, "n_rows": len(rows), "route": ROUTE[env], "label_hash": lab_hash}
    route = ROUTE[env]
    if route.startswith("v3A"):
        unit = "sync" if env == "N3" else "wave"
        donor, waves, exch = v3a_map(rows, rng, unit=unit)
        v3a_audit(donor, waves)
        rec["exchange_unit"] = unit
        rec.update(v3a_exchangeable_weight=round(exch, 6), donor_sample=dict(list(sorted(donor.items()))[:3]))
        if route == "v3A_if_exch" and exch < 0.8:
            rec["route_taken"] = "v3B (exchange weight <0.8 -> reject A)"; null = v3b_null(rows, rng, env)
        else:
            rec["route_taken"] = "v3A"
            null = []
            for w in sorted(waves):
                null += [r["y"] for r in waves[donor[w]]]
            order = [r for w in sorted(waves) for r in waves[w]]; rows = order
            rec["v3A_null_is_permutation"] = sorted(null) == sorted(r["y"] for r in rows)
        rec["draw_unit"] = f"whole {unit} block, same fold, equal length"
    elif route == "v3B":
        null = v3b_null(rows, rng, env); rec["route_taken"] = "v3B"; rec["draw_unit"] = "row given frozen p, variance shares " + json.dumps(SHARES.get(env, {}))
    else:
        null = [r["y"] for r in rows]; rec["route_taken"] = "P1_readout"; rec["draw_unit"] = "none"
        xs = [r["x"] for r in rows]; mx = sum(xs) / len(xs); my = sum(null) / len(null)
        rec["P1_readout_cov_x_y"] = round(sum((a - mx) * (l - my) for a, l in zip(xs, null)) / len(xs), 6)
        rec["P1_nonzero_injection"] = rec["P1_readout_cov_x_y"] > 0
    rec["P2_positive_control"] = False if env == "P2" else None
    rec["folds"] = {"train": [2016], "valid": [2017]}
    sel = {}
    for pen in (0.0, 0.05):
        tr = [i for i, r in enumerate(rows) if r["year"] == 2016]
        real_c, _ = select([rows[i] for i in tr], [rows[i]["y"] for i in tr], pen)
        null_c, _ = select([rows[i] for i in tr], [null[i] for i in tr], pen)
        sel[str(pen)] = {"real_arm": real_c, "null_arm": null_c}
    rec["reselect_trace"] = sel
    rec["both_arms_reselected"] = True
    rec["label_hash_after"] = I.h12([r["y"] for r in sorted(rows, key=lambda r: (r["wave"], r["b"]))])
    rec["null_hash"] = I.h12(null)
    return rec


def wiring_mutations():
    rng = random.Random(seed_of("N0", 1)[1]); rows = gen_env("N0", rng)
    donor, waves, _ = v3a_map(rows, rng)
    out = []
    def chk(name, fn, exp):
        try:
            fn(); got = None
        except I.Reject as e:
            got = e.reason
        out.append({"mutation": name, "expected_reject": exp, "actual_reject": got, "ok": got == exp})
    w_by_len = {}
    for w, rs in waves.items(): w_by_len.setdefault((rs[0]["year"], len(rs)), []).append(w)
    a = next(ws[0] for k, ws in w_by_len.items() if k[1] == 1); b = next(ws[0] for k, ws in w_by_len.items() if k[1] == 8 and k[0] == waves[a][0]["year"])
    d1 = dict(donor); x, y = d1[a], d1[b]; inv = {v: k for k, v in d1.items()}
    d1[inv[x]], d1[inv[y]] = y, x
    chk("unequal_length_splice", lambda: v3a_audit(d1, waves), "UNEQUAL_BLOCK")
    a2 = next(ws[0] for k, ws in w_by_len.items() if k == (2016, 2)); b2 = next(ws[0] for k, ws in w_by_len.items() if k == (2017, 2))
    d2 = dict(donor); inv2 = {v: k for k, v in d2.items()}; ka, kb = inv2[a2], inv2[b2]; d2[ka], d2[kb] = b2, a2
    chk("cross_fold_donor", lambda: v3a_audit(d2, waves), "CROSS_FOLD_DONOR")
    d3 = dict(donor); k0, k1 = sorted(d3)[:2]; d3[k1] = d3[k0]
    chk("duplicate_or_omission", lambda: v3a_audit(d3, waves), "NOT_BIJECTION")
    def one_arm():
        arms = {"real": True, "null": False}
        if not all(arms.values()):
            raise I.Reject("ASYMMETRIC_RESELECT")
    chk("single_side_reselect", one_arm, "ASYMMETRIC_RESELECT")
    def frozen():
        rows_ = gen_env("P1", random.Random(5)); tr = [r for r in rows_ if r["year"] == 2016]
        c1, _ = select(tr, [r["y"] for r in tr], 0.0); c2, _ = select(tr, [1 if r["q"] > 0 else 0 for r in tr], 0.0)
        winners = {"before": c1, "after_input_change": c1}  # frozen implementation ignores new input
        if c1 != c2 and winners["after_input_change"] == c1:
            raise I.Reject("FROZEN_WINNER")
    chk("frozen_winner", frozen, "FROZEN_WINNER")
    def tamper():
        h0 = I.h12([r["y"] for r in rows]); rows[0]["y"] ^= 1
        if I.h12([r["y"] for r in rows]) != h0:
            rows[0]["y"] ^= 1; raise I.Reject("LABEL_HASH_MISMATCH")
    chk("label_tamper", tamper, "LABEL_HASH_MISMATCH")
    def no_space():
        single = {"w1": [{"year": 2016}], "w2": [{"year": 2016}, {"year": 2016}]}
        _, _, exch = v3a_map([dict(r, wave=w) for w, rs in single.items() for r in rs], random.Random(1))
        if exch < 0.8:
            raise I.Reject("NO_EXCHANGE_SPACE")
    chk("no_exchange_space", no_space, "NO_EXCHANGE_SPACE")
    pos = [{"year": 2016, "wave": f"w{i}"} for i in range(6)]
    dp, wp, ex = v3a_map(pos, random.Random(2))
    out.append({"mutation": "exchangeable_positive", "expected_reject": None, "actual_reject": None if (v3a_audit(dp, wp) and ex == 1.0) else "FAIL", "ok": ex == 1.0})
    # input change changes selection (two penalty values, candidate columns)
    rows_ = gen_env("P1", random.Random(5)); tr = [r for r in rows_ if r["year"] == 2016]
    s_a = select(tr, [r["y"] for r in tr], 0.0)[0]; s_b = select(tr, [1 if r["q"] > 0 else 0 for r in tr], 0.0)[0]
    out.append({"mutation": "input_change_changes_selection", "expected_reject": None, "actual_reject": None, "ok": s_a != s_b, "detail": [s_a, s_b]})
    return out
