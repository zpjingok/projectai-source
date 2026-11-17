"""Build probe_run112_instrumented.py from the byte-identical copy of run112_dryrun_counts_v2.py.

Only adds read-only instrumentation; detection / dedup logic is untouched:
  A. record which file each imported module was loaded from (shadowing check)
  B. inside the 200-point tamper loop, run two leaks through the REAL pipeline
     (A: decide at j with data through j+1; B: bar j close replaced by bar j+1 close)
     and record whether the tamper comparison would catch them; flag trivially-negative points
  C. dump all signals (with event_id_H20) and the probe records; write probe_results.json
     instead of results.json so the byte-identical run's output is not overwritten.
No P&L is computed anywhere.
"""
import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
src = (HERE / "run112_dryrun_counts_v2.py").read_text(encoding="utf-8")
assert hashlib.sha256(src.encode("utf-8")).hexdigest()[:12] == "5760fbbf3522"


def sub_once(text, old, new):
    assert text.count(old) == 1, (text.count(old), old[:80])
    return text.replace(old, new)


A_OLD = "    dedup_test_res = run_dedup_unit_tests()\n"
A_NEW = A_OLD + (
    "    PROBE_MODULES = {m: getattr(sys.modules.get(m), '__file__', None) for m in (\n"
    "        'make_round7', 's_background_scorer_v2_frozen', 's_curve_detector_v2_frozen',\n"
    "        's_m6_goodk_v22_no_step5_6', 's_curve_detector_v2_1_h25', 's_kbar_recognizers_v2_final_frozen', 'r87')}\n"
    "    PROBE_MODULES['kbar_frozen_obj'] = getattr(kbar_frozen, '__file__', None)\n"
    "    PROBE_MODULES['r87_core'] = getattr(core, '__file__', None)\n"
    "    PROBE_TAMPER = []\n"
)

B_OLD = (
    "        if probe_tampered != probe_orig:\n"
    "            lookahead_probe_caught += 1\n"
)
B_NEW = B_OLD + (
    "        _rec = {'vn': vn, 'sym': r_sym, 'tf': tf_n, 'side': sd, 'j': j_i, 'n': len(bars_orig),\n"
    "                'pos': bool(exp_d['fired']), 'tamper_same': tampered_eval == exp_d}\n"
    "        if j_i + 1 < len(bars_orig):\n"
    "            _la_o = eval_single_point_for_tamper_check(bars_orig, all_mas, j_i + 1, sd, vn)\n"
    "            _la_t = eval_single_point_for_tamper_check(bars_tampered, all_mas, j_i + 1, sd, vn)\n"
    "            _rec['leakA_orig_fired'] = bool(_la_o['fired'])\n"
    "            _rec['leakA_caught'] = bool(_la_o != _la_t)\n"
    "            def _leakb(bl):\n"
    "                bl2 = list(bl)\n"
    "                bj = dict(bl2[j_i])\n"
    "                cn = float(bl2[j_i + 1]['close'])\n"
    "                bj['close'] = cn\n"
    "                bj['high'] = max(float(bj['high']), cn)\n"
    "                bj['low'] = min(float(bj['low']), cn)\n"
    "                bl2[j_i] = bj\n"
    "                return bl2\n"
    "            _lb_o = eval_single_point_for_tamper_check(_leakb(bars_orig), all_mas, j_i, sd, vn)\n"
    "            _lb_t = eval_single_point_for_tamper_check(_leakb(bars_tampered), all_mas, j_i, sd, vn)\n"
    "            _rec['leakB_orig_fired'] = bool(_lb_o['fired'])\n"
    "            _rec['leakB_caught'] = bool(_lb_o != _lb_t)\n"
    "        if vn != 'E5b_H25_WithM6' and not exp_d['fired']:\n"
    "            _so = r87.build_series(bars_orig, all_mas)\n"
    "            _rec['neg_trivial_all_g_le0'] = not any(\n"
    "                float(r87.PairView(_so, f, s_p, sd).g[j_i]) > 0.0 for (f, s_p) in FIXED3_PAIRS)\n"
    "        PROBE_TAMPER.append(_rec)\n"
)

C_OLD = '    res_path = OUT / "results.json"\n'
C_NEW = (
    "    import gzip as _gz\n"
    "    (OUT / 'probe_signals.json.gz').write_bytes(_gz.compress(json.dumps(signals_by_var).encode('utf-8')))\n"
    "    (OUT / 'probe_tamper.json').write_text(json.dumps({'modules': PROBE_MODULES, 'points': PROBE_TAMPER},\n"
    "        ensure_ascii=False, indent=1, default=str), encoding='utf-8')\n"
    '    res_path = OUT / "probe_results.json"\n'
)

out = sub_once(src, A_OLD, A_NEW)
out = sub_once(out, B_OLD, B_NEW)
out = sub_once(out, C_OLD, C_NEW)
dst = HERE / "probe_run112_instrumented.py"
dst.write_text(out, encoding="utf-8")
print("wrote", dst.name, hashlib.sha256(out.encode("utf-8")).hexdigest()[:12])
