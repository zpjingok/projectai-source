"""Step B unit & integration tests for D13-MT1-EXT-V3-02 (V2.3):
  - V2.2 core math conservation (MA11 closed-form variances, R1 latch, B_cruise 8-state FSM, R3 rail geometry).
  - Zero-redundancy single-side HTFAnchorCache roundtrip & forbidden c_roll11 rejection (G-B2).
  - Universal multi-level pyramid dynamic causal bridge eval_dynamic_htf_bridge on live SHFE.ru2005:
      10m -> (30m, 120m, 1d) and 5m -> (15m, 60m, 240m), plus exact same-ts idempotence at 10:45 / 11:15 / 15:00,
      future tamper 0.0 diff, bilateral mirror 0.0 diff, and strict rejection of downward/same-TF bridges (G-B3).
  - Pure single-TF 192-column routing lock (bar_minutes / bar_fill_ratio V8_AUDIT_ONLY, 0 fixed-pair cols)
    & 7/7 in-memory adversarial tamper probes including Probe 7 (G-B4).
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent.parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from work.evo_d13_mt1_ext_v3_r2.src.binding_mt1_v3 import (
    CARD_ROOT,
    MA_PERIODS_11,
    PRE20_CUTOFF_TS,
    UPSTREAM_READONLY_SHA256,
    VERSION,
    WORK_ORDER_ID,
    RuntimeInputFirewall,
)
from work.evo_d13_mt1_ext_v3_r2.src.contracts_mt1_v3 import (
    IDENTITY_AUDIT_BASE_NAMES,
    MAIN_LEDGER_EXPECTED_BYTES,
    MAIN_LEDGER_EXPECTED_LINES,
    MAIN_LEDGER_EXPECTED_SHA256,
    build_artifacts_schema_contract,
    build_discovery_interface_contract,
    build_feature_column_specs,
    compute_card_protocol_hash,
    is_forbidden_fixed_tf_pair_col,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_conduction_rail_kernel import (
    ALL_MA_PAIRS_55,
    RailQuantileConfig,
    compute_pair55_conduction,
    compute_rail_geometry,
    compute_w_coil_tilde,
    enumerate_coherent_ma_tuples,
)
from work.evo_d13_mt1_ext_v3_r2.src.ext_v3_ma11_kernel import (
    compute_ma11_bilateral_kernel,
    phi_spread_var,
    psi_close_var,
    psi_plus_act_var,
    upsilon_tailwind_var,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_htf_bridge import (
    HTF_ANCHOR_CACHE_TFS_11,
    HTF_ANCHOR_REQUIRED_KEYS,
    build_htf_anchor_cache_from_streams,
    build_htf_causal_bridge,
    eval_dynamic_htf_bridge,
    load_htf_anchor_cache,
    save_htf_anchor_cache,
)
from work.evo_d13_mt1_ext_v3_r2.src.mt1_stream_loader import (
    build_obs_block_stream,
    load_tq_contract_stream,
)
from work.evo_d13_mt1_ext_v3_r2.src.run_stage import (
    STEP_A_FROZEN_SHA256,
    _invert_stream_prices,
)
from work.evo_d13_mt1_ext_v3_r2.verify import (
    _run_behavioral_bcruise_probe,
    _run_behavioral_running_htf_probe,
    run_seven_in_memory_tamper_tests,
    validate_bundle_in_memory,
)


def test_1_v2_2_core_math_conservation() -> None:
    # Exact closed-form variance polynomials vs discrete weight sum of squares
    for p in MA_PERIODS_11:
        w_psi = np.array([(p - k) / float(p) for k in range(1, p)], dtype=np.float64)
        assert abs(psi_close_var(p) - float(np.sum(w_psi * w_psi))) <= 1e-11
        w_psip = np.array([1.0] + [(p - k) / float(p) for k in range(1, p)], dtype=np.float64)
        assert abs(psi_plus_act_var(p) - float(np.sum(w_psip * w_psip))) <= 1e-11
        m = min(3, p - 1)
        w_up = np.array([min(k, m) / float(m) for k in range(1, p)], dtype=np.float64)
        assert abs(upsilon_tailwind_var(p, m) - float(np.sum(w_up * w_up))) <= 1e-11
    for a, b in ((5, 10), (10, 20), (50, 60), (120, 168), (300, 600)):
        w_phi = np.array(
            [((b - k) / float(b)) - ((a - k) / float(a) if k < a else 0.0) for k in range(1, b)],
            dtype=np.float64,
        )
        assert abs(phi_spread_var(a, b) - float(np.sum(w_phi * w_phi))) <= 1e-11

    # Linear trend z_curv == 0.0 + 192 coherent tuples + exact bilateral mirror symmetry
    n = 300
    ots = np.array([1546819200 + i * 1800 for i in range(n)], dtype=np.int64)
    lin_c = np.array([1000.0 + 1.5 * i for i in range(n)], dtype=np.float64)
    st = build_obs_block_stream(
        symbol="SYN.LIN",
        timeframe="30m",
        market_profile="CRYPTO_24X7",
        tick_size=0.01,
        open_ts=ots,
        close_ts=ots + 1800,
        contract_id=["SYN.L1"] * n,
        open_prices=lin_c - 0.2,
        high_prices=lin_c + (1.0 + 0.5 * (np.arange(n) % 5)),
        low_prices=lin_c - (1.0 + 0.5 * (np.arange(n) % 5)),
        close_prices=lin_c,
        cutoff_mode="reject",
    )
    ma = compute_ma11_bilateral_kernel(st, periods=(3, 5, 10, 20, 60))
    for p in (3, 5, 10, 20, 60):
        rm = ma.long.ready_curv[p]
        assert np.any(rm)
        assert float(np.max(np.abs(ma.long.z_curv[p][rm]))) <= 1e-12

    assert len(enumerate_coherent_ma_tuples()) == 192
    assert (50, 60) in enumerate_coherent_ma_tuples()

    # Exact rho_adv == 1 - dist_adv_b / G identity and mirror check on real SHFE.ru2005 30m
    st_ru = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "30m", repo_root=REPO_ROOT)
    st_ru_inv = _invert_stream_prices(st_ru)
    ma_ru = compute_ma11_bilateral_kernel(st_ru)
    ma_inv = compute_ma11_bilateral_kernel(st_ru_inv)
    cfg = RailQuantileConfig(c_open=0.20, beta=0.10, z_hover_max=0.35, z_max=2.50)
    rg_l = compute_rail_geometry(st_ru, ma_ru.long, (10, 20), cfg)
    rg_s_inv = compute_rail_geometry(st_ru_inv, ma_inv.short, (10, 20), cfg)
    om = rg_l.rail_open
    assert np.any(om)
    rho_alt = 1.0 - ma_ru.long.dist_adv[20][om] / rg_l.gap_g[om]
    assert float(np.max(np.abs(rg_l.rho_adv[om] - rho_alt))) <= 1e-12
    assert np.array_equal(rg_l.rail_touch_valid, rg_s_inv.rail_touch_valid)
    assert float(np.max(np.abs(rg_l.rho_adv[om] - rg_s_inv.rho_adv[om]))) == 0.0
    wc_orig = compute_w_coil_tilde(st_ru, (5, 10, 20))
    wc_inv = compute_w_coil_tilde(st_ru_inv, (5, 10, 20))
    fm = np.isfinite(wc_orig)
    assert float(np.max(np.abs(wc_orig[fm] - wc_inv[fm]))) == 0.0


def test_2_zero_redundancy_anchor_cache_and_c_roll11_rejection(tmp_path: Path) -> None:
    st_10m = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "10m", repo_root=REPO_ROOT)
    st_30m = load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", "30m", repo_root=REPO_ROOT)

    anc = build_htf_anchor_cache_from_streams("30m", [st_30m])
    npz_fp = tmp_path / "htf_anchor_cache.npz"
    n_bytes = save_htf_anchor_cache(anc, npz_fp)
    assert n_bytes > 0

    with np.load(npz_fp, allow_pickle=False) as d:
        keys = set(d.files)
        assert set(HTF_ANCHOR_REQUIRED_KEYS).issubset(keys)
        assert not any("c_roll" in k.lower() for k in keys)

    loaded = load_htf_anchor_cache(npz_fp)
    br_direct = build_htf_causal_bridge(st_10m, st_30m, periods=(5, 20))
    br_cache = eval_dynamic_htf_bridge(st_10m, [loaded], periods=(5, 20)).level("30m")

    for p in (5, 20):
        rm = br_direct.running_ready[p]
        assert np.array_equal(rm, br_cache.running_ready[p])
        assert float(np.max(np.abs(br_direct.sma_run_int[p][rm] - br_cache.sma_run_int[p][rm]))) == 0.0
        assert float(np.max(np.abs(br_direct.vel_run[p][rm] - br_cache.vel_run[p][rm]))) == 0.0

    # Forbidden redundant c_roll11 matrix MUST be rejected by load_htf_anchor_cache
    bad_fp = tmp_path / "bad_c_roll.npz"
    np.savez_compressed(
        bad_fp,
        timeframe=np.array("30m"),
        periods=np.asarray(MA_PERIODS_11, dtype=np.int32),
        contract_vocab=np.asarray(anc.contract_vocab, dtype=str),
        contract_code=anc.contract_code,
        close_ts=anc.close_ts,
        obs_block_id=anc.obs_block_id,
        streak_valid=anc.streak_valid,
        close_int=anc.close_int,
        safe_atr60_int=anc.safe_atr60_int,
        sma11_int=anc.sma11_int,
        c_roll11_int=np.zeros((anc.n_bars, 11), dtype=np.int64),
    )
    with pytest.raises(ValueError, match="FORBIDDEN_REDUNDANT_C_ROLL_MATRIX"):
        load_htf_anchor_cache(bad_fp)


def test_3_gb3_dynamic_multi_level_pyramid_live_shfe_ru2005() -> None:
    fw = RuntimeInputFirewall(card_root=CARD_ROOT, repo_root=REPO_ROOT)
    with fw.active_scope(stage="TEST_GB3"):
        streams = {
            tf: load_tq_contract_stream("SHFE.ru", "SHFE.ru2005", tf, repo_root=REPO_ROOT, firewall=fw)
            for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d")
        }

    # Pyramid A: 10m -> (30m, 120m, 1d)
    pyr_a = eval_dynamic_htf_bridge(
        streams["10m"],
        [streams["30m"], streams["120m"], streams["1d"]],
        periods=(5, 10, 20),
    )
    assert pyr_a.htf_timeframes == ("30m", "120m", "1d")

    # Pyramid B: 5m -> (15m, 60m, 240m)
    pyr_b = eval_dynamic_htf_bridge(
        streams["5m"],
        [streams["15m"], streams["60m"], streams["240m"]],
        periods=(5, 10, 20),
    )
    assert pyr_b.htf_timeframes == ("15m", "60m", "240m")

    # Pyramid C: 15m -> (30m, 60m, 120m, 240m) checking exact session-elapsed close clocks 10:45 & 11:15 & 15:00
    pyr_c = eval_dynamic_htf_bridge(
        streams["15m"],
        [streams["30m"], streams["60m"], streams["120m"], streams["240m"]],
        periods=(5, 20),
    )
    close_hm_15 = (streams["15m"].close_ts % 86400) // 60
    # 10:45 same-ts close for 15m -> 30m
    br_15_30 = pyr_c.level("30m")
    idx_1045 = np.flatnonzero(br_15_30.htf_ready & (close_hm_15 == 10 * 60 + 45))
    assert idx_1045.size > 0
    assert np.all(br_15_30.ltf_close_ts[idx_1045] == br_15_30.confirmed_close_ts[idx_1045])
    assert not np.any(br_15_30.has_running_htf[idx_1045])
    r_1045 = idx_1045[br_15_30.confirmed_ready[5][idx_1045]]
    assert float(np.max(np.abs(br_15_30.sma_run_int[5][r_1045] - br_15_30.confirmed_sma_int[5][r_1045]))) == 0.0

    # 11:15 same-ts close for 15m -> 60m / 120m / 240m (all normal full-night trading days)
    for htf_tf in ("60m", "120m", "240m"):
        br_h = pyr_c.level(htf_tf)
        idx_1115_eq = np.flatnonzero(
            br_h.htf_ready & (close_hm_15 == 11 * 60 + 15) & (br_h.ltf_close_ts == br_h.confirmed_close_ts)
        )
        assert idx_1115_eq.size >= 60
        assert not np.any(br_h.has_running_htf[idx_1115_eq])
        r_1115 = idx_1115_eq[br_h.confirmed_ready[5][idx_1115_eq]]
        if r_1115.size > 0:
            assert float(np.max(np.abs(br_h.sma_run_int[5][r_1115] - br_h.confirmed_sma_int[5][r_1115]))) == 0.0

    # 15:00 same-ts close for 10m -> (30m, 120m, 1d)
    close_hm_10 = (streams["10m"].close_ts % 86400) // 60
    for htf_tf in ("30m", "120m", "1d"):
        br_h = pyr_a.level(htf_tf)
        idx_1500 = np.flatnonzero(br_h.htf_ready & (close_hm_10 == 15 * 60))
        assert idx_1500.size > 0
        assert np.all(br_h.ltf_close_ts[idx_1500] == br_h.confirmed_close_ts[idx_1500])
        assert not np.any(br_h.has_running_htf[idx_1500])

    # Illegal same-TF or downward bridge MUST raise ValueError
    with pytest.raises(ValueError, match="HTF_MUST_BE_STRICTLY_LARGER_THAN_LTF"):
        eval_dynamic_htf_bridge(streams["30m"], [streams["15m"]], periods=(5,))
    with pytest.raises(ValueError, match="HTF_MUST_BE_STRICTLY_LARGER_THAN_LTF"):
        eval_dynamic_htf_bridge(streams["30m"], [streams["30m"]], periods=(5,))


def test_4_gb4_column_routing_and_7_in_memory_tamper_probes() -> None:
    specs = build_feature_column_specs()
    assert len(specs) == 192
    allowed = [s for s in specs if s["prediction_input_allowed"]]
    audit_only = [s for s in specs if not s["prediction_input_allowed"]]
    assert len(allowed) == 149
    assert len(audit_only) == 43

    # Verify zero fixed-TF-pair columns and bar_minutes/bar_fill_ratio strictly V8_AUDIT_ONLY
    spec_by_name = {s["name"]: s for s in specs}
    for name in specs:
        assert not is_forbidden_fixed_tf_pair_col(name["name"])
    for req_audit in ("symbol", "contract_id", "timeframe", "direction", "bar_minutes", "bar_fill_ratio", "ma10_tau_act_obs_idx"):
        assert spec_by_name[req_audit]["view"] == "V8_AUDIT_ONLY"
        assert spec_by_name[req_audit]["prediction_input_allowed"] is False

    # Construct pure in-memory valid bundle to exercise all 7 tamper probes with zero disk side effects
    fake_sha_pub = "a" * 64
    fake_sha_priv = "b" * 64
    fake_sha_anc = "c" * 64
    fake_sha_man = "d" * 64
    col_names = [s["name"] for s in specs]

    part_recs: Dict[str, dict] = {}
    live_private: Dict[str, dict] = {}
    manifest_priv: Dict[str, dict] = {}

    for tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d", "H4", "D1", "2d", "W1"):
        pq_rel = f"private_local/mt1_v3_tables/tf={tf}/ext_v3_features.parquet"
        live_private[pq_rel] = {
            "exists": True,
            "size_bytes": 1000,
            "sha256": fake_sha_priv,
            "kind": "parquet",
            "rows": 200,
            "columns": list(col_names),
            "max_close_ts": PRE20_CUTOFF_TS - 3600,
        }
        manifest_priv[pq_rel] = {"kind": "parquet", "sha256": fake_sha_priv, "size_bytes": 1000}

        ac_rec = None
        if tf in HTF_ANCHOR_CACHE_TFS_11:
            ac_rel = f"private_local/mt1_v3_tables/tf={tf}/htf_anchor_cache.npz"
            ac_rec = {
                "rel_path": ac_rel,
                "bars_single_side": 100,
                "contracts_count": 1,
                "max_close_ts": PRE20_CUTOFF_TS - 3600,
                "size_bytes": 500,
                "sha256": fake_sha_anc,
                "forbid_c_roll11_matrix": True,
            }
            live_private[ac_rel] = {
                "exists": True,
                "size_bytes": 500,
                "sha256": fake_sha_anc,
                "kind": "npz",
                "npz_keys": sorted(HTF_ANCHOR_REQUIRED_KEYS),
                "max_close_ts": PRE20_CUTOFF_TS - 3600,
                "bars_single_side": 100,
            }
            manifest_priv[ac_rel] = {"kind": "npz", "sha256": fake_sha_anc, "size_bytes": 500}

        part_recs[tf] = {
            "timeframe": tf,
            "origin": "synthetic",
            "market_group": "CN_FUTURES_D10" if tf in ("5m", "10m", "15m", "30m", "60m", "120m", "240m", "1d") else "EXTERNAL_OILUSD",
            "contracts_or_streams_built": 1,
            "features_parquet": {
                "rel_path": pq_rel,
                "rows": 200,
                "columns_count": len(col_names),
                "max_close_ts": PRE20_CUTOFF_TS - 3600,
                "size_bytes": 1000,
                "sha256": fake_sha_priv,
            },
            "htf_anchor_cache": ac_rec,
            "pair55_npz_files": [],
        }

    art_sc = build_artifacts_schema_contract(
        partition_records=part_recs,
        global_max_close_ts=PRE20_CUTOFF_TS - 3600,
        total_bilateral_rows=2400,
        rail_10_20_config_by_tf={},
        htf_anchor_total_bytes=11 * 500,
        htf_anchor_cache_count=11,
    )
    di = build_discovery_interface_contract(
        global_max_close_ts=PRE20_CUTOFF_TS - 3600,
        total_bilateral_rows=2400,
        partition_count=12,
    )
    contract_hashes = {
        "contract/MASTER_MATH_SPEC_V2_3_ADDENDUM.json": "1" * 64,
        "contract/MT1_SOURCE_BINDING.json": "2" * 64,
        "contract/EXT_V3_ARTIFACTS_SCHEMA.json": "3" * 64,
        "contract/DISCOVERY_INTERFACE_MT1_EXT_V3.json": "4" * 64,
    }
    proto_hash = compute_card_protocol_hash(contract_hashes)
    clean_bundle = {
        "source_binding": {},
        "artifacts_schema": art_sc,
        "discovery_interface": di,
        "scope": {
            "card_protocol_hash": proto_hash,
            "hard_quotas": {"new_real_y": 0, "new_scientific_tickets": 0, "gpu_hours": 0, "mt4_look_consumed": 0},
        },
        "manifest": {
            "card_protocol_hash": proto_hash,
            "public_files": {"src/mt1_htf_bridge.py": {"sha256": fake_sha_pub, "size_bytes": 100}},
            "private_artifacts": manifest_priv,
        },
        "delivery": {
            "card_protocol_hash": proto_hash,
            "artifact_manifest_sha256": fake_sha_man,
            "public_hashes": {"src/mt1_htf_bridge.py": fake_sha_pub, "ARTIFACT_MANIFEST.json": fake_sha_man},
        },
        "evidence": {
            "STEP_A": {"overall_passed": True, "performance": {"peak_rss_mb": 150.0}},
            "CLOSEOUT": {"overall_passed": True, "performance": {"peak_rss_mb": 450.0}},
        },
        "live_upstream_sha": dict(UPSTREAM_READONLY_SHA256),
        "live_step_a_sha": dict(STEP_A_FROZEN_SHA256),
        "live_ledger": {
            "untouched": True,
            "actual_lines": MAIN_LEDGER_EXPECTED_LINES,
            "actual_bytes": MAIN_LEDGER_EXPECTED_BYTES,
            "actual_sha256": MAIN_LEDGER_EXPECTED_SHA256,
        },
        "live_public_sha": {"src/mt1_htf_bridge.py": fake_sha_pub},
        "live_manifest_sha": fake_sha_man,
        "live_contract_hashes": contract_hashes,
        "live_private": live_private,
        "live_hygiene": {"passed": True, "violations": []},
        "live_research_audit": {"records": 38, "drift_or_missing_count": 0, "passed": True},
        "behavioral_running_htf": _run_behavioral_running_htf_probe(),
        "behavioral_bcruise": _run_behavioral_bcruise_probe(),
    }

    ok, fails, stats = validate_bundle_in_memory(clean_bundle)
    assert ok is True, fails
    assert stats["htf_anchor_caches_verified"] == 11

    t_res = run_seven_in_memory_tamper_tests(clean_bundle)
    assert t_res["probes_total"] == 7
    assert t_res["probes_passed"] == 7, t_res
    assert t_res["all_passed"] is True
