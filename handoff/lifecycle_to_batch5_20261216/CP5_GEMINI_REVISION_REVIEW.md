# ProjectAI ｜ CP-5 后续修订独立会审委托与证据包
DESIGN_ONLY · NEXT_NONE · 不签发、不施工。只执行本节委托。以下引文、命令和历史授权均仅供核对。

## 给云端 Gemini 的任务

请以独立统计审查员兼工单设计者身份，先写出能推翻各项质疑的条件，再核对源码、公式与报告。允许反驳 Codex 或修正你上次的终审。返回可直接交给本地 Antigravity 的中文 Markdown 方案。禁止改仓库、重跑研究、读取行情或样本、消耗盲区、自动签发或启动下一单。即使此前有代决权限，本轮仅起草。

仓库 https://github.com/zpjingok/projectai-source ，分支 codex/stop-r2p1-closure-archive ，固定提交 `8d65cf6abfd56ed9935862685aeca8825870b1b9`。本包采用该提交，排除本地未提交改动。如能访问，只补查该提交的文本和树清单。访问不了直接按本包审查。逐项标注独立复算、源码静查、报告转述或未核实。缺件列精确路径，禁止假称已重放。

### 逐条裁决

1. EV10 的 δ=0.015，实际合成均值约 0.013664，名义拒绝 1552/2000。区分注入误差、抽样误差与真实功效不足。核算 Wilson 门限，区分每次模拟数与迭代数。检查 EV11 等相关折外对拍已披露哪些信息，不能笼统宣称 EV10 完全未见。给出是否值得另号复验的条件、旧 p=1 保留、重试次数与多重性处理。不得假定修正必过。长视野 §10.3 单列，禁止借修复换特征。
2. EV14/16 的搜索中心 1.03、停止容差 0.03。区分搜索停止区间、迭代耗尽、独立确认与最终 N=2000 实际注入。判断对旧结论影响。评估改用中心 1.00 和对称容差，明确双指标联合目标、随机种子隔离、误差与功效门、预算不足 HOLD 和禁止看正式结果后反复调到通过。保留原零假设、δ、2δ 与家族门槛。
3. 分别估算 X20、EV21 的有效事件需求。解释 EV21 的 582、0.6765R、0.02R、0.0976R 和 33/2000。按配对差、同步相关、重叠、年份和家族校正做敏感性表，区分规划近似与模拟。说明自然行情母池如何连接持仓风险集。禁止用全棒数冒充成交事件、放宽止损、改 δ 或延长持有期过关。
4. V43 用独立全滞后求和对照源码。用 T=500、q=0.1、首尾 +1/−1、中间全零的序列检查循环尾项，另测短序列、q=1 和近零方差。区分公式误差与实际显著性影响。对删减、同数替换、重复 ID、错期、篡改预期总数设计负测。定义 EV37 到可比较收益流的冻结映射、未运行项处置、ID 与内容指纹绑定。勿把 29 卡或 345 行直接当收益流数。提出正式复用前独立验收条件。
5. 区分全树零文件与本阶段零新增、访问被拒与实际打开、CP-5 与历史事故。保留 INC-E01-S2-01，判断是否需报告勘误。仅在证据支持时维持 NO_CANDIDATE / RESEARCH_ONLY。不得追改封板产物。

### 必交内容

- 第一页给 ZPJ 一张表。每项列结论、原文件与行号、反例或算式、历史影响、阻断哪张未来单、可否暂缓。不要重写总蓝图。
- 第二部分写可落档的局部修订令，列原条款、替换文本、受影响接口、版本与回退。画最短依赖图。评估优先 W20 与独立 H20，区分盲盘点、首次需要新版校准的环节和 V43 复用前的修复。W21 依赖 W20 可测，W22/W23 独立判断。
- 第三部分按最小独立验收范围，分别写给 Antigravity 的可复制工单草案和给独立复验者的验收提示词。共用校准、EV10 条件重验、V43、W20、H20 分开。每单写明前置签收、唯一新目录、读写白名单与禁区、参数和试次数、算法与接口、反例与预期、资源上限和独验预留、证据、失败分支、停机点。预算不明标待批。每单开头标 DRAFT / NOT_ISSUED，末尾 NEXT_NONE。推荐首单，勿合并授权。
- W20 仅限获批 D10、<2024、60m MA10/20/35 首次缩口，盲 Y 盘点覆盖与功效，处理缺口和同波去重。H20 另需形态包许可，按锚 Rev1.1 分域，2024 物理跳过，2025–26 仅另批前缀几何，严禁收益，隔离纯 U。H20 未获批不挡 W20。后续行动保留固定风险和期限、全机会分母、净期望、扫损、右尾、资金时间效率与月机会数。
- 不改旧 run、旧账本记录或历史验收。后续新增尝试逐单授权和追加记账。A24、T5、OOT、Vault、GPU、影子与实盘均无新增授权。列出仍需 ZPJ 决定的最少事项。

以下为证据。行号从 1 起，指纹对应所列文本范围（含原换行）。§D 为用户转交的历史裁决，非仓库文件。

## A 关键证据和源码

### work/evo_pkg03_ev10_11_12_v1/evidence/ledger_detail_ev10_final.json ｜ L1–24 ｜ 全文

SHA256 7f181cba3186c998d9ce956190a8f01a6226e93219f74e1bfe7d75e1aaf060e5

~~~~~~~
{
  "card": "EV10",
  "failing_env": "EV10_G1_P1_delta",
  "failing_env_detail": {
    "diagnosis": "All 9 null/v3A/v3B/P2_neg_ctrl envs PASSED (9/9, FP <= 102/2000) and P1_2delta PASSED (1972/2000 full promo). Only P1_delta landed at 1552/2000 (77.6% < 1565 HOLD / 1636 PASS) because 16-round P0 bisection (SE ~0.00136) stopped at gamma=0.196094 giving true N=2000 mean delta_auc=+0.013664 (-0.089*delta below 0.015). Hard gate enforced: ZERO P2 unblinding of EV10; p=1.0 retained with m_U=6 intact.",
    "full_promotion_count": 732,
    "mean_delta_auc": 0.013664363383849847,
    "nominal_reject_count": 1552,
    "target_delta_auc": 0.015
  },
  "family_m_U": 6,
  "final_status": "EV10_P1_CALIBRATION_FAIL_NO_UNBLIND",
  "gate": "G1",
  "historical_incident": "INC-E01-S2-01",
  "p1_calibration_sha256": "9a62bf6e8a1ba848ed789529bb65c6171df9f41ab653f7668d681c2f13ea1765",
  "p1_n_fail": 1,
  "p1_n_hold": 0,
  "p1_n_pass": 10,
  "p1_verdict": "CALIBRATION_FAIL",
  "p2_unblinded": false,
  "slot_id": "U_SLOT_01_EV10",
  "slot_p_value": 1.0,
  "work_order_id": "CP-3 / 3B / Package 03"
}
~~~~~~~

### work/evo_pkg03_ev10_11_12_v1/INDEPENDENT_REVIEW_LOCAL.md ｜ L124–127 ｜ 摘录

SHA256 e97b8873389b0c70883ae8631eb2a49d355c0ee8012d7dbf6feee178ea4dbebb

~~~~~~~
1. **`ADV-RT-PKG03-01` (Indirect `CLEAN_ADVANCE` exposure in `EV11` descriptive H2H)**: Inside `EV11`'s authorized `G2` `P2` run, `EV10_B1_g2_vs_EV10_B0_g2` evaluated `B1` vs `B0` on `y_fp_4state` whose class `0` is `CLEAN_ADVANCE` (`cls0 ΔAUC = +0.002815`, null). Although `EV10` `G1` was never unblinded and slot 1 remained `p = 1.0`, any future retry of `EV10` on `2020..2023` MUST explicitly disclose this partial exposure; in future containers, descriptive H2H arms belonging to a `P1`-stopped card should be skipped automatically.
2. **`ADV-RT-PKG03-02` (Exact trace-line count equality check in offline verifier)**: `verify_pkg03.py` L267 checks `tr["total_events"] < 50` but does not assert `tr["total_events"] == int(exp.get("trace_total_events", -1))`, allowing subtle deletion of a few benign lines if `ARTIFACT_MANIFEST.json` is also re-signed (`CE-07 A2`). Container `3C` (`verify_ev16.py`) should add exact equality check `TRACE_TOTAL_EVENTS_MISMATCH` and corresponding tamper test.
3. **`ADV-RT-PKG03-03` (`P0` bisection precision for `P1_delta` power calibration)**: `EV10` `P1_delta` stopped at `1552/2000` (`FAIL`, `<= 1564`) largely because 16-round `P0` bisection (`SE ~ 0.00136`) settled at `γ = 0.196094` yielding true `N=2000` mean `ΔAUC = +0.013664` (`-0.089*δ` below `0.015`). Future `P0` power-bisection calibrations (e.g. `EV16` or any re-authorized `EV10` retry) should use `>= 64` bisection rounds or verify `|mean - δ| <= 0.03*δ` before committing the `N=2,000` run.

~~~~~~~

### work/evo_pkg03_ev10_11_12_v1/src/pkg03_p1_engine.py ｜ L452–478 ｜ 摘录

SHA256 b20a86233bfb284819d1eba131ae80251b2b1bcb563835590ce9fb3f4bf48d2e

~~~~~~~

def calibrate_gamma(card: str, target: float, design_seed: int, ex: ProcessPoolExecutor, lo: float, hi: float,
                    rounds_per_iter: int = 16, iters: int = 12) -> Dict[str, Any]:
    env = "EV10_G1_P1_delta" if card == "EV10" else "EV11_G2_P1_delta"
    best = (0.5 * (lo + hi), 0.0, 0.0)
    per = max(1, rounds_per_iter // 4)
    trace = []
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        tasks = [(env, k * per, (k + 1) * per, design_seed, mid) for k in range(4)]
        vals = [x for b in ex.map(worker_batch, tasks) for x in b]
        if card == "EV10":
            md = float(np.mean([v[0] for v in vals])); ratio = md / target; best = (mid, md, 0.0)
        else:
            mdm = float(np.mean([v[0] for v in vals])); mbs = float(np.mean([v[1] for v in vals]))
            ratio = min(mdm / pc.G2_DELTA_AUC, mbs / pc.G2_DELTA_BS) * (pc.G2_DELTA_AUC / target)
            best = (mid, mdm, mbs)
        trace.append({"gamma": mid, "ratio": ratio})
        if abs(ratio - 1.0) <= 0.05:
            break
        if ratio < 1.0:
            lo = mid
        else:
            hi = mid
    out = {"card": card, "target": target, "calibrated_gamma": best[0], "design_seed": design_seed, "bisection_trace": trace}
    if card == "EV10":
        out["design_mean_delta_auc"] = best[1]
~~~~~~~

### work/evo_pkg04_ev16_shock_v1/src/ev16_p1_engine.py ｜ L300–365 ｜ 摘录

SHA256 03355eb45dd7461befcacd0d957512ccbecc66c87a06e9be454c3fecaadee47e

~~~~~~~
def calibrate_gamma_ev16(
    target_mult: float, design_seed: int, confirm_seed: int, ex: ProcessPoolExecutor,
    lo: float = 0.0, hi: float = 0.35, rounds_per_iter: int = 64, iters: int = 12, confirm_rounds: int = 128,
) -> Dict[str, Any]:
    """ADV-RT-PKG03-03 hardened bisection: >= 64 rounds per iter + 128-round confirmation.

    target_mult = 1.0 for P1_delta (delta = +0.020), 2.0 for P1_2delta (2delta = +0.040).
    Calibrates so min(mean_dmacro / (target_mult * 0.020), mean_brier_skill / (target_mult * 0.020))
    targets 1.03 (just above 1.0, within +/- 3%) so N=2,000 cannot undershoot due to MC noise.
    """
    assert rounds_per_iter >= 64, "ADV-RT-PKG03-03 requires >= 64 bisection rounds"
    env = "EV16_G2_P1_delta" if target_mult <= 1.5 else "EV16_G2_P1_2delta"
    t_auc = target_mult * ec.G2_DELTA_AUC
    t_bs = target_mult * ec.G2_DELTA_BS
    target_ratio = 1.03
    per = rounds_per_iter // 4
    trace: List[Dict[str, Any]] = []
    best = (0.5 * (lo + hi), 0.0, 0.0, 0.0)
    for it in range(iters):
        mid = 0.5 * (lo + hi)
        tasks = [(env, k * per, (k + 1) * per, design_seed + it * 1000, mid) for k in range(4)]
        vals = [x for b in ex.map(worker_batch, tasks) for x in b]
        mdm = float(np.mean([v[0] for v in vals]))
        mbs = float(np.mean([v[1] for v in vals]))
        ratio = min(mdm / t_auc, mbs / t_bs)
        best = (mid, mdm, mbs, ratio)
        trace.append({"iter": it, "gamma": mid, "mean_delta_macro": mdm, "mean_brier_skill": mbs, "binding_ratio": ratio})
        if abs(ratio - target_ratio) <= 0.03:
            break
        if ratio < target_ratio:
            lo = mid
        else:
            hi = mid
    # Independent 128-round confirmation
    per_c = confirm_rounds // 4
    c_tasks = [(env, k * per_c, (k + 1) * per_c, confirm_seed, best[0]) for k in range(4)]
    c_vals = [x for b in ex.map(worker_batch, c_tasks) for x in b]
    c_dm = float(np.mean([v[0] for v in c_vals]))
    c_bs = float(np.mean([v[1] for v in c_vals]))
    c_nom = sum(1 for v in c_vals if v[3])
    c_pro = sum(1 for v in c_vals if v[4])
    return {
        "env": env,
        "target_delta_macro": t_auc,
        "target_brier_skill": t_bs,
        "rounds_per_iter": rounds_per_iter,
        "confirm_rounds": confirm_rounds,
        "calibrated_gamma": best[0],
        "bisection_mean_delta_macro": best[1],
        "bisection_mean_brier_skill": best[2],
        "confirm_mean_delta_macro": c_dm,
        "confirm_mean_brier_skill": c_bs,
        "confirm_binding_ratio": min(c_dm / t_auc, c_bs / t_bs),
        "confirm_nominal_reject_rate": c_nom / float(confirm_rounds),
        "confirm_full_promotion_rate": c_pro / float(confirm_rounds),
        "bisection_trace": trace,
    }


def run_env(env: str, n_rounds: int, gamma: float, ex: ProcessPoolExecutor, seed_root: int = ec.SEED_ROOT) -> Dict[str, Any]:
    seed_base = int(seed_root) + ENV_SEED_OFFSETS[env]
    chunk = max(1, (n_rounds + 15) // 16)
    tasks = [(env, s, min(n_rounds, s + chunk), seed_base, float(gamma)) for s in range(0, n_rounds, chunk)]
    rows = [x for b in ex.map(worker_batch, tasks) for x in b]
    if len(rows) != n_rounds:
        raise RuntimeError("missing rounds in run_env")
~~~~~~~

### work/evo_pkg05_ev14_ev13_v1/src/ev14_p1_engine.py ｜ L356–416 ｜ 摘录

SHA256 0c0dfd9e7e86c99cf8a9501267b8dc760134d536f58b2b439f72477e200cea49

~~~~~~~
def calibrate_gamma_ev14(
    target_mult: float, design_seed: int, confirm_seed: int, ex: ProcessPoolExecutor,
    lo: float = 0.0, hi: float = 0.60, rounds_per_iter: int = 64, iters: int = 12, confirm_rounds: int = 128,
) -> Dict[str, Any]:
    """ADV-RT-PKG03-03 hardened bisection: >= 64 rounds per iter + 128-round independent confirmation."""
    assert rounds_per_iter >= 64, "ADV-RT-PKG03-03 requires >= 64 bisection rounds"
    env = "EV14_G2_P1_delta" if target_mult <= 1.5 else "EV14_G2_P1_2delta"
    t_auc = target_mult * pc.G2_DELTA_AUC
    t_bs = target_mult * pc.G2_DELTA_BS
    target_ratio = 1.03
    per = rounds_per_iter // 4
    trace: List[Dict[str, Any]] = []
    best = (0.5 * (lo + hi), 0.0, 0.0, 0.0)
    for it in range(iters):
        mid = 0.5 * (lo + hi)
        tasks = [(env, k * per, (k + 1) * per, design_seed + it * 1000, mid) for k in range(4)]
        vals = [x for b in ex.map(worker_batch, tasks) for x in b]
        mdm = float(np.mean([v[0] for v in vals]))
        mbs = float(np.mean([v[1] for v in vals]))
        ratio = min(mdm / t_auc, mbs / t_bs)
        best = (mid, mdm, mbs, ratio)
        trace.append({"iter": it, "gamma": mid, "mean_delta_macro": mdm, "mean_brier_skill": mbs, "binding_ratio": ratio})
        if abs(ratio - target_ratio) <= 0.03:
            break
        if ratio < target_ratio:
            lo = mid
        else:
            hi = mid
    per_c = confirm_rounds // 4
    c_tasks = [(env, k * per_c, (k + 1) * per_c, confirm_seed, best[0]) for k in range(4)]
    c_vals = [x for b in ex.map(worker_batch, c_tasks) for x in b]
    c_dm = float(np.mean([v[0] for v in c_vals]))
    c_bs = float(np.mean([v[1] for v in c_vals]))
    c_nom = sum(1 for v in c_vals if v[3])
    c_pro = sum(1 for v in c_vals if v[4])
    return {
        "env": env,
        "target_delta_macro": t_auc,
        "target_brier_skill": t_bs,
        "rounds_per_iter": rounds_per_iter,
        "confirm_rounds": confirm_rounds,
        "calibrated_gamma": best[0],
        "bisection_mean_delta_macro": best[1],
        "bisection_mean_brier_skill": best[2],
        "confirm_mean_delta_macro": c_dm,
        "confirm_mean_brier_skill": c_bs,
        "confirm_binding_ratio": min(c_dm / t_auc, c_bs / t_bs),
        "confirm_nominal_reject_rate": c_nom / float(confirm_rounds),
        "confirm_full_promotion_rate": c_pro / float(confirm_rounds),
        "bisection_trace": trace,
    }


def run_env(env: str, n_rounds: int, gamma: float, ex: ProcessPoolExecutor, seed_root: int = pc.SEED_ROOT) -> Dict[str, Any]:
    seed_base = int(seed_root) + ENV_SEED_OFFSETS[env]
    chunk = max(1, (n_rounds + 15) // 16)
    tasks = [(env, s, min(n_rounds, s + chunk), seed_base, float(gamma)) for s in range(0, n_rounds, chunk)]
    rows = [x for b in ex.map(worker_batch, tasks) for x in b]
    if len(rows) != n_rounds:
        raise RuntimeError("missing rounds in run_env")
    p1d = env.endswith("P1_delta")
~~~~~~~

### work/evo_p55_rc2p1_early_closure_v1/src/v43_spa_adapter.py ｜ L1–385 ｜ 摘录

SHA256 e6dd54e8ec7f992d608b7304b2bfe06f310586a7679e8294719e1af31022a0a6

~~~~~~~
"""S-Domain Pure-Stdlib White Reality Check (WRC) + Hansen (2005) SPA Adapter (`V43`).

Pure Python 3.9.6 standard library ONLY (zero third-party imports, zero market data).
Implements:
  - Politis & Romano (1994) Stationary Block Bootstrap (geometric block lengths, circular wrap,
    exact prefix-sum block evaluation, deterministic seed `20261216`, `B >= 1,000`).
  - White (2000) Reality Check (`WRC`) uncentered max statistic (both unstudentized and studentized).
  - Hansen (2005) Superior Predictive Ability (`SPA`) sample-dependent recentering with all 3 bounds
    (`SPA_l`, consistent `SPA_c`, `SPA_u`) + HAC long-run variance studentization toggle.
  - Mandatory `EV37` survivor-bias lock: mismatch between `len(streams)` and `expected_trial_count`
    immediately raises `SurvivorBiasTamperError`.
  - Zero-candidate short-circuit (`NO_CANDIDATE_SHORT_CIRCUIT`) and degenerate zero-variance stream
    rejection (`DEGENERATE_STREAM_REJECTED`) with zero crash and zero false significance.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

DEFAULT_SEED = 20261216
DEFAULT_N_BOOT = 1000
DEFAULT_MEAN_BLOCK_LEN = 10.0
MIN_VARIANCE_EPS = 1e-18


class SurvivorBiasTamperError(ValueError):
    """Raised when candidate stream count mismatches EV37 expected_trial_count (survivor-bias attack)."""


def _stationary_hac_variance(series: Sequence[float], mean_val: float, q: float) -> Tuple[float, float]:
    """Compute (sample_var_gamma0, stationary_bootstrap_hac_var) per Hansen (2005) Eq. (7)."""
    T = len(series)
    if T < 2:
        return 0.0, 0.0
    centered = [x - mean_val for x in series]
    gamma0 = sum(c * c for c in centered) / float(T)
    if gamma0 <= MIN_VARIANCE_EPS:
        return gamma0, 0.0

    # Truncate lag where (1 - q)^i < 1e-10 for exact + fast pure-Python computation
    one_minus_q = 1.0 - q
    if one_minus_q <= 0.0:
        return gamma0, gamma0
    max_lag = min(T - 1, max(1, int(math.ceil(math.log(1e-10) / math.log(one_minus_q)))))

    w_sum = 0.0
    pow_q = 1.0
    for lag in range(1, max_lag + 1):
        pow_q *= one_minus_q
        # Exact Politis-Romano / Hansen (2005) Eq. (7) weight kappa(T, lag)
        tail_pow = one_minus_q ** (T - lag) if (T - lag) <= max_lag else 0.0
        kappa = ((T - lag) / float(T)) * pow_q + (lag / float(T)) * tail_pow
        cov = 0.0
        limit = T - lag
        for t in range(limit):
            cov += centered[t] * centered[t + lag]
        cov /= float(T)
        w_sum += kappa * cov

    hac_var = gamma0 + 2.0 * w_sum
    if not math.isfinite(hac_var) or hac_var <= MIN_VARIANCE_EPS:
        # Bartlett kernel positive-semi-definite fallback
        bw = max(1, min(T - 1, int(round(1.0 / max(q, 1e-6)))))
        b_sum = 0.0
        for lag in range(1, bw + 1):
            w = 1.0 - lag / float(bw + 1)
            cov = sum(centered[t] * centered[t + lag] for t in range(T - lag)) / float(T)
            b_sum += w * cov
        hac_var = gamma0 + 2.0 * b_sum
        if not math.isfinite(hac_var) or hac_var <= MIN_VARIANCE_EPS:
            hac_var = gamma0
    return gamma0, hac_var


def _draw_stationary_blocks(T: int, q: float, rng: random.Random) -> List[Tuple[int, int]]:
    """Draw one Politis & Romano (1994) stationary block bootstrap index plan as (start, length) pairs.

    Each block starts at Uniform{0..T-1} and has Geometric(q) length (truncated so total length == T).
    """
    blocks: List[Tuple[int, int]] = []
    filled = 0
    if q >= 1.0:
        while filled < T:
            blocks.append((rng.randrange(T), 1))
            filled += 1
        return blocks

    log_1_minus_q = math.log(1.0 - q)
    while filled < T:
        start = rng.randrange(T)
        # Exact Geometric(q) on {1, 2, ...}: floor(log(U) / log(1 - q)) + 1
        u = rng.random()
        if u <= 0.0:
            u = 1e-16
        blen = int(math.log(u) / log_1_minus_q) + 1
        rem = T - filled
        if blen > rem:
            blen = rem
        blocks.append((start, blen))
        filled += blen
    return blocks


def _build_circular_prefix_sums(series: Sequence[float]) -> List[float]:
    """Build length 2*T+1 prefix sum array so any circular block (start, blen<=T) sums in O(1)."""
    T = len(series)
    pref = [0.0] * (2 * T + 1)
    acc = 0.0
    idx = 1
    for x in series:
        acc += x
        pref[idx] = acc
        idx += 1
    for x in series:
        acc += x
        pref[idx] = acc
        idx += 1
    return pref


def evaluate_wrc_spa(
    streams: Sequence[Sequence[float]],
    *,
    expected_trial_count: int,
    n_boot: int = DEFAULT_N_BOOT,
    mean_block_len: float = DEFAULT_MEAN_BLOCK_LEN,
    studentized: bool = True,
    seed: int = DEFAULT_SEED,
    stream_names: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    """Run White's Reality Check (WRC) and Hansen (2005) SPA (`SPA_l`, `SPA_c`, `SPA_u`).

    Args:
        streams: Sequence of K differential return series (each length T; higher = better than benchmark).
        expected_trial_count: Mandatory EV37 full-trial count lock. Any mismatch raises SurvivorBiasTamperError.
        n_boot: Number of Politis & Romano (1994) stationary block bootstrap replications (`>= 1000`).
        mean_block_len: Expected geometric block length `1 / q` (`>= 1.0`).
        studentized: Toggle HAC variance studentization for SPA (`True` = Hansen 2005 default).
        seed: Deterministic PRNG seed (`20261216`).
        stream_names: Optional names for the K candidate streams.
    """
    if expected_trial_count < 0:
        raise ValueError("expected_trial_count must be >= 0")

    k_provided = len(streams)

    # Mandatory EV37 survivor-bias lock: checked BEFORE short-circuiting so deleting trials is always caught!
    if k_provided != int(expected_trial_count):
        raise SurvivorBiasTamperError(
            "EV37 survivor-bias lock triggered: provided %d streams != expected_trial_count %d"
            % (k_provided, int(expected_trial_count))
        )

    # S4a: Zero-candidate deterministic short-circuit
    if k_provided == 0:
        return {
            "status": "NO_CANDIDATE_SHORT_CIRCUIT",
            "expected_trial_count": 0,
            "provided_trial_count": 0,
            "n_boot": int(n_boot),
            "mean_block_len": float(mean_block_len),
            "studentized": bool(studentized),
            "seed": int(seed),
            "significant_at_0p05": False,
            "p_wrc_unstudentized": 1.0,
            "p_wrc_studentized": 1.0,
            "p_spa_l": 1.0,
            "p_spa_c": 1.0,
            "p_spa_u": 1.0,
            "note": "Zero promoted candidates; V43 short-circuited cleanly with zero false significance.",
        }

    if n_boot < 100:
        raise ValueError("n_boot must be >= 100")
    if mean_block_len < 1.0:
        raise ValueError("mean_block_len must be >= 1.0")

    lengths = {len(s) for s in streams}
    if len(lengths) != 1:
        raise ValueError("All differential return streams must share identical length T")
    T = next(iter(lengths))
    if T < 16:
        return {
            "status": "DEGENERATE_STREAM_REJECTED",
            "reason": "SERIES_TOO_SHORT_T_LT_16",
            "expected_trial_count": int(expected_trial_count),
            "provided_trial_count": k_provided,
            "T": T,
            "significant_at_0p05": False,
            "p_wrc_unstudentized": 1.0,
            "p_wrc_studentized": 1.0,
            "p_spa_l": 1.0,
            "p_spa_c": 1.0,
            "p_spa_u": 1.0,
        }

    q = 1.0 / float(mean_block_len)
    sqrt_T = math.sqrt(float(T))
    tau_T = math.sqrt(2.0 * math.log(math.log(float(T))))

    means: List[float] = []
    gamma0s: List[float] = []
    hac_sds: List[float] = []
    naive_ts: List[float] = []
    hac_ts: List[float] = []
    degenerate_indices: List[int] = []

    for idx, s in enumerate(streams):
        if any((not math.isfinite(float(x))) for x in s):
            degenerate_indices.append(idx)
            means.append(0.0)
            gamma0s.append(0.0)
            hac_sds.append(0.0)
            naive_ts.append(0.0)
            hac_ts.append(0.0)
            continue
        vals = [float(x) for x in s]
        mu = sum(vals) / float(T)
        g0, hvar = _stationary_hac_variance(vals, mu, q)
        if g0 <= MIN_VARIANCE_EPS or hvar <= MIN_VARIANCE_EPS:
            degenerate_indices.append(idx)
            means.append(mu)
            gamma0s.append(g0)
            hac_sds.append(0.0)
            naive_ts.append(0.0)
            hac_ts.append(0.0)
            continue
        sd_naive = math.sqrt(g0)
        sd_hac = math.sqrt(hvar)
        means.append(mu)
        gamma0s.append(g0)
        hac_sds.append(sd_hac)
        naive_ts.append(sqrt_T * mu / sd_naive)
        hac_ts.append(sqrt_T * mu / sd_hac)

    # S4b: Reject degenerate (zero-variance or non-finite) streams cleanly without crashing
    if degenerate_indices:
        return {
            "status": "DEGENERATE_STREAM_REJECTED",
            "reason": "ZERO_VARIANCE_OR_NON_FINITE_STREAM",
            "degenerate_stream_indices": degenerate_indices,
            "expected_trial_count": int(expected_trial_count),
            "provided_trial_count": k_provided,
            "T": T,
            "n_boot": int(n_boot),
            "mean_block_len": float(mean_block_len),
            "studentized": bool(studentized),
            "seed": int(seed),
            "significant_at_0p05": False,
            "p_wrc_unstudentized": 1.0,
            "p_wrc_studentized": 1.0,
            "p_spa_l": 1.0,
            "p_spa_c": 1.0,
            "p_spa_u": 1.0,
            "note": "Zero-variance or non-finite stream rejected cleanly with zero crash and zero false significance.",
        }

    # Observed test statistics
    best_idx_mean = max(range(k_provided), key=lambda k: means[k])
    best_idx_hac = max(range(k_provided), key=lambda k: hac_ts[k])
    best_idx_naive = max(range(k_provided), key=lambda k: naive_ts[k])

    t_obs_wrc_unstud = max(sqrt_T * m for m in means)
    t_obs_wrc_stud = max(hac_ts)
    t_obs_spa = max(0.0, t_obs_wrc_stud if studentized else t_obs_wrc_unstud)

    # Precompute recentering shifts (Hansen 2005 Eq. 5-6) and circular prefix sums
    # Z_{k,b}^u = bar_d^* - bar_d
    # Z_{k,b}^c = bar_d^* - bar_d + g_c_k  where g_c_k = bar_d if hac_t_k <= -tau_T else 0.0
    # Z_{k,b}^l = bar_d^* - bar_d + min(0.0, bar_d)
    # Note: adding g_k to (bar_d^* - bar_d) equals: bar_d^* - (bar_d - g_k)
    sub_u = list(means)
    sub_c = [0.0 if hac_ts[k] <= -tau_T else means[k] for k in range(k_provided)]
    sub_l = [0.0 if means[k] < 0.0 else means[k] for k in range(k_provided)]
    n_excluded_by_spa_c = sum(1 for k in range(k_provided) if hac_ts[k] <= -tau_T)

    inv_scale_spa = [sqrt_T / hac_sds[k] if studentized else sqrt_T for k in range(k_provided)]
    inv_scale_stud = [sqrt_T / hac_sds[k] for k in range(k_provided)]
    prefixes = [_build_circular_prefix_sums(s) for s in streams]

    rng = random.Random(int(seed))
    inv_T = 1.0 / float(T)

    exceed_wrc_unstud = 0
    exceed_wrc_stud = 0
    exceed_spa_l = 0
    exceed_spa_c = 0
    exceed_spa_u = 0

    for _ in range(int(n_boot)):
        blocks = _draw_stationary_blocks(T, q, rng)
        max_wrc_u = -1e300
        max_wrc_s = -1e300
        max_spa_l = 0.0
        max_spa_c = 0.0
        max_spa_u = 0.0

        for k in range(k_provided):
            pref = prefixes[k]
            bsum = 0.0
            for start, blen in blocks:
                bsum += pref[start + blen] - pref[start]
            bmean = bsum * inv_T

            diff_u = bmean - sub_u[k]
            w_u = sqrt_T * diff_u
            if w_u > max_wrc_u:
                max_wrc_u = w_u

            w_s = diff_u * inv_scale_stud[k]
            if w_s > max_wrc_s:
                max_wrc_s = w_s

            sc = inv_scale_spa[k]
            s_u = diff_u * sc
            if s_u > max_spa_u:
                max_spa_u = s_u

            s_c = (bmean - sub_c[k]) * sc
            if s_c > max_spa_c:
                max_spa_c = s_c

            s_l = (bmean - sub_l[k]) * sc
            if s_l > max_spa_l:
                max_spa_l = s_l

        if max_wrc_u >= t_obs_wrc_unstud:
            exceed_wrc_unstud += 1
        if max_wrc_s >= t_obs_wrc_stud:
            exceed_wrc_stud += 1
        if max_spa_l >= t_obs_spa:
            exceed_spa_l += 1
        if max_spa_c >= t_obs_spa:
            exceed_spa_c += 1
        if max_spa_u >= t_obs_spa:
            exceed_spa_u += 1

    denom = float(n_boot + 1)
    p_wrc_unstud = (1.0 + exceed_wrc_unstud) / denom
    p_wrc_stud = (1.0 + exceed_wrc_stud) / denom
    p_spa_l = (1.0 + exceed_spa_l) / denom
    p_spa_c = (1.0 + exceed_spa_c) / denom
    p_spa_u = (1.0 + exceed_spa_u) / denom

    # Mathematical invariant check: SPA_l <= SPA_c <= SPA_u
    assert p_spa_l <= p_spa_c <= p_spa_u, "SPA bound ordering violated: %s <= %s <= %s" % (p_spa_l, p_spa_c, p_spa_u)

    best_name = (
        str(stream_names[best_idx_hac])
        if (stream_names is not None and len(stream_names) == k_provided)
        else ("stream_%03d" % best_idx_hac)
    )

    return {
        "status": "OK",
        "expected_trial_count": int(expected_trial_count),
        "provided_trial_count": k_provided,
        "T": T,
        "n_boot": int(n_boot),
        "mean_block_len": float(mean_block_len),
        "block_geom_q": q,
        "studentized": bool(studentized),
        "seed": int(seed),
        "hansen_tau_T": round(tau_T, 6),
        "n_inferior_recentered_by_spa_c": n_excluded_by_spa_c,
        "best_stream_index_by_hac_t": best_idx_hac,
        "best_stream_name": best_name,
        "best_stream_index_by_naive_t": best_idx_naive,
        "best_stream_mean": round(means[best_idx_hac], 6),
        "max_naive_t": round(naive_ts[best_idx_naive], 6),
        "max_hac_t": round(hac_ts[best_idx_hac], 6),
        "t_obs_wrc_unstudentized": round(t_obs_wrc_unstud, 6),
        "t_obs_wrc_studentized": round(t_obs_wrc_stud, 6),
        "t_obs_spa": round(t_obs_spa, 6),
        "p_wrc_unstudentized": round(p_wrc_unstud, 6),
        "p_wrc_studentized": round(p_wrc_stud, 6),
        "p_spa_l": round(p_spa_l, 6),
        "p_spa_c": round(p_spa_c, 6),
        "p_spa_u": round(p_spa_u, 6),
        "spa_bound_ordering_ok": bool(p_spa_l <= p_spa_c <= p_spa_u),
        "significant_at_0p05": bool(p_spa_c < 0.05),
    }


~~~~~~~

## B 八份报告原文

### work/evo_pkg03_ev10_11_12_v1/REPORT.md ｜ L1–122 ｜ 全文

SHA256 3ab031aab379911fb5779bc5182df0974b5587c2c1d9eedba64b610a6453190d

~~~~~~~
# `LC5-EVO-D1.2 / CP-3 / Container 3B / Package 03` Report (`EV10 / EV11 / EV12 / SEC10_3`)

All numbers below are rendered by `src/render_report.py` from `evidence/*.json`; nothing is typed by hand.

## 1. Verdicts

| Card | Role | P0 | P1 | P2 / result | Slot p (IU) |
|---|---|---|---|---|---:|
| EV10 | G1 slot 1 | P0_BLIND_PRECHECK_PASS | CALIBRATION_FAIL | P1_STOP_NO_UNBLIND | 1.000000 |
| EV11 | G2 slot 2 | P0_BLIND_PRECHECK_PASS | CALIBRATION_PASS | G2_SLOT_FAIL | 0.689016 |
| EV12 | KNOWLEDGE_ONLY (0 slots) | P0_BLIND_PRECHECK_PASS | n/a | 2020:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2021:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2022:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None), 2023:NO_STABLE_FAMILY_FALLBACK_CONTINUOUS(k=None) | n/a |
| SEC10_3 | G1 slot 6 | n/a | n/a | DEFERRED_BUDGET | 1.000000 |

## 2. Isolation, reconciliation and P0

- U20 reconciliation: exact = `True`, rows checked = 214184, close_ts mismatches = 0, close/ATR60/disp16/pos20/mr16 max errors = 0.000 / 0.000 / 0.000 / 0.000 / 0.000.
- Static candidate features: parity max err = 0.000, mirror max err = 0.000, prefix-tamper max err = 0.000; max close_ts = 1703862000 (< 1704067200: `True`).
- Causal 5m inside bar t: bars with >= 2 sub-bars = 107003, missing = 89, CZCE.OI701 15m fallback = 542, causal violations = 0; 128-bar history missing rows = 1360.
- T01: `PASS_WITH_DISCLOSURE` (B0 candidate block bit-identical = `True`, B1 changes = `True`, differing inherited U20 columns = `['bar_shock_d8', 'log_atr24_atr60']`).
- Grammar symbol parity / mirror: `PASS`; grammar + pace prefix tamper: `PASS`; candidate-block clock/symbol one-hots = 0.
- B0 directional residual ICC (<= 2019): block_32 = 0.1336, sync_30d = 0.0152; SUBBRANCH_05 train class counts = `{"0": 36994, "1": 55552, "2": 54, "3": 8}`.
- Exposure: locked_domain_open_count = 0, repo_other_allowed = 0, network_allowed_count = 0 (recomputed from the trace by `verify_pkg03.py`).

## 3a. EV10 P1 Control-N3_v3 (N = 2,000)

| Environment | Nominal rejects | Full promotions | Binding gate | Verdict |
|---|---:|---:|---|---|
| `EV10_G1_N0` | 67 | 7 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N1` | 66 | 4 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N2` | 38 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N2_step` | 102 | 23 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N3` | 38 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_N4` | 46 | 4 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_P1_2delta` | 1997 | 1972 | FULL_PROMOTION_AT_2DELTA (binding) | PASS |
| `EV10_G1_P1_delta` | 1552 | 732 | POWER_NOMINAL_REJECTION_AT_DELTA (binding) | FAIL |
| `EV10_G1_P2_neg_ctrl` | 45 | 1 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_v3A` | 71 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV10_G1_v3B` | 91 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |

P1 verdict: `CALIBRATION_FAIL` (10 PASS / 0 HOLD / 1 FAIL).

## 3b. EV11 P1 Control-N3_v3 (N = 2,000)

| Environment | Nominal rejects | Full promotions | Binding gate | Verdict |
|---|---:|---:|---|---|
| `EV11_G2_N0` | 4 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N1` | 2 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N2` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N2_step` | 3 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N3` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_N4` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |
| `EV11_G2_P1_2delta` | 2000 | 1984 | FULL_PROMOTION_AT_2DELTA (binding) | PASS |
| `EV11_G2_P1_delta` | 1965 | 782 | POWER_NOMINAL_REJECTION_AT_DELTA (binding) | PASS |
| `EV11_G2_P2_neg_ctrl` | 0 | 0 | FALSE_POSITIVE_NOMINAL_REJECTION (binding) | PASS |

P1 verdict: `CALIBRATION_PASS` (9 PASS / 0 HOLD / 0 FAIL).

## 4. EV10 P2 (G1, B = 20,000)

STOPPED AT P1 (`CALIBRATION_FAIL`, hard gate enforced: ZERO outer-fold Y unblinding; `p = 1.0`, `m_U = 6` intact).

## 5. EV11 P2 (G2, B = 20,000)

- Primary challenger vs B_pace: Δmacro OVR AUC [0,1] = 0.002131 (LB -0.003476), Brier skill = -0.000026 (LB -0.000421), min active-class ΔAUC = 0.002093.
- IU vs frozen U20 V1: Δmacro = 0.001857 (LB -0.003635), Brier skill = -0.000089 (LB -0.000534). Slot p = 0.68902.

| Gate | Result |
|---|---|
| bonferroni_m6_lb_brier_gt_0 | FAIL |
| bonferroni_m6_lb_macro_gt_0 | FAIL |
| brier_skill_ge_0p020 | FAIL |
| delta_macro_ovr_auc_ge_0p020 | FAIL |
| iu_vs_U20_V1_macro_and_brier_lb_gt_0 | FAIL |
| loso_retention_ge_0p60 | FAIL |
| no_active_class_drop_gt_0p010 | PASS |

| Comparison | Δmacro OVR AUC [0,1] | Brier skill | min active ΔAUC | Bonf LB macro | Bonf LB Brier |
|---|---:|---:|---:|---:|---:|
| B_pace_vs_U20_V1 | -0.000275 | -0.000063 | -0.000307 | -0.003731 | -0.000342 |
| H2H EV10_B1_g2_vs_B_pace | 0.001296 | -0.000070 | 0.001276 | -0.004712 | -0.000474 |
| H2H EV10_B1_g2_vs_EV10_B0_g2 | 0.002814 | 0.000021 | 0.002812 | -0.002443 | -0.000376 |
| H2H EV11_challenger_vs_EV10_B0_g2 | 0.003649 | 0.000066 | 0.003588 | -0.002134 | -0.000379 |
| H2H EV11_challenger_vs_EV10_B1_g2 | 0.000835 | 0.000045 | 0.000776 | -0.005719 | -0.000512 |
| V1_no_clock_challenger_nc_vs_B_pace_nc | 0.000843 | -0.000015 | 0.000839 | -0.006455 | -0.000410 |
| challenger_vs_B_pace | 0.002131 | -0.000026 | 0.002093 | -0.003916 | -0.000422 |
| challenger_vs_U20_V1 | 0.001857 | -0.000089 | 0.001786 | -0.004139 | -0.000542 |
| grammar_only_vs_B_pace | 0.001959 | -0.000016 | 0.001925 | -0.003663 | -0.000395 |
| pace_only_vs_B_pace | 0.000486 | -0.000006 | 0.000475 | -0.001310 | -0.000118 |

- Rare classes disclosed (SUBBRANCH_05): `{"2": {"dAUC": -0.030728, "n": 60}, "3": {"dAUC": 0.037409, "n": 19}}`.
- Calibration slope (challenger) class 0 / 1 = 0.4972 / 0.4935; LOSO min retention = 0.147.

## 6. EV12 (KNOWLEDGE_ONLY, 0 voting slots)

| Outer fold | Status | Selected k | median ARI k=2 / 4 / 8 | Subsample points | Outer unknown rate |
|---|---|---|---|---:|---:|
| 2020 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.056 / 0.118 / 0.095 | 1486 | 0.1630 |
| 2021 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.022 / 0.099 / 0.145 | 1898 | 0.0593 |
| 2022 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.050 / 0.109 / 0.126 | 2404 | 0.0675 |
| 2023 | NO_STABLE_FAMILY_FALLBACK_CONTINUOUS | None | 0.085 / 0.126 / 0.086 | 2933 | 0.0510 |

- Cross-fold ARI / NMI on common 2023 points: `{"2020_vs_2021": [0.21, 0.2584], "2020_vs_2023": [0.1608, 0.1285], "2021_vs_2022": [0.1778, 0.2003], "2022_vs_2023": [0.1628, 0.1775]}`.
- Family cards = 24, reverse-census folds = 4, counterexample folds = 4. Promotion: `BLOCKED_KNOWLEDGE_ONLY (prototypes / explanations may never become filters)`.

## 7. SEC10_3 and family (m_U = 6)

- SEC10_3: `DEFERRED_BUDGET`, p = 1.000. Reason: D1.2 §8.3 pruning rule triggered after EV10+EV11+EV12: elapsed 216.88 / 380.0 min (57.1%), remaining 163.12 min < estimated 170.5 min for full SEC10_3 (P0+P1 N=2000 + P2 B=20000 + RedTeam reserve). Cleanly deferred with p = 1.0 and m_U = 6 intact.
- Family m_U = 6; Holm / Bonferroni (1 − 0.05/6) partial table: `{"alpha": 0.05, "m": 6, "slots": {"EV10": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.01, "p": 1.0, "rank": 2}, "EV11": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.008333333333333333, "p": 0.6890155492225388, "rank": 1}, "EV13": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.0125, "p": 1.0, "rank": 3}, "EV14": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.016666666666666666, "p": 1.0, "rank": 4}, "EV16": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.025, "p": 1.0, "rank": 5}, "SEC10_3": {"bonf_threshold": 0.008333333333333333, "holm_reject": false, "holm_threshold": 0.05, "p": 1.0, "rank": 6}}}`.

## 8. Ledger, protected files, budget

- trial_id 413: `EV10_PRE_REGISTERED` status `PRE_REGISTERED` (line 322).
- trial_id 414: `EV10_FINAL_RESULT` status `EV10_P1_CALIBRATION_FAIL_NO_UNBLIND` (line 323).
- trial_id 415: `EV11_PRE_REGISTERED` status `PRE_REGISTERED` (line 324).
- trial_id 416: `EV11_FINAL_RESULT` status `EV11_FAIL_PENDING_REVIEW` (line 325).
- trial_id 417: `EV12_PRE_REGISTERED` status `PRE_REGISTERED` (line 326).
- trial_id 418: `EV12_FINAL_RESULT` status `EV12_KNOWLEDGE_ONLY_COMPLETE_PENDING_REVIEW` (line 327).
- trial_id 419: `SEC10_3_PRE_REGISTERED` status `PRE_REGISTERED` (line 328).
- trial_id 420: `SEC10_3_FINAL_RESULT` status `DEFERRED_BUDGET` (line 329).
- Budget: wall 217.43 / 380.0 min, CPU 12.558 / 38.0 core-h, peak RSS 1002.7 MiB, within caps = `True`.
- Historical footnote: `DCE.p INC-E01-S2-01` (new post-2023 exposure = 0).

~~~~~~~

### work/evo_pkg04_ev16_shock_v1/REPORT.md ｜ L1–130 ｜ 全文

SHA256 c32de144d7a7b7f5fc88c4bb2a9c80ca42ceec460ea966f97ec9718307cd3d43

~~~~~~~
# `LC5-EVO-D1.2 / CP-3 / Container 3C / Package 04` Report (`EV16` Big-Bar Shock)

All numbers below are rendered deterministically by `src/render_report.py` from `evidence/*.json`.

## 1. Headline Verdict & Isolation

| Card | Slot / Gate | P0 | P1 (N = 2,000) | P2 (B = 20,000) | Slot p | Family m_U |
|---|---|---|---|---|---:|---:|
| EV16 | `U_SLOT_04_EV16` / `G2` | P0_BLIND_PRECHECK_PASS | CALIBRATION_PASS | G2_SLOT_FAIL | 0.445878 | 6 |

- Trigger `D8_shock = |close_t - open_t| / ATR_24(t-1) >= 1.5`: total bars = 4424 (`long` = 2200, `short` = 2224); train `2016..2019` scorable = 1921 (`1098` `block_32`); outer `2020..2023` scorable = 2447 (`1401` `block_32`).
- U20 reconciliation: exact = `True`, rows checked = 214184, `bar_shock_d8` max rel err = 0.000, trigger mismatches = 0, dir mismatches = 0.
- Causality & symmetry: parity max err = 0.000, mirror max err = 0.000, prefix-tamper max err = 0.000, candidate clock/symbol one-hots = 0.
- Causal `5m` sub-bars inside shock bar `t`: `>=2` sub-bars = 4424 / 4424 (`15m` `CZCE.OI701` fallback = 25, missing = 0, causal violations = 0).
- Exposure: `locked_domain_open_count` = 0, `repo_other_allowed` = 0, `network_allowed_count` = 0, `trace_total_events` = 8679, `max_close_ts` = 1703862000 (`< 1704067200`).

## 2. Stage P0 Blind Precheck (`<= 2019` Y Only)

- `SUBBRANCH_05` train `2016..2019` 4-state counts: `{"0": 778, "1": 1142, "2": 0, "3": 1}`, tags: `{"0": "ACTIVE_CLASS", "1": "ACTIVE_CLASS", "2": "HOLD_RARE_SINGLE_CLASS", "3": "HOLD_RARE_SINGLE_CLASS"}`.
- Real `<= 2019` paired-difference residual ICC: `block_32` = 0.0000, `symbol_x_30d` = 0.0271, `sync_30d` = 0.0063.
- `ADV-RT-PKG03-03` `>=64`-round bisection + `128`-round confirm: `P1_delta` gamma = 0.01299 (confirm ratio = 1.0465, nom reject = 0.9766), `P1_2delta` gamma = 0.01758 (confirm ratio = 0.9984, full promo = 1.0000).
- `1%` timing x `1.25` budget extrapolation: 50.63 min.

## 3. Stage P1 Control-N3_v3 Calibration (`N = 2,000`, `seed_root = 20261216`)

| Environment | Nominal rejects | Full promotions | Mean dMacro | Mean Brier skill | Verdict |
|---|---:|---:|---:|---:|---|
| `EV16_G2_N0` | 0 | 0 | 0.00031 | -0.00229 | PASS |
| `EV16_G2_N1` | 0 | 0 | -0.00953 | -0.00482 | PASS |
| `EV16_G2_N2` | 0 | 0 | -0.00789 | -0.00590 | PASS |
| `EV16_G2_N2_step` | 0 | 0 | -0.00845 | -0.00292 | PASS |
| `EV16_G2_N3` | 0 | 0 | -0.00943 | -0.00469 | PASS |
| `EV16_G2_N4` | 0 | 0 | -0.01085 | -0.00203 | PASS |
| `EV16_G2_P1_2delta` | 2000 | 1999 | 0.08694 | 0.04151 | PASS |
| `EV16_G2_P1_delta` | 1967 | 1125 | 0.05205 | 0.02093 | PASS |
| `EV16_G2_P2_neg_ctrl` | 0 | 0 | -0.01100 | -0.00197 | PASS |

Overall P1 verdict: `CALIBRATION_PASS` (9 PASS / 0 HOLD / 0 FAIL, wall = 2342.8 s).

## 4. Stage P2 Isolated Scoring (`2020..2023`, `B = 20,000`)

- Primary `C_shock` vs `B_shock`: `Δmacro_OVR_AUC [0,1]` = 0.001514 (Bonf m=6 LB = -0.022878, max p = 0.44588); `Brier_skill` = 0.000297 (Bonf m=6 LB = -0.003594, max p = 0.42943); min active-class `ΔAUC` = 0.001099; slot p = 0.445878.
- Pure-`D-75` `C_shock_no_clock` vs `B_shock_no_clock`: `Δmacro_OVR_AUC` = 0.029775 (LB = -0.007107), `Brier_skill` = 0.001413 (LB = -0.003168).

| Gate | Result |
|---|---|
| `ambiguous_same_bar_non_flip` | PASS |
| `bonferroni_m6_lb_brier_gt_0` | FAIL |
| `bonferroni_m6_lb_macro_gt_0` | FAIL |
| `brier_skill_ge_0p020` | FAIL |
| `delta_macro_ovr_auc_ge_0p020` | FAIL |
| `loso_retention_ge_0p60` | FAIL |
| `no_active_class_drop_gt_0p010` | PASS |

| Comparison | Δmacro OVR AUC [0,1] | Brier skill | min active ΔAUC | Bonf LB macro | Bonf LB Brier |
|---|---:|---:|---:|---:|---:|
| `B_shock_vs_B_shock_no_clock` | 0.034160 | 0.003948 | 0.033247 | -0.003262 | -0.001953 |
| `B_shock_vs_U20_V1_sliced` | 0.024110 | 0.002315 | 0.023875 | -0.021875 | -0.007103 |
| `C_shock_5m_only_vs_B_shock` | 0.004764 | 0.000313 | 0.004372 | -0.016931 | -0.002635 |
| `C_shock_no_clock_vs_B_shock_no_clock` | 0.029775 | 0.001413 | 0.028498 | -0.007186 | -0.003285 |
| `C_shock_pre_only_vs_B_shock` | -0.002350 | 0.000231 | -0.002728 | -0.024496 | -0.002974 |
| `C_shock_vs_B_shock` | 0.001514 | 0.000297 | 0.001099 | -0.023568 | -0.003610 |
| `C_shock_vs_U20_V1_sliced` | 0.025624 | 0.002612 | 0.024973 | -0.020872 | -0.008088 |

- Ambiguous-same-bar sensitivity: `n_ambig_outer` = 1, `ambig_as_clean Δmacro` = 0.001442, `ambig_as_breakdown Δmacro` = 0.001586, non-flip = `True`.
- LOSO min retention = -1.8397 (`pass >= 0.60`: `False`); Calibration slopes class 0 / 1 = 0.4254 / 0.4883.
- Outer `2020..2023` 4-state counts: `{"0": 1076, "1": 1368, "2": 2, "3": 1}`.

## 5. Three Mandatory Decomposition Tables & `D1.2 §5` Adverse-Risk Diagnostic (Outer `2020..2023`)

- Outer shock denominator: total = 2499, scorable complete non-straddling = 2447, right-censored (`<32`) = 11 (0.44%), straddling = 41.

### 5.1 `first_vs_final` (4-State First-Passage & 1..8 Bar First-Wave x H32 Terminal 3-State)

| First-passage / First-wave bucket | n | UP | FLAT | DOWN | Mean r_h32 | Mean D8_entry | Mean D32 |
|---|---:|---:|---:|---:|---:|---:|---:|
| `FP:AMBIGUOUS_SAME_BAR` | 1 | 0 | 0 | 1 | -4.3426 | 5.2497 | 6.9812 |
| `FP:CLEAN_ADVANCE` | 1076 | 576 | 221 | 279 | 1.7534 | 0.6951 | 2.0064 |
| `FP:EARLY_BREAKDOWN` | 1368 | 395 | 274 | 699 | -1.0575 | 2.3838 | 4.3340 |
| `FP:UNRESOLVED_DRIFT` | 2 | 1 | 1 | 0 | 0.5076 | 0.9085 | 0.9085 |
| `FW8:MILD_CONT_0_to_1p0A` | 486 | 194 | 112 | 180 | 0.1866 | 0.9629 | 2.7410 |
| `FW8:MILD_REV_m1p0_to_0` | 479 | 156 | 122 | 201 | -0.3400 | 1.4904 | 3.4138 |
| `FW8:STRONG_CONT_ge_1p0A` | 752 | 480 | 135 | 137 | 2.9066 | 0.5926 | 1.5075 |
| `FW8:STRONG_REV_le_m1p0A` | 730 | 142 | 127 | 461 | -2.2970 | 3.2721 | 5.4735 |

### 5.2 `shock_vs_final` (Shock Intensity Tier & `D8_entry >= 1.5` Adverse Reversal x H32 Terminal 3-State)

| Bucket | n | UP | FLAT | DOWN | Mean D32 | Worst-5% D32 | Med breach bar | Med recov bar | Unrec rate (breached) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `TIER:T1_1p5_to_2p0` | 1513 | 598 | 323 | 592 | 3.2202 | 8.4786 | 4.0 | 12.0 | 0.3594 |
| `TIER:T2_2p0_to_3p0` | 760 | 303 | 137 | 320 | 3.3947 | 8.6302 | 4.0 | 10.0 | 0.3693 |
| `TIER:T3_ge_3p0` | 174 | 71 | 36 | 67 | 3.7041 | 10.4984 | 3.0 | 9.5 | 0.3431 |
| `ADV:D8_entry_ge_1p5` | 1021 | 258 | 183 | 580 | 4.9532 | 10.6086 | 4.0 | 11.0 | 0.3957 |
| `ADV:D8_entry_lt_1p5` | 1426 | 714 | 313 | 399 | 2.1314 | 6.1080 | 10.0 | 12.0 | 0.3217 |
| `ADV:DD8_peak_ge_1p5_appendix_T08` | 1516 | 488 | 288 | 740 | 4.1866 | 9.5738 | 3.0 | 11.0 | 0.3676 |
| `ADV:D8_ge_1p5_AND_term_UP_swept_winner_T07` | 258 | 258 | 0 | 0 | 2.8987 | 5.0483 | 4.0 | 11.0 | 0.0000 |

### 5.3 `path_after_peak`, Signed-Gap Conservation & `D8_entry >= 1.5` Diagnostic

| Evolution Regime (exclusive partition) | n | UP | FLAT | DOWN | Mean D32 | Worst-5% D32 | Med peak bar | Med recov bar |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| `down_then_recover` | 268 | 147 | 48 | 73 | 3.3828 | 6.5509 | 32.0 | 14.0 |
| `down_unrecovered` | 360 | 0 | 13 | 347 | 6.6198 | 11.9024 | 1.0 | n/a |
| `other_clean_or_mild` | 86 | 86 | 0 | 0 | 0.4856 | 0.9485 | 32.0 | n/a |
| `up_then_break_origin` | 1022 | 99 | 364 | 559 | 3.7387 | 8.3767 | 10.0 | 12.0 |
| `up_then_pullback_above_origin` | 711 | 640 | 71 | 0 | 1.3281 | 3.9499 | 26.0 | 10.0 |

- Signed-gap conservation (`D1.2 §5 L331`): `max|max(0, g_gap + h_post_open) - D8_entry|` = 0.000 (`n = 4419`), direct `max|(g_gap + h_post_open) - D8_entry|` (`D8_entry > 0`) = 0.000 (`n = 4339`), pass `< 1e-12` = `True`.
- `D8_entry >= 1.5` diagnostic (`DIAGNOSTIC_ONLY_NO_EXTRA_SLOT`, `m_U = 6` unchanged): base rate `pi` = 0.4086; `B_shock` `AP/pi` = 1.1196, `Q80 lift` = 1.1361; `C_shock` `AP/pi` = 1.1183 (worst yr 1.0753), `Q80 lift` = 1.1189 (worst yr 1.0079), `ΔAP` = -0.00038; action-handoff refs met = `False`.

## 6. Complete `CP-3` `m_U = 6` Master Holm / Bonferroni Table

| Slot | Card | Status | p-value | Holm rank | Holm threshold | Holm reject |
|---|---|---|---:|---:|---:|---|
| `U_SLOT_01_EV10` | `EV10` | `P1_NOT_PASS_P_EQUALS_1` | 1.000000 | 3 | 0.012500 | False |
| `U_SLOT_02_EV11` | `EV11` | `EV11_FAIL_PENDING_REVIEW` | 0.689016 | 2 | 0.010000 | False |
| `U_SLOT_03_EV14` | `EV14` | `RESERVED_CP4` | 1.000000 | 5 | 0.025000 | False |
| `U_SLOT_04_EV16` | `EV16` | `EV16_FAIL_PENDING_REVIEW` | 0.445878 | 1 | 0.008333 | False |
| `U_SLOT_05_EV13` | `EV13` | `RESERVED_CP4` | 1.000000 | 4 | 0.016667 | False |
| `U_SLOT_06_SEC10_3` | `SEC10_3` | `DEFERRED_BUDGET` | 1.000000 | 6 | 0.050000 | False |

- Non-voting / exploratory entries (`D = 3`): `U20 (MOTHER_BASELINE_ANCHOR, 0 slots), EV12 (KNOWLEDGE_ONLY, 0 slots), EV16_D8_DIAGNOSTIC (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT, 0 slots)`.

## 7. Ledger, Protected Files & Budget

- `trial_id 421`: `EV16_PRE_REGISTERED` status `PRE_REGISTERED` (line 330, pre-CP-3 & 3A+3B prefixes verified).
- `trial_id 422`: `EV16_FINAL_RESULT` status `EV16_FAIL_PENDING_REVIEW` (line 331, pre-CP-3 & 3A+3B prefixes verified).
- Budget: wall 53.85 / 380.0 min, CPU 2.6582 / 38.0 core-h, peak RSS 476.7 MiB, within all caps = `True`.
- Historical footnote: `DCE.p INC-E01-S2-01` (`new_post_2023_exposure = 0`).

~~~~~~~

### work/evo_pkg05_ev14_ev13_v1/REPORT.md ｜ L1–118 ｜ 全文

SHA256 afa9e5de3b719de4937157a0471f0cfdecfae92e367f7e40483b63d24c7b844a

~~~~~~~
# `LC5-EVO-D1.2 / D-88 CP-4 / Container 4A / Package 05` Report (`EV14` -> Conditional `EV13`)

All numbers below are rendered deterministically by `src/render_report.py` from `evidence/*.json`.

## 1. Headline Verdict & Isolation

| Card | Slot / Gate | P0 | P1 (N = 2,000) | P2 (B = 20,000) | Slot p | Family m_U |
|---|---|---|---|---|---:|---:|
| EV14 | `U_SLOT_03_EV14` / `G2` | `P0_BLIND_PRECHECK_PASS` | `CALIBRATION_PASS` | `G2_SLOT_FAIL` | 0.068097 | 6 |
| EV13 | `U_SLOT_05_EV13` / `G2` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | `NOT_RUN` | `NOT_RUN` | 1.000000 | 6 |

- `240m` parent / `60m` child pool (`< 1704067200`, `D10` `331` contracts, `STRICT_SINGLE_CONTRACT_OWN_BARS`): eligible parents = 31006 (`62012` bidirectional rows), complete-4-child parents = 20538 (`66.24%`), unique `block_8_240m` = 3880 (`35` fold-straddling dropped).
- Clock & OHLC parity: `01c` `clock_edges.parquet` rows compared = 268460 (`60m` ts mismatches = 0, `240m` as-of parent close mismatches = 0, unclosed parents intercepted = 219134); parent-child OHLC max abs err = 0.000, child-after-parent = 0, cross-contract = 0.
- Causality & symmetry: mirror max abs err = 0.000, mirror FP state mismatches = 0, prefix-tamper max abs err = 0.000, `T02 / X01` all passed = `True`, candidate delta clock/symbol one-hots = 0.
- Intrabar order diversity (eligible complete-4 parents): ordered != sorted multiset = 19693 / 20538 (`95.89%`), high-before-low = 8997, low-before-high = 8985, same-child = 2556.
- Exposure: `locked_domain_open_count` = 0, `repo_other_allowed` = 0, `network_allowed_count` = 0, `trace_total_events` = 5089 (`stage_sum` = 5089, `0` self-open delta per `ADV-RT-EV16-01`), `max_close_ts` = 1703862000 (`< 1704067200`).

## 2. Stage P0 Blind Precheck (`<= 2019` Y Only)

- `240m` `ATR60` capacity & `SUBBRANCH_05` (`2016..2019`): train scorable rows = 25584 (`17024` complete-4, `1599` `block_8_240m`), total scorable `block_8_240m` across `2016..2023` = 3835, capacity OK = `True`.
- Train `2016..2019` `H8` 4-state counts: `{"0": 8644, "1": 13717, "2": 3220, "3": 3}`; class tags: `{"0": "ACTIVE_CLASS", "1": "ACTIVE_CLASS", "2": "ACTIVE_CLASS_DISCLOSED_GE_100", "3": "HOLD_RARE_SINGLE_CLASS"}` (pre-registered primary active OVR classes `[0, 1]`; class `2` >= 100 disclosed as `[0, 1, 2]` sensitivity).
- Real `<= 2019` paired-difference residual ICC: `block_8_240m` = 0.0600, `symbol_x_30d` = 0.0106, `sync_30d` = 0.0029.
- `ADV-RT-PKG03-03` `>=64`-round bisection + `128`-round confirm: `P1_delta` gamma = 0.17813 (confirm ratio = 1.0554, nom reject = 1.0000), `P1_2delta` gamma = 0.52500 (confirm ratio = 1.0298, full promo = 1.0000).
- `1%` timing x `1.25` budget extrapolation: 97.10 min.

## 3. Stage P1 Control-N3_v3 Calibration (`N = 2,000`, `seed_root = 20261216`)

| Environment | Nominal rejects | Full promotions | Mean dMacro | Mean Brier skill | Verdict |
|---|---:|---:|---:|---:|---|
| `EV14_G2_N0` | 20 | 0 | -0.00008 | -0.00011 | PASS |
| `EV14_G2_N1` | 18 | 0 | -0.00041 | -0.00014 | PASS |
| `EV14_G2_N2` | 17 | 0 | -0.00048 | -0.00020 | PASS |
| `EV14_G2_N2_step` | 19 | 0 | -0.00044 | -0.00010 | PASS |
| `EV14_G2_N3` | 18 | 0 | -0.00059 | -0.00016 | PASS |
| `EV14_G2_N4` | 24 | 0 | -0.00048 | -0.00011 | PASS |
| `EV14_G2_P1_2delta` | 2000 | 2000 | 0.04127 | 0.07667 | PASS |
| `EV14_G2_P1_delta` | 2000 | 1052 | 0.02177 | 0.02062 | PASS |
| `EV14_G2_P2_neg_ctrl` | 21 | 0 | -0.00034 | -0.00008 | PASS |

Overall P1 verdict: `CALIBRATION_PASS` (9 PASS / 0 HOLD / 0 FAIL, wall = 4494.8 s).

## 4. Stage P2 Isolated Scoring (`2020..2023`, `H8` Unique Primary)

- Outer `H8` scorable endpoints = 35688 (`23544` complete-4-child, `12144` fallback-to-`B0_parent` with max abs diff `C_240 - B_240` = 0.000); unique `block_8_240m` = 2236; 4-state counts = `{"0": 12530, "1": 19384, "2": 3774, "3": 0}`.

### 4.1 Paired Block Bootstrap Comparisons (`B = 20,000`, conservative 3-scheme `block_8_240m / symbol_x_30d / sync_30d`, Bootstrap SE / bounds — `ADV-RT-EV16-03`)

| Comparison (Bootstrap B = 20,000) | Δmacro OVR AUC [0,1] | Bonf m=6 LB macro (Boot) | Max p macro (Boot) | Brier skill (4-state) | Bonf m=6 LB Brier (Boot) | Max p Brier (Boot) |
|---|---:|---:|---:|---:|---:|---:|
| `primary_full_C_240_vs_B_240` | 0.002280 | -0.001392 | 0.06810 | 0.000393 | -0.000261 | 0.05875 |
| `complete4_subset_C_240_vs_B_240` | 0.003377 | -0.002614 | 0.08895 | 0.000601 | -0.000499 | 0.08535 |
| `u20_aligned_full_C_240_vs_B_240` | 0.002305 | -0.001339 | 0.05480 | -0.000303 | -0.001817 | 0.85221 |
| `multiset_value_full_B_240_vs_B0_parent` | 0.000828 | -0.001583 | 0.20459 | -0.000112 | -0.000800 | 0.70236 |

| EV14 G2 Promotion Gate | Result |
|---|---|
| `ambiguous_same_bar_non_flip` | PASS |
| `bonferroni_m6_lb_brier_gt_0` | FAIL |
| `bonferroni_m6_lb_macro_gt_0` | FAIL |
| `brier_skill_ge_0p020` | FAIL |
| `delta_macro_ovr_auc_ge_0p020` | FAIL |
| `full_pool_and_complete4_subset_consistent` | PASS |
| `loso_retention_ge_0p60` | PASS |
| `no_active_class_drop_gt_0p010` | PASS |

### 4.2 Ablations & Parallel Horizon Diagnostics (`analytic cluster SE` bounds — `ADV-RT-EV16-03`, non-voting)

| Comparison (analytic cluster SE) | Active classes | Δmacro OVR AUC | Brier skill | min active ΔAUC | Bonf LB macro (analytic SE) | Bonf LB Brier (analytic SE) |
|---|---|---:|---:|---:|---:|---:|
| `complete4_C_240_vs_B_240` | `[0, 1]` | 0.003377 | 0.000601 | 0.003221 | -0.002946 | -0.000549 |
| `full_B_240_vs_B0_parent` | `[0, 1]` | 0.000828 | -0.000112 | 0.000534 | -0.001700 | -0.000852 |
| `full_C_240_vs_B0_parent` | `[0, 1]` | 0.003108 | 0.000282 | 0.002987 | -0.000743 | -0.000683 |
| `full_C_240_vs_B_240` | `[0, 1]` | 0.002280 | 0.000393 | 0.002107 | -0.001528 | -0.000264 |
| `full_C_240_vs_B_240_3class_012_sensitivity` | `[0, 1, 2]` | 0.001643 | 0.000393 | 0.000369 | -0.000953 | -0.000264 |
| `u20_aligned_B_240_vs_B0_parent` | `[0, 1]` | 0.000787 | -0.000049 | -0.000019 | -0.001324 | -0.000722 |
| `u20_aligned_C_240_vs_B_240` | `[0, 1]` | 0.002305 | -0.000303 | 0.002091 | -0.001380 | -0.001739 |
| `H4_parallel_diagnostic:C_240_vs_B_240` | `[0, 1]` | 0.000704 | 0.000197 | 0.000475 | -0.001338 | -0.000399 |
| `H32_parallel_diagnostic:C_240_vs_B_240` | `[0, 1]` | 0.005749 | 0.000581 | 0.005384 | -0.003957 | -0.000285 |

- Ambiguous-same-bar sensitivity: `n_ambig_outer_h8` = 0, `ambig_as_clean` = 0.002280, `ambig_as_breakdown` = 0.002280, non-flip = `True`.
- LOSO min retention = 0.8662 (`pass >= 0.60`: `True`); Calibration slopes class 0 / 1 / 2 = 1.0498 / 1.0974 / 1.3223.

## 5. Intra-Horizon `60m` Lead-Lag Diagnostic (`evidence/lead_lag.json`, non-voting)

- First-touch `60m` child timing within `H8`: hit rows = 31914 / 35688, median `60m` children in `H8` = 24.0, median first-touch child = 7.0 (`Q25` = 4.0, `Q75` = 13.0), touched by child `4 / 8 / 16` = `26.6% / 49.0% / 75.2%`.

| Landmark `k` (closed `60m` bars) | Still unresolved | Raw disp_k AUC (cls 0) | Raw disp_k AUC (cls 1) | Order+disp vs disp+age Δmacro (analytic SE) | Brier skill (analytic SE) |
|---|---:|---:|---:|---:|---:|
| `k_16_60m_bars` | 8836 | 0.7631 | 0.7642 | n/a | n/a |
| `k_1_60m_bars` | 33069 | 0.6671 | 0.6650 | 0.000388 | 0.000745 |
| `k_2_60m_bars` | 31381 | 0.6900 | 0.6854 | 0.000456 | 0.000822 |
| `k_4_60m_bars` | 26211 | 0.7244 | 0.7162 | 0.000146 | 0.000450 |
| `k_8_60m_bars` | 18194 | 0.7405 | 0.7379 | -0.000268 | -0.000081 |

## 6. Step `4A-2`: `EV13` Hard Conditional Gate & Complete `CP-4` `m_U = 6` Final Holm Table

- `EV13` (`U_SLOT_05_EV13`) conditional gate (`D1.2 §2.3 & §5`): verified upstream `U` positives among `{EV10, EV11, EV14}` = 0 -> `ev13_unlocked` = `False`, status = `DEFERRED_NO_UPSTREAM_U_POSITIVE`, `p = 1.000000` (`slot 5` preserved, `m_U = 6` never shrunk).

| Slot | Card | Status | p-value | Holm rank | Holm threshold | Holm reject |
|---|---|---|---:|---:|---:|---|
| `U_SLOT_01_EV10` | `EV10` | `P1_NOT_PASS_P_EQUALS_1` | 1.000000 | 4 | 0.016667 | False |
| `U_SLOT_02_EV11` | `EV11` | `EV11_FAIL_PENDING_REVIEW` | 0.689016 | 3 | 0.012500 | False |
| `U_SLOT_03_EV14` | `EV14` | `EV14_FAIL_PENDING_REVIEW` | 0.068097 | 1 | 0.008333 | False |
| `U_SLOT_04_EV16` | `EV16` | `EV16_FAIL_PENDING_REVIEW` | 0.445878 | 2 | 0.010000 | False |
| `U_SLOT_05_EV13` | `EV13` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | 1.000000 | 5 | 0.025000 | False |
| `U_SLOT_06_SEC10_3` | `SEC10_3` | `DEFERRED_BUDGET` | 1.000000 | 6 | 0.050000 | False |

- Non-voting / exploratory entries (`D = 4`): `U20 (MOTHER_BASELINE_ANCHOR, 0 slots), EV12 (KNOWLEDGE_ONLY, 0 slots), EV16_D8_DIAGNOSTIC (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT, 0 slots), EV14_LEAD_LAG_H4_H32_DIAGNOSTIC (DIAGNOSTIC_ONLY_NO_EXTRA_SLOT, 0 slots)`.

## 7. Ledger, Protected Files & Budget

- `trial_id 423`: `EV14_PRE_REGISTERED` status `PRE_REGISTERED` (line 332, pre-CP-3 & pre-4A `331`-line prefixes verified).
- `trial_id 424`: `EV14_FINAL_RESULT` status `EV14_FAIL_PENDING_REVIEW` (line 333, pre-CP-3 & pre-4A `331`-line prefixes verified).
- `trial_id 425`: `EV13_CONDITIONAL_GATE_EVALUATED` status `DEFERRED_NO_UPSTREAM_U_POSITIVE` (line 334, pre-CP-3 & pre-4A `331`-line prefixes verified).
- `trial_id 426`: `EV13_FINAL_RESULT` status `DEFERRED_NO_UPSTREAM_U_POSITIVE` (line 335, pre-CP-3 & pre-4A `331`-line prefixes verified).
- Budget: wall 105.73 / 380.0 min, CPU 5.0808 / 38.0 core-h, peak RSS 491.6 MiB, within all caps = `True`.
- Historical footnote: `DCE.p INC-E01-S2-01` (`new_post_2023_exposure = 0`).

~~~~~~~

### work/evo_x20_handoff_bridge_v1/REPORT.md ｜ L1–90 ｜ 全文

SHA256 cb7d6458b8aaff7ac3d011a2ad88ca923fac0330036942b315dc7663dc402961

~~~~~~~
# Container 4C (`X20`: Dual-Track Read-Only Handoff Bridge · `G3`) — Formal Verification Report

- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4C / X20 (Dual-Track Read-Only Handoff Bridge · G3)` | **Protocol ID:** `LC5-EVO-D1.2-CP4-4C-X20-HANDOFF-BRIDGE-V1`
- **Exclusive Directory:** `work/evo_x20_handoff_bridge_v1/` | **Gate:** `G3` | **Data Lock:** `D10` (`< 1704067200` Shanghai)
- **Track A (Pure `U` Discovery -> `X20`):** **`NONE_QUALIFIED_KNOWLEDGE_ONLY`** (`0/8` cross-route union `|D|` Holm rejected; `0/6` `m_U` slots passed; `0` forced `G3` on failed `U` models)
- **Track B (Frozen Baseline Control `A2_SB1_MainTF` `60m`):** **`P1_CALIBRATION_FAIL_NO_UNBLIND`** -> **`promotion_eligibility = DIAGNOSTIC_CONTROL_ONLY_NO_PROMOTION`** (`P1 = CALIBRATION_FAIL`, `p2_unblinding_authorized = False`, `0` outer `2020..2023` `G3` unblinding)
- **One-Way Read-Only Handoff to `4D / EV21` (`D1.2 §6 L368`):** `permitted = True` | **Ceiling:** **`DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN`** | **Next Authority:** `NEXT_NONE`
- **Historical Footnote:** `DCE.p` retains `INC-E01-S2-01` (`x20_new_post_2023_exposure = 0`).

---

## 1. Cross-Route Discovery Union Ledger (`|D| = 8`, Holm FWER <= 0.05)

| Source | Route | Checkpoint | Gate | Voting Slots | Status | Union `p` | Holm Threshold | Holm Reject | Source SHA12 |
| :--- | :--- | :--- | :--- | :---: | :--- | :---: | :---: | :---: | :--- |
| `E02` | `Legacy_R2_Denominator` | Pre-CP1 (Accepted @ 04f6061d) | `G1` | `1` | `HOLD_UNDERPOWERED` | `1.000000` | `0.012500` | `False` | `7a77d7187d6a` |
| `E03` | `Legacy_R2_World_FirstPassage` | Pre-CP1 (Accepted @ 271e8a54) | `G1` | `1` | `STOP_CONFIG` | `0.869807` | `0.010000` | `False` | `8714b56f276b` |
| `U20` | `Pure_U_Mother_Anchor` | CP-3 / 3A | `ANCHOR_ONLY` | `0` | `MOTHER_ANCHOR` | `N/A (0 slots)` | `N/A` | `NON_VOTING` | `5a3d51892765` |
| `EV10` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `G1` | `1` | `P1_CALIBRATION_FAIL_NO_UNBLIND` | `1.000000` | `0.016667` | `False` | `9a62bf6e8a1b` |
| `EV11` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `G2` | `1` | `G2_SLOT_FAIL` | `0.689016` | `0.008333` | `False` | `f8929cfce5e4` |
| `EV12` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `KNOWLEDGE_ONLY` | `0` | `KNOWLEDGE_ONLY` | `N/A (0 slots)` | `N/A` | `NON_VOTING` | `6e1131d10d00` |
| `EV16` | `Pure_U_Evolution` | CP-3 / 3C (Pkg 04) | `G2` | `1` | `G2_SLOT_FAIL` | `0.445878` | `0.007143` | `False` | `96a6d812c04c` |
| `SEC10_3` | `Pure_U_Evolution` | CP-3 / 3B (Pkg 03) | `G1` | `1` | `DEFERRED_BUDGET` | `1.000000` | `0.050000` | `False` | `8e909efe7ff3` |
| `EV14` | `Pure_U_Evolution` | CP-4 / 4A (Pkg 05) | `G2` | `1` | `G2_SLOT_FAIL` | `0.068097` | `0.006250` | `False` | `448740332e37` |
| `EV13` | `Pure_U_Evolution` | CP-4 / 4A (Pkg 05) | `G2` | `1` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | `1.000000` | `0.025000` | `False` | `28cd0d1a80b0` |

- **Authoritative Union Verdict:** `0 / 8` rejected (`Bonferroni first-slot alpha = 0.006250`; smallest `p` is `EV14 = 0.068097 > 0.006250`). Superseded CP-3 / 4A partial snapshots are segregated under `discovery_union_D.json -> historical_partial_snapshots` (`ADV-RT-EV16-02`).

---

## 2. Track B Frozen Episode Substrate & Blind Capacity Audit (`A2_SB1_MainTF` `60m`)

- **EV03 Reconciliation:** `60m` signals = `9065` -> fillable = `9022` -> accepted = `1792` (`100%` exact join to `U20` mother pool & `EV03` ledger; `max |O1_u20 - entry_px_raw| = 0.000000`).
- **Non-Overlapping `32`-Bar Cooled Episodes (`2016..2023`):** `1088` total cooled episodes (`1073` `H32+4` purged complete); `.gitignore`-excluded local file `work/evo_x20_handoff_bridge_v1/d_only_local/x20_frozen_episodes.parquet` (`234715` bytes, SHA-256 `0c8cc0ca4b0e0f5f11117d623f4a6edb9d977ab0c2bddf97ec8f7e9306d5ddb4`, NOT in Git or zip).
- **Episode Retention Hygiene (Train `<= 2019` Audited):** `494` total cooled (`7` immediate-stop `T09`, `374` losing trades, `7` long-hold `time_48_bars / rollover` retained; ZERO survivorship filtering).
- **Outer `2020..2023` Blind Capacity (`D1.2 §3.4`):** `2020=130`, `2021=156`, `2022=132`, `2023=164` -> total purged = `582` (`min_year = 130 >= 100 >= 30`, `total >= 200`, `G4 = True`, `G3 = True`); clusters = `582` episodes / `347` `sym x 30d` / `50` `sync_30d`.

---

## 3. `P0` Blind Precheck & `P1` `Control-N3_v3` `G3` Calibration (`N = 2000` Rounds)

- **`P0` Precheck (`<= 2019` Only):** `verdict = P0_BLIND_PRECHECK_PASS`, `sigma_tot = 4.0997 ATR60`, `DEFF_sync30d = 1.3496`, projected `SE_sync30d = 0.1974 ATR60`, projected `MDE(80%) = 0.4909 ATR60` (`9.82x` target `delta = +0.05 ATR60`). `1%` pilot (`20` rounds x `1.25`) projected `1.74 s` wall (`within_budget = True`). Bisection used `64` rounds/iter + `128`-round confirm (`ADV-RT-PKG03-03`).

| Environment | Binding | Target `delta` | Calibrated `gamma` | Mean `Delta r_H` | Empirical SD | Mean Analytic `SE_cons` | Nominal `k / 2000` | Wilson 95%% CI | Full-Gate `k` | Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `X20_G3_N0` | `True` | `+0.0000` | `+0.0000` | `-0.0092` | `0.1687` | `0.1773` | `65` | `[0.0256, 0.0412]` | `57` | **`PASS`** |
| `X20_G3_N1` | `True` | `+0.0000` | `+0.0000` | `+0.0017` | `0.1719` | `0.1777` | `73` | `[0.0291, 0.0456]` | `59` | **`PASS`** |
| `X20_G3_N2` | `True` | `+0.0000` | `+0.0000` | `-0.0042` | `0.2019` | `0.1997` | `108` | `[0.0449, 0.0648]` | `96` | **`PASS`** |
| `X20_G3_N2_step` | `True` | `+0.0000` | `+0.0000` | `-0.0029` | `0.2191` | `0.2152` | `98` | `[0.0404, 0.0594]` | `81` | **`PASS`** |
| `X20_G3_N3_v3A` | `True` | `+0.0000` | `+0.0000` | `+0.0021` | `0.2721` | `0.2654` | `108` | `[0.0449, 0.0648]` | `106` | **`PASS`** |
| `X20_G3_N3_v3B` | `True` | `+0.0000` | `+0.0000` | `-0.0256` | `0.2685` | `0.2662` | `73` | `[0.0291, 0.0456]` | `69` | **`PASS`** |
| `X20_G3_N4_drift` | `True` | `+0.0000` | `+0.0000` | `+0.0019` | `0.2030` | `0.2005` | `90` | `[0.0368, 0.0550]` | `66` | **`PASS`** |
| `X20_G3_P1_2delta` | `True` | `+0.1000` | `+0.1000` | `+0.1024` | `0.2006` | `0.1997` | `239` | `[0.1060, 0.1345]` | `212` | **`FAIL`** |
| `X20_G3_P1_delta` | `True` | `+0.0500` | `+0.0499` | `+0.0472` | `0.2009` | `0.1994` | `152` | `[0.0652, 0.0884]` | `127` | **`FAIL`** |
| `X20_G3_P1_mde_sanity` | `False` | `+0.5500` | `+0.5400` | `+0.5408` | `0.2023` | `0.2000` | `1703` | `[0.8352, 0.8664]` | `1651` | **`PASS`** |
| `X20_G3_P2_neg` | `True` | `-0.0500` | `-0.0500` | `-0.0478` | `0.1991` | `0.1998` | `53` | `[0.0203, 0.0345]` | `43` | **`PASS`** |

- **`P1` Overall Verdict:** **`CALIBRATION_FAIL`** (`8` binding PASS, `0` HOLD, `2` FAIL: `X20_G3_P1_delta, X20_G3_P1_2delta`; `p2_unblinding_authorized = False`). All `8/8` null & negative-control environments cleared FP `<= 126 / 2,000`, and informational `X20_G3_P1_mde_sanity` cleared `1703 / 2,000 >= 1,636`, proving the harness is accurately calibrated and underpowering at `delta = +0.05` / `2delta = +0.10 ATR60` is genuine statistical physics.

---

## 4. Train `<= 2019` Blind Diagnostics (`Bootstrap SE` vs `Analytic Cluster SE` · `ADV-RT-EV16-03`)

### SE Methodology Distinction (`ADV-RT-EV16-03`)
- **Bootstrap SE (`B = 20,000` paired block resampling):** Stratified by year with replacement over clusters inside `train <= 2019` (`episode`, `sym_x_30d`, `sync_30d`).
- **Analytic Cluster SE (finite-cluster `G/(G-1)` sandwich):** Closed-form cluster sum-of-squares variance of the 4-year equal-weighted mean inside `train <= 2019`.
- **Outer `2020..2023` `G3` Evaluation:** **`BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND`** (`0` outer outcomes unblinded).

| Metric (Train `<= 2019` Only) | Cluster Level | Clusters | Point `Delta r_H` | Bootstrap SE (`B=20,000`) | Analytic Cluster SE | Bootstrap 1-Sided 95%% LB | Bootstrap `p` |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| Next-Open Net `2t` vs `1,000` Matched Random | `episode` | `491` | `-0.0647` | `0.1841` | `0.1840` | `-0.3634` | `0.6419` |
| Next-Open Net `2t` vs `1,000` Matched Random | `sym_x_30d` | `280` | `-0.0647` | `0.1739` | `0.1769` | `-0.3526` | `0.6482` |
| Next-Open Net `2t` vs `1,000` Matched Random | `sync_30d` | `52` | `-0.0647` | `0.2003` | `0.2078` | `-0.3945` | `0.6211` |
| Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random | `episode` | `491` | `-0.0584` | `0.1832` | `0.1839` | `-0.3552` | `0.6237` |
| Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random | `sym_x_30d` | `280` | `-0.0584` | `0.1752` | `0.1761` | `-0.3479` | `0.6389` |
| Zero-Cost `WORLD_CLOSE` vs `1,000` Matched Random | `sync_30d` | `52` | `-0.0584` | `0.2015` | `0.2056` | `-0.3887` | `0.6112` |

- **Train `<= 2019` `1,000` Matched Random Streams (`seed_root = 20261216`):** Track B 4-yr mean net `2t` = `+0.0418 ATR60`, random mean = `+0.1064 ATR60` (stream SD `0.1533`), `Delta = -0.0647 ATR60`, Monte Carlo perm `p = 0.6394`.
- **Train `2018..2019` Inner-OOF Frozen `V1` Matched-Rate Control (`n = 246`):** Track B 2-yr mean net `2t` = `+0.0065`, `V1` matched-rate = `-0.0611`, `Delta(Track B - V1) = +0.0677 ATR60`.
- **`D-85` Compatibility Table (Diagnostic Only · Train `<= 2019`, Pure `ATR14` Minus `2t`, Zero `stop_dist R` Mixing):** `n = 494` mapped train episodes, mean = `+3.2384 ATR14`, median = `+2.3995 ATR14`; outer `2020..2023` status = `BLOCKED_P1_CALIBRATION_FAIL_NO_UNBLIND`.

---

## 5. Isolation, Ledger Integrity, Protection & Budget Audit

- **Upstream Bindings:** `fill_bridge_g0_sha = 46b51ca49d0d79b9209d38f0827232f1e327f962c9274602d952433f1ce145c2` | `ev30_capability_sha = 31c7788cf6bf6899d8f76cf9eb70253e077b29109c27bd475530a05e61a57bd7`.
- **Isolation & Trace (`ADV-RT-PKG03-02` & `ADV-RT-EV16-01`):** `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `trace_total_events = 2019`, `stage_sum = 2019` (`delta = 0`), `max_close_ts_shanghai = 1703675700 < 1704067200`.
- **Fold Purge Hygiene:** `outer_fold_unblinded = False`, `purge_buffer_bars = 4`, `h32_complete_and_purged_outer = 582`.
- **Append-Only Ledger (`runs/evolution_ledger.jsonl`):** Appended `2` rows (`trial_id = 427:X20_PRE_REGISTERED, 428:X20_FINAL_RESULT`); pre-4C `335` lines / `232,902` B prefix `100%` byte-identical (`verified = True`).
- **Budget (`M` Tier `240.00 min / 16.0000 core-h`):** Builder wall = `14.7353 / 120.00 min` (measured script execution `0.2687 min`), CPU = `0.004478 / 8.00 core-h`, peak RSS = `186.42 MiB`, `within_all_caps = True`.
~~~~~~~

### work/evo_pkg06_ev21_exit_v1/REPORT.md ｜ L1–125 ｜ 全文

SHA256 ab4096b943c9479702e666619fc61c6967c73029cb37af6f5caf6b29ad4f0568

~~~~~~~
# Container 4D / Package 06 (`EV21` Fixed-Entry Adaptive Exit vs Hold · `G4` · `m_action = 12`) — Final Report

- **Protocol ID:** `LC5-EVO-D1.2-CP4-4D-PKG06-EV21-EXIT-V1`
- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4D / Package 06 / EV21 (Fixed-Entry Adaptive Exit vs Hold · G4 · m_action = 12)`
- **Inherited Ceiling (`4C X20`):** `DIAGNOSTIC_OR_KNOWLEDGE_CAP_PENDING_PARENT_SIGN` (`route_d_production_promotion_claimed = False`)
- **Action Family Size:** `m_action = 12` (`alpha / m_action = 0.004167`; NEVER shrunk below `12`)
- **Dual `P1` Calibration Verdict:** `CALIBRATION_FAIL` (Suite 1 Sequential False-Exit = `CALIBRATION_PASS`; Suite 2 `Control-N3_v3` `G4` = `CALIBRATION_FAIL`)
- **Outer `2020..2023` Unblinded:** `False` (`p2_unblinding_authorized = False`)
- **EV21 Final Status:** `EV21_P1_CALIBRATION_FAIL_NO_UNBLIND` (`ev21_slot_p_value = 1.0000`)
- **SEC10_6_3_4 Status:** `DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632` (preserved at `p = 1.0` inside `m_action = 12`)
- **Upstream Bindings:** `x20_frozen_episodes = 0c8cc0ca4b0e` | `fill_bridge_g0 = 46b51ca49d0d` | `ev30_capability = 31c7788cf6bf`
- **Next Authority:** `NEXT_NONE (pending local RedTeam & Cloud Gemini CP-4 review)`

---

## 1. Executive Verdict & Hard-Gate Diagnosis

Dual P1 hard gate stopped before outer 2020..2023 unblinding (outer_2020_2023_unblinded=False). Suite 1 (Sequential False-Exit Gate, N=2000) verdict=CALIBRATION_PASS (hits: N0=91, N1=66, N2_slow_start=0, P1_exhaustion=1776). Suite 2 (Full-Pipeline Control-N3_v3 G4 at delta=0.02 R_ref, m_action=12) verdict=CALIBRATION_FAIL: at train empirical paired dispersion sigma=0.6765 R_ref and DEFF_sync30d=1.0000 on N_outer=582 episodes, projected MDE(80%, alpha/12) is 0.0976 R_ref (4.9x target delta=0.02); observed Suite 2 power is P1_delta=33/2000 and P1_2delta=154/2000 (< 1,636 threshold), while informational MDE_sanity (target=0.1317 R_ref) cleared 1821/2000, proving the harness is valid and the stop is genuine finite-sample underpower at delta=0.02 R_ref.

- **Mother Pool & EV03 Parity:** `1088` frozen X20 episodes (`494` train all / `491` train purged; `594` outer all / `582` outer purged: `2020=130, 2021=156, 2022=132, 2023=164`); **`1088/1088` exact EV03 E1 exit-reason matches** (`max_exit_px_diff = 0.000000`, `max_net_pnl_cny_diff = 0.000000`), `26` immediate passive stop-out (`T09`) train episodes retained with `0` actionable bars, and `0.0` max mirror-symmetry discrepancy across `50` EV10 checks.
- **Isolation, Cutoff & Ledger Integrity:** `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `max_close_ts_shanghai = 1703675700 < 1704067200`, `trace_total_events = 2465 == stage_audit_sum = 2465` (`delta = 0`), `builder_unauthorized_edits = 0` (`core_v1 = 11/11`, external concurrent `AGENTS.md` Rule 9 edit documented in `INCIDENT.md` with `0` builder opens), `DCE.p INC-E01-S2-01` retained (`ev21_new_post_2023_exposure = 0`).

---

## 2. Pre-Frozen Action Family Manifest (`m_action = 12`)

| Slot ID | Card | Gate | Status | p-value | Holm Threshold | Holm Reject |
| :--- | :--- | :---: | :--- | ---: | ---: | :---: |
| `ACT_01_EV20` | `EV20` | `G4` | `STOPPED_BY_EV16_RISK_GATE` | 1.000000 | 0.004167 | `False` |
| `ACT_02_EV21` | `EV21` | `G4` | `STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND` | 1.000000 | 0.004545 | `False` |
| `ACT_03_EV32` | `EV32` | `G4` | `STOPPED_BY_EV16_RISK_GATE` | 1.000000 | 0.006250 | `False` |
| `ACT_04_EV22` | `EV22` | `G4` | `STOPPED_BY_EV16_RISK_GATE` | 1.000000 | 0.005000 | `False` |
| `ACT_05_EV31` | `EV31` | `G4` | `RESERVED_PHASE2` | 1.000000 | 0.005556 | `False` |
| `ACT_06_EV33` | `EV33` | `G4` | `RESERVED_PHASE2` | 1.000000 | 0.007143 | `False` |
| `ACT_07_EV35` | `EV35` | `G4` | `RESERVED_PHASE2` | 1.000000 | 0.008333 | `False` |
| `ACT_08_EV36` | `EV36` | `G4_G6` | `RESERVED_PHASE2` | 1.000000 | 0.010000 | `False` |
| `ACT_09_SEC10_6_1` | `SEC10_6_1` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.012500 | `False` |
| `ACT_10_SEC10_6_2` | `SEC10_6_2` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.016667 | `False` |
| `ACT_11_SEC10_6_3` | `SEC10_6_3` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.025000 | `False` |
| `ACT_12_SEC10_6_4` | `SEC10_6_4` | `G4` | `BLOCKED_OR_DEFERRED_PREREQ` | 1.000000 | 0.050000 | `False` |

---

## 3. Dual `P1` Calibration (`N = 2,000`, `seed_root = 20261216`)

### 3.1 Suite 1 — Sequential False-Exit Gate (`D1.2 §6 L393`, `first_alarm_null` Table)

| Environment | Kind | Hit / 2,000 | Rate | Wilson 95% CI | Fallback-to-E1 | Mean Test Gain | Mean Top-5% Ret | Verdict |
| :--- | :---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `EV21_SEQ_N0_zero_drift` | `SEQ_NULL` | 91 | 0.0455 | [0.0372, 0.0555] | 1581 | -0.0051 | 1.0000 | **PASS** |
| `EV21_SEQ_N1_clustered_vol` | `SEQ_NULL` | 66 | 0.0330 | [0.0260, 0.0418] | 1611 | -0.0052 | 1.0000 | **PASS** |
| `EV21_SEQ_N2_slow_start_pos` | `SEQ_NULL` | 0 | 0.0000 | [0.0000, 0.0019] | 1999 | +0.0000 | 1.0000 | **PASS** |
| `EV21_SEQ_P1_exhaustion_pos` | `SEQ_POWER` | 1776 | 0.8880 | [0.8734, 0.9011] | 202 | +0.3502 | 0.9691 | **PASS** |

### 3.2 Suite 2 — Full-Pipeline `Control-N3_v3` `G4` Calibration (`delta = 0.02 R_ref`, `m_action = 12`)

- **Blind Power Projection (Strictly Train `<= 2019` Residual Dispersion + Blind Outer `N = 582` Geometry):** `sigma_delta = 0.6765 R_ref`, Analytic Cluster SE (train `sync30d`) = `0.0416`, `DEFF_sync30d = 1.0000`, projected outer `se_sync30d = 0.0280`, **`MDE(80%, alpha/12) = 0.0976 R_ref`** (`4.9x` target `delta = 0.02`), single-slot `MDE(80%, alpha=0.05) = 0.0697 R_ref`.

| Environment | Kind | Binding | Target Delta | Gamma | Reject (m=12) | Wilson 95% CI | Reject (alpha=0.05) | Mean Delta | Analytic Cluster SE (cons) | Verdict |
| :--- | :---: | :---: | ---: | ---: | ---: | :---: | ---: | ---: | ---: | :---: |
| `EV21_G4_N0` | `NULL` | `True` | +0.0000 | +0.0000 | 7 / 2000 | [0.0017, 0.0072] | 94 / 2000 | -0.0008 | 0.0293 | **PASS** |
| `EV21_G4_N1` | `NULL` | `True` | +0.0000 | +0.0000 | 7 / 2000 | [0.0017, 0.0072] | 118 / 2000 | +0.0001 | 0.0293 | **PASS** |
| `EV21_G4_N2` | `NULL` | `True` | +0.0000 | +0.0000 | 4 / 2000 | [0.0008, 0.0051] | 98 / 2000 | -0.0003 | 0.0314 | **PASS** |
| `EV21_G4_N2_step` | `NULL` | `True` | +0.0000 | +0.0000 | 12 / 2000 | [0.0034, 0.0105] | 95 / 2000 | -0.0006 | 0.0339 | **PASS** |
| `EV21_G4_N3_v3A` | `NULL` | `True` | +0.0000 | +0.0000 | 9 / 2000 | [0.0024, 0.0085] | 114 / 2000 | +0.0003 | 0.0420 | **PASS** |
| `EV21_G4_N3_v3B` | `NULL` | `True` | +0.0000 | +0.0000 | 10 / 2000 | [0.0027, 0.0092] | 128 / 2000 | +0.0018 | 0.0422 | **PASS** |
| `EV21_G4_N4_drift` | `NULL` | `True` | +0.0000 | +0.0000 | 9 / 2000 | [0.0024, 0.0085] | 100 / 2000 | +0.0000 | 0.0314 | **PASS** |
| `EV21_G4_P2_neg` | `NEG_CTRL` | `True` | -0.0200 | -0.0200 | 2 / 2000 | [0.0003, 0.0036] | 25 / 2000 | -0.0203 | 0.0313 | **PASS** |
| `EV21_G4_P1_delta` | `POWER` | `True` | +0.0200 | +0.0150 | 33 / 2000 | [0.0118, 0.0231] | 252 / 2000 | +0.0156 | 0.0313 | **FAIL** |
| `EV21_G4_P1_2delta` | `POWER` | `True` | +0.0400 | +0.0381 | 154 / 2000 | [0.0661, 0.0895] | 653 / 2000 | +0.0380 | 0.0313 | **FAIL** |
| `EV21_G4_P1_mde_sanity` | `POWER_SANITY` | `False` | +0.1317 | +0.1317 | 1821 / 2000 | [0.8972, 0.9222] | 1977 / 2000 | +0.1321 | 0.0313 | **PASS** |

---

## 4. Mandatory 6 Dedicated `EV21` Tables + `§10.7` Efficiency Table (`Train <= 2019` Blind Diagnostics; Outer `2020..2023` = `LOCKED_BY_P1_STOP`)

### 4.1 `hold_pairs` Summary (Train `<= 2019`, `n_purged = 491`, `n_actionable_rows = 3419`)
- Overall mean `Y_hold(t)` (`1t` primary) = `-0.0142 R_ref` (`std = 0.7179`), (`2t` stress) = `-0.0142 R_ref`; episode weight sum check = `467.00` (actionable episodes).

### 4.2 `kappa_selection` (`C_ev21` `1t` Primary Inner-OOF `2018..2019`, `best_lambda = 1000.0`, `MSE = 0.3604`)

| Kappa (R_ref) | Triggered / 246 | Trigger Rate | Mean Cand R (1t) | Mean E1 R (1t) | Gain vs E1 | Top-5% Retention | Meets >= 90% |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | :---: |
| 0.00 | 239 | 0.9715 | -0.0219 | +0.0257 | -0.0476 | 0.0890 | `False` |
| 0.05 | 238 | 0.9675 | -0.0197 | +0.0257 | -0.0454 | 0.0890 | `False` |
| 0.10 | 212 | 0.8618 | -0.0276 | +0.0257 | -0.0533 | 0.0910 | `False` |
| 0.20 | 12 | 0.0488 | +0.0288 | +0.0257 | +0.0031 | 1.0000 | `True` |
| 0.30 | 0 | 0.0000 | +0.0257 | +0.0257 | +0.0000 | 1.0000 | `True` |

### 4.3 `live_prefix_replay` — 7-Comparator Paired Comparison (`Train Inner-OOF 2018..2019`, `1t` Primary)

- **Uncertainty Column Convention (`ADV-RT-EV16-03`):** Table reports BOTH **Bootstrap SE** (`B = 2,000` 3-scheme conservative max across episode / `sym30d` / `sync30d`) AND **Analytic Cluster SE** (finite-cluster `G/(G-1)` conservative max) in separate explicit columns.
- **Natural `E1` > `H32` Diff Audit (Train Purged):** `5` episodes exited naturally after bar `32`; mean `(E1_natural - E1_H32)` = `+0.0009 R_ref` (`max_abs = 0.7280`).

| Comparator (`C_ev21 - B`) | Mean Delta (1t) | Bootstrap SE (cons) | Analytic Cluster SE (cons) | Sim LB (alpha/12) | 1-Sided p (cons) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `E1` | +0.0031 | 0.0062 | 0.0064 | -0.0164 | 0.2939 |
| `B_age_end` | +0.0027 | 0.0064 | 0.0064 | -0.0175 | 0.3263 |
| `B_no_ev10` | +0.0029 | 0.0064 | 0.0064 | -0.0183 | 0.3078 |
| `R_age_hash` | +0.0032 | 0.0087 | 0.0088 | -0.0203 | 0.3628 |
| `A32_be_prot` | +0.0025 | 0.0263 | 0.0263 | -0.0636 | 0.4748 |
| `A34_fixed8` | +0.0027 | 0.0238 | 0.0241 | -0.0625 | 0.4623 |
| `S_best_simple_inner` | +0.0025 | 0.0265 | 0.0263 | -0.0659 | 0.4728 |

### 4.4 `winner_retention`, `exit_reason`, and `§10.7` Efficiency Table (`Train Inner-OOF 2018..2019`)

- **E1 Top-5% Identity Pool:** `13` episodes (`combined E1 net R = 20.3445`); Retention: `E1 = 1.0000`, `C_ev21 = 1.0000`, `B_no_ev10 = 1.0000`, `B_age_end = 1.0000`, `R_age_hash = 0.9690`, `A32_be_prot = 0.7573`, `A34_fixed8 = 0.8674`.
- **`C_ev21` Exit Reasons (Train Inner-OOF):** `{"active_exit_next_open": 12, "h32_common_end_close": 4, "sl_breakeven_protective": 58, "sl_gap_overshoot": 15, "sl_initial": 96, "tp_2r_limit": 57, "tp_gap_open": 4}`.

| Arm | Win Rate (1t) | W/L Payoff | Sum Net R (1t) | Sum Net R (2t) | Ex-Top5% R | Top-5% Ret | Hold Eff (R/day) | Margin Eff (CNY/10k-day) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `E1` | 0.2683 | 3.0006 | +6.3216 | +2.5156 | -14.0229 | 1.0000 | 0.0148 | 15.79 |
| `C_ev21` | 0.2683 | 3.0427 | +7.0876 | +3.2816 | -13.2569 | 1.0000 | 0.0175 | 18.53 |
| `B_age_end` | 0.2683 | 3.0056 | +6.4276 | +2.6216 | -13.9169 | 1.0000 | 0.0151 | 16.06 |
| `B_no_ev10` | 0.2683 | 3.0026 | +6.3636 | +2.5576 | -13.9809 | 1.0000 | 0.0150 | 15.99 |
| `R_age_hash` | 0.2805 | 2.8270 | +6.3083 | +2.5023 | -13.4061 | 0.9690 | 0.0151 | 16.09 |
| `A32_be_prot` | 0.7033 | 0.4929 | +6.4761 | +2.6701 | -8.9304 | 0.7573 | 0.0283 | 28.65 |
| `A34_fixed8` | 0.3699 | 1.9056 | +6.4264 | +2.6204 | -11.2201 | 0.8674 | 0.0223 | 23.67 |

---

## 5. Append-Only Ledger (`429..432`) & Budget Summary (`L` Tier)

- **Global Ledger Appends:** `429:EV21_PRE_REGISTERED, 430:EV21_FINAL_RESULT, 431:SEC10_6_3_4_DEFERRED_PRE_REGISTERED, 432:SEC10_6_3_4_DEFERRED_FINAL_RESULT` (pre-4D `337` lines / `236,153` B byte-identical verified before & after).
- **Budget (`L` Tier):** Builder wall `17.7152 / 380.00 min` | Compute wall `0.6992 min` | CPU `0.011653 / 38.00 core-h` | Peak RSS `158.66 MiB < 4096 MiB` | `within_all_caps = True`.
~~~~~~~

### work/evo_pkg07_ev30_capabilities_v1/REPORT.md ｜ L1–71 ｜ 全文

SHA256 a5a6865cd391653b2084521ded66cea387cb5ccd8f865e248bfd8ceae2d204d2

~~~~~~~
# Container 4B / Package 07 — `EV30` Account Action & Risk Capability Matrix (`Pure G0`)

- **Work Order:** `LC5-EVO-D1.2 / D-88 CP-4 / Container 4B / Package 07 (EV30 Pure G0)`
- **Adapter Version:** `%s` | **Gate:** `G0` (`CALIBRATION_NOT_RUN` / `NO_STRATEGY_EVALUATION` / `NEXT_NONE`)
- **Pure G0 Ledger Immutability:** `runs/evolution_ledger.jsonl` = `335` lines, `232902` B, SHA-256 `b72ff18d13b7970c48743d97f97507e881ee46f8a21055a2119c2bc498ecaa31` (`byte_identical=True`)
- **Historical Footnote Retained:** `DCE.p` `INC-E01-S2-01` (`new_post_2023_exposure = 0`)

## 1. Six Independent Capability Stamps (`D1.2 §7.1 & EV30` L414-443)

| # | Capability Stamp | Status | Independent Pass | Mother Pool / Scope | Legacy Mode Disposition |
|---:|---|---|:---:|---|---|
| 1 | `LEGACY_COMPAT` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | A2_SB1_MainTF (D10 < 1704067200) | `EXPLICIT_BLOCKED_NEVER_ZERO_EFFECT` |
| 2 | `INITIAL_SIZE` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | D10 (< 1704067200) + Synthetic D1.2 §9.3 L704 & §8.2 T10 | `BLOCKED_LEGACY_RESTRICTION_INITIAL_SIZE` |
| 3 | `REOPEN_SAME_WAVE` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | D10 (< 1704067200) causal wave stream + Synthetic T10/T11/T12/L704 | `BLOCKED_LEGACY_RESTRICTION_REOPEN_SAME_WAVE` |
| 4 | `ADD_PROTECTED` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | Synthetic X05 dual-leg protected add & next-open gap overshoot stress | `BLOCKED_LEGACY_RESTRICTION_ADD_PROTECTED` |
| 5 | `PARTIAL_AND_SPLIT_SLEEVE` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | Synthetic T13 & G-NEW-02 (separately gated PARTIAL_TRIM and SPLIT_SLEEVE) | `PARTIAL=BLOCKED_LEGACY_RESTRICTION_PARTIAL_TRIM, SPLIT_SLEEVE=BLOCKED_LEGACY_RESTRICTION_SPLIT_SLEEVE` |
| 6 | `PRIORITY` | `CERTIFIED_G0_PENDING_REVIEW` | `True` | Synthetic T14 & X05 multi-symbol contention queue | `BLOCKED_LEGACY_RESTRICTION_PRIORITY` |

- Certified stamps: `6 / 6` (`all_6_stamps_certified = True`). Policy: `EACH_STAMP_CERTIFIED_INDEPENDENTLY_ZERO_CROSS_UNLOCK`.

## 2. `LEGACY_COMPAT` 100% Parity vs `EV03` (`D10 < 1704067200`, `A2_SB1_MainTF`)

| Parity Dimension | EV03 Ground Truth | EV30 `LEGACY_COMPAT` | Mismatches | Status |
|---|---:|---:|---:|:---:|
| Total Signals | 28963 | 28963 | 0 | `True` |
| Executed Trades | 6425 | 6425 | 0 | `True` |
| Trading Days Compared | 1906 | 1906 | 0 (max diff `0` CNY) | `True` |
| Reject-Reason Categories | 9 | 9 | 0 | `True` |
| End Equity (CNY) | `1112908.8120` | `1112908.8120` | residual `0.0000` | `True` |

### `ADV-RT-EV03-01` & `ADV-RT-EV03-02` Real `< 1704067200` `D10` Audit

- EV03 `sl_gap_overshoot` total (`311` trades) splits cleanly into `28` `sl_open_exact` (`0` overshoot ticks) + `283` strictly positive `sl_gap_overshoot` (`exact_28_plus_283_eq_311 = True`).
- Exit-side adverse limit-lock deferrals triggered on real `< 1704067200` legacy fills (`ADV-RT-EV03-02`): `0`.

## 3. Frozen `PortfolioRiskConfig` & `LEGACY_COMPAT` vs `EV30_UNIFIED` Diff

- Static readonly source: `quant_lib/self_learner/portfolio_sim.py` (SHA-256 `eb830f0e32da3ca47b43762373f73c00fc3693cd90cf5516be88b05028e55153`, `110318` B; `0` runtime imports/opens).
- Constants: `initial_equity = 1000000.00` CNY, fixed `R_ref = 5000.00` CNY, `min_allocatable_unit = 0.25u`, pair `1.0u` / sector `2.0u` / unprotected `5.0u` / gross `8.0u`, 3-tier active protection `< 0.08R -> 1.0`, `>= 0.08R -> 0.50`, `>= 1.00R -> 0.35`.
- `LEGACY_COMPAT` (`6425` fills, end equity `1112908.8120` CNY) vs `EV30_UNIFIED_PORTFOLIO_1R` (`5039` fills, end equity `1313279.1168` CNY, delta `200370.3048` CNY, conservation residual `0.0000` CNY, `cap_invariants_all_held = True`).
- Peak live exposures in `EV30_UNIFIED`: unprotected `5.00u <= 5.0u`, gross `5.500u <= 8.0u`; committed `5037.0000u`, actual integer risk `4334.16509360u`, non-refundable rounding slack `702.83490640u`.

## 4. Causal Online Wave Map (`D10 < 1704067200`)

- Signals mapped: `28963` -> `15915` causal online waves (`15915` primary, `13048` non-primary) vs `5536` offline post-hoc merged groups (`3287` post-hoc groups merge multiple causal waves -> strictly forbidden online).
- Causal prefix invariance at `split_ts = 1609459200`: `14366` prefix events checked, `0` mismatches (`prefix_invariant = True`).

## 5. Mandatory Synthetic Counterexamples (`D1.2 §8.2 & §9.3 L704`)

- Suite result: `10 / 10 PASS` (`all_passed = True`), fingerprint `19c3f566572858b2030f348d73eedb47c486050061090dd4b5e69ee8320f150d`.
- `D1.2 §9.3 L704` exact check: `Full = 9` lots, `Half = 4` lots, `stop@90 loss = 420.0` (`rem = 500.00`, `reentry = 9` lots, `episode = 2235.0`), `gap@89 loss = 460.0` (`rem = 500.00`, `reentry = 9` lots, `episode = 2195.0`), `Full + trim-half -> cum_deployed = 1.0 -> reopen = REJ_WAVE_BUDGET_EXHAUSTED`.

| Counterexample ID | D1.2 Reference | Passed | Fingerprint (SHA-256[:16]) |
|---|---|:---:|---|
| `T10` | §8.2 L585 | `True` | `e719145064463f27` |
| `T11` | §8.2 L586 | `True` | `6e2e0c8f8a2da226` |
| `T12` | §8.2 L587 | `True` | `c7c94c06be9a85a9` |
| `T13` | §8.2 L588 | `True` | `237b22eb48a70d2b` |
| `T14` | §8.2 L589 | `True` | `da40a49f76a271db` |
| `G-NEW-02` | §8.2 L598 & §9.3 L700 | `True` | `c510f2da1f91e086` |
| `X05` | §8.2 L606 | `True` | `da5c422bca69561f` |
| `CE_L704_ARITH` | §9.3 L704 | `True` | `eee8e0efef9ee142` |
| `CE_PARTIAL_FILL_CANCEL_AND_DOUBLE_STOP` | EV30 L429 & L436 | `True` | `1f2eef5502b31abc` |
| `CE_ADV_EV30_01_AND_RT_EV03_01_04_AND_LEGACY_BLOCKED` | §3.3.5, EV30 L427-443, ADV-EV30-01, ADV-RT-EV03-01..04 | `True` | `4cbbeaf01e7b9bab` |

## 6. Isolation, Trace Reconciliation & Budget Accounting

- **Hard Cutoff:** `max_close_ts_shanghai = 1703862000 < 1704067200`, `post_2023_rows = 0`, `non_d10_rows = 0`.
- **Audit Trace (`ADV-RT-EV16-01` & `ADV-RT-PKG03-02`):** `parent (83) + worker (1146) = 1229 == trace_total_events (1229)` (`0` self-open delta), `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`.
- **AST & Core V1:** `25` Python files checked (`0` violations); `e08_backtest/core_v1/FROZEN.sha256` = `11/11`; dual-run determinism `seq_final_1 == seq_final_2`: `True`.
- **Budget (`M` tier `240.0 min / 16.0 core-h`):** Builder wall `16.4167 / 120.0 min` target (`0.3929 min` measured execution), CPU `0.006183 / 8.0 core-h` target, peak RSS `416.09 MiB`, `within_all_caps = True`.
~~~~~~~

### work/evo_pkg13_ev37_master_archive_v1/REPORT.md ｜ L1–120 ｜ 全文

SHA256 0fa001e347858bee4018a985d1c8590035acba78237c6bb67eaeb22516958b1c

~~~~~~~
# Container 5A / Package 13 (`EV37`) Master Archive Report (`REPORT.md`)

- **Protocol ID:** `LC5-EVO-D1.2-CP5-5A-PKG13-EV37-MASTER-ARCHIVE-V1`
- **Work Order:** `LC5-EVO-D1.2-CP5-CLOSURE-V1 / Container 5A / Package 13 / EV37`
- **Exclusive Sandbox:** `work/evo_pkg13_ev37_master_archive_v1/`
- **Baseline Anchor:** `ac93aefb6fe14dd1941b3144b2221b010fc1f209` | **CP-4 Head:** `c264fe5ab54d125020e3a882fc8731bb47465103`
- **Promoted Winners for `V40..P50`:** `0` (ALL `29` registered cards have `promoted_for_v40_p50 = False`)
- **Data & Isolation Lock:** `real_market_parquet_opens = 0`, `locked_domain_open_count = 0`, `repo_other_allowed = 0`, `network_allowed_count = 0`, `outer_2020_2023_unblinded = False`
- **Trace Reconciliation (`ADV-RT-EV16-01`):** `trace_total_events = 171` == `stage_audit_events_sum = 171` (`delta = 0`)

## 1. Global `runs/evolution_ledger.jsonl` Full Audit & Append-Only Reconciliation

| Segment | Line Range | Lines | Bytes | Verified SHA-256 |
| :--- | :--- | ---: | ---: | :--- |
| Legacy Pre-CP-3 | `L1..L319` | `319` | `212541` | `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` |
| Pre-CP-4 Closure | `L1..L331` | `331` | `227694` | `8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f` |
| Pre-CP-5 Closure (`LC5-EVO` `L320..L341`) | `L1..L341` | `341` | `241161` | `a24e8d8de2aa13ceaf3f85e7b78c491f76aa853e9ad4fb431d89d75bcf8d48f3` |
| Post-5A (`+L342..L343`, `trial_id 433, 434`) | `L1..L343` | `343` | `243412` | `ba1f74b138713c7b535ff9ce1b4bd386674b9b9fc6ab7ab0ccdf37b33dfffd0b` |

- **Deleted or Modified Pre-Existing Rows:** `0` (`L1..L341` preserved byte-for-byte).

## 2. Complete `LC5-EVO` Master Card Registry (`29` Cards, `0` Winners)

| Card ID | Checkpoint | Gate | Family | P1 Verdict | Outer Unblinded | Slot p | Disposition Code | Promoted |
| :--- | :--- | :--- | :--- | :--- | :--- | ---: | :--- | :--- |
| `E01` | `PREDECESSOR_E01_E03` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_DATA_BRIDGE_READ_ONLY` | `False` |
| `E02` | `PREDECESSOR_E01_E03` | `G1` | `|D|=8` | `CALIBRATION_HOLD_OR_STOP` | `False` | `1.000000` | `NEGATIVE_G1_NO_PROMOTION_IN_UNION_D` | `False` |
| `E03` | `PREDECESSOR_E01_E03` | `G2` | `|D|=8` | `CALIBRATION_PASS` | `True` | `0.869807` | `G2_SLOT_FAIL_RETAINED_IN_UNION_D` | `False` |
| `EV00_01A_REV2` | `CP-1` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_SYNTHETIC_INTERFACE_ONLY` | `False` |
| `EV01_01B` | `CP-1` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_BLIND_PILOT_CZCE_OI` | `False` |
| `EV01_01C` | `CP-1` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_D10_BLIND_CAPACITY_MDE` | `False` |
| `EV02` | `CP-2` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_CORE_V2_ISOLATION_17_OF_17` | `False` |
| `EV03` | `CP-2` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_FILL_BRIDGE_6425_CONSERVED` | `False` |
| `U20` | `CP-3` | `ANCHOR_G1_G2` | `NON_VOTING` | `CALIBRATION_PASS` | `True` | `N/A` | `ACCEPTED_MOTHER_BASELINE_ANCHOR_NON_VOTING` | `False` |
| `EV10` | `CP-3` | `G1` | `m_U=6` | `CALIBRATION_FAIL` | `False` | `1.000000` | `STOPPED_AT_P1_CALIBRATION_FAIL_NO_UNBLIND` | `False` |
| `EV11` | `CP-3` | `G2` | `m_U=6` | `CALIBRATION_PASS` | `True` | `0.689016` | `G2_SLOT_FAIL_CERTIFIED` | `False` |
| `EV12` | `CP-3` | `KNOWLEDGE_ONLY` | `NON_VOTING` | `NOT_APPLICABLE_KNOWLEDGE_ONLY` | `False` | `N/A` | `KNOWLEDGE_ONLY_4_OF_4_NO_STABLE_FAMILY_FALLBACK_CONTINUOUS` | `False` |
| `SEC10_3` | `CP-3` | `G1` | `m_U=6` | `NOT_RUN_DEFERRED_BUDGET` | `False` | `1.000000` | `DEFERRED_BUDGET_D1_2_SEC8_3` | `False` |
| `EV16` | `CP-3` | `G2` | `m_U=6` | `CALIBRATION_PASS` | `True` | `0.445878` | `G2_SLOT_FAIL_CERTIFIED` | `False` |
| `EV14` | `CP-4` | `G2` | `m_U=6` | `CALIBRATION_PASS` | `True` | `0.068097` | `G2_SLOT_FAIL_CERTIFIED` | `False` |
| `EV13` | `CP-4` | `G2` | `m_U=6` | `NOT_RUN_NO_UPSTREAM_U_POSITIVE` | `False` | `1.000000` | `DEFERRED_NO_UPSTREAM_U_POSITIVE` | `False` |
| `EV30` | `CP-4` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `ACCEPTED_G0_6_OF_6_CAPABILITY_STAMPS_CERTIFIED` | `False` |
| `X20` | `CP-4` | `G3_AND_UNION_D` | `|D|=8` | `CALIBRATION_FAIL` | `False` | `1.000000` | `X20_DIAGNOSTIC_CONTROL_ONLY_P1_UNDERPOWERED` | `False` |
| `EV21` | `CP-4` | `G4` | `m_action=12` | `CALIBRATION_FAIL` | `False` | `1.000000` | `EV21_P1_CALIBRATION_FAIL_NO_UNBLIND` | `False` |
| `SEC10_6_3_4` | `CP-4` | `G4` | `m_action=12` | `NOT_RUN_DEFERRED_PREREQ_AND_P1_STOP` | `False` | `1.000000` | `DEFERRED_PREREQ_AND_P1_STOP_D1_2_SEC8_3_L632` | `False` |
| `SEC10_6_1_2` | `CP-4_STATUTORY_BLOCKED` | `G4` | `m_action=12` | `NOT_RUN_BLOCKED_PREREQ` | `False` | `1.000000` | `BLOCKED_OR_DEFERRED_PREREQ_15M_AND_W22_W25` | `False` |
| `EV20` | `STATUTORY_STOPPED_CP3_CP4` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER` | `False` |
| `EV32` | `STATUTORY_STOPPED_CP3_CP4` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER` | `False` |
| `EV22` | `STATUTORY_STOPPED_CP3_CP4` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_D1_2_SEC2_3_NO_U_WINNER` | `False` |
| `EV31` | `STATUTORY_BLOCKED_PKG09` | `G4` | `m_action=12` | `NOT_RUN_BLOCKED_PREREQ` | `False` | `1.000000` | `BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A33` | `False` |
| `EV33` | `STATUTORY_BLOCKED_PKG10` | `G4` | `m_action=12` | `NOT_RUN_BLOCKED_PREREQ` | `False` | `1.000000` | `BLOCKED_MISSING_PREREQ_QUALIFIED_X20_AND_A30` | `False` |
| `EV34_EV35` | `STATUTORY_STOPPED_PKG11` | `G4` | `m_action=12` | `NOT_RUN_STOPPED_UPSTREAM` | `False` | `1.000000` | `STOPPED_BY_EV21_P1_NO_UNBLIND_AND_MISSING_A33_A35` | `False` |
| `EV36` | `STATUTORY_DEFERRED_PKG12` | `G4_G6` | `m_action=12` | `NOT_RUN_DEFERRED_UPSTREAM` | `False` | `1.000000` | `DEFERRED_NO_PROMOTED_CANDIDATES_AND_ROUTE_D_PAUSED` | `False` |
| `EV37` | `CP-5` | `G0` | `G0` | `NOT_APPLICABLE_G0` | `False` | `N/A` | `EV37_MASTER_ARCHIVE_COMPLETE_PENDING_REVIEW` | `False` |

- **Reconciled Holm Multiplicity Families:** `m_U = 6` (`0/6` rejected), `|D| = 8` (`0/8` rejected), `m_action = 12` (`0/12` rejected).

## 3. Cross-Route Zero-Contamination Preservation Clause

| Preserved Route / Domain | Status | Outer Unblinded by LC5-EVO |
| :--- | :--- | :--- |
| `W_ROUTE (W20-W25 / D1.2 §10.4-10.5)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `H_ROUTE (H20-H21 / EV17)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `R_ROUTE (R20-R22)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `A24 (2024 Holdout Domain)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `T5 (5 Reserved Symbols)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `OOT_2025 (2025 Out-of-Time Vault)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |
| `Vault_2026 (2026 Final Vault)` | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | `False` |

## 4. Statutory Exclusion Ledger (`6` Categories) & Quantitative Negative-Result Heritage

- **Invariants:** `zero_fake_zero_equity_filling = True`, `outer_evaluated_failed_cards_deleted_count = 0`.

| Category ID | Cards | Equity Policy |
| :--- | :--- | :--- |
| `EX_CAT_1_SIGNAL_SCORE_ONLY_NO_TRADE_EQUITY` | `E03, EV11, EV16, EV14` | `EXCLUDED_FROM_V43_EQUITY_MATRIX_NEVER_ZERO_FILLED` |
| `EX_CAT_2_P1_STOPPED_ZERO_UNBLINDED` | `E02, EV10, X20, EV21` | `EXCLUDED_FROM_V43_EQUITY_MATRIX_NEVER_ZERO_FILLED` |
| `EX_CAT_3_PURE_G0_INFRASTRUCTURE` | `E01, EV00_01A_REV2, EV01_01B, EV01_01C, EV02, EV03, EV30, EV37` | `NOT_A_TRADING_CANDIDATE_G0_INFRASTRUCTURE_ONLY` |
| `EX_CAT_4_UPSTREAM_PREREQ_BLOCKED_OR_STOPPED` | `EV20, EV32, EV22, EV31, EV33, EV34_EV35, SEC10_6_1_2` | `UNEXECUTED_STATUTORY_STOP_NEVER_ZERO_FILLED` |
| `EX_CAT_5_BUDGET_OR_UPSTREAM_DEFERRED` | `SEC10_3, EV13, SEC10_6_3_4, EV36` | `UNEXECUTED_DEFERRED_NEVER_ZERO_FILLED` |
| `EX_CAT_6_KNOWLEDGE_ONLY_OR_MOTHER_ANCHOR` | `U20, EV12` | `NON_VOTING_DESCRIPTIVE_REFERENCE_ONLY` |

### Quantitative Negative-Result Anchors (Extracted Live From Sealed JSONs)

- **`U20`:** `delta_auc_U1_vs_V1 = -0.000260`, `brier_skill = -0.000072`.
- **`EV10`:** `P1 CALIBRATION_FAIL` (`1552/2000` nominal, `732/2000` full promotion, `0` outer unblinding).
- **`EV11`:** `G2_SLOT_FAIL` (`p = 0.689016`, `118542` outer endpoints, `1857` 32-bar blocks).
- **`EV12`:** `KNOWLEDGE_ONLY` (`4/4` folds fell back to continuous representation).
- **`EV16`:** `G2_SLOT_FAIL` (`p = 0.445878`), `2447` outer big shock bars, `D8_entry >= 1.5` sweep rate `1021/2447 = 41.72` percent (`AP/pi = 1.1196`, `max_abs_err = 8.88e-16`).
- **`EV14`:** `G2_SLOT_FAIL` (`p = 0.068097`, `35688` outer H8 endpoints, `first_touch_child_median = 7.0` bars).
- **`X20`:** `582` purged outer episodes (`2020..2023`), `G3 MDE(80 percent, sync30d) = 0.4909 ATR60` (`target = 0.05 ATR60`), `|D| = 8` (`0/8` rejected), `0` outer unblinding.
- **`EV21`:** `m_action = 12` (`0/12` rejected), `Suite 1 = CALIBRATION_PASS` (`1776/2000`), `Suite 2 = CALIBRATION_FAIL` (`P1_delta = 33/2000`, `P1_2delta = 154/2000`, `MDE_sanity = 1821/2000`), `G4 MDE(80 percent, m=12, sync30d) = 0.0976 R_ref`, `0` outer unblinding.

## 5. Dependency DAG & Live Disk-Verified Snapshot Registry

- **Dependency DAG (`evidence/dependency_dag.json`):** `31` nodes, `82` edges, Kahn topological sort `is_acyclic = True` (`31/31` ordered); CLI query via `src/query_archive.py --lineage <CARD_ID>` / `--impact <CARD_ID>`.

| Snapshot ID | Checkpoint | Commit | Review Zip Size (B) | Review Zip SHA-256 | Manifest SHA-256 |
| :--- | :--- | :--- | ---: | :--- | :--- |
| `E01_DATA_BRIDGE` | `PREDECESSOR_E01_E03` | `786d7f87` | `202514` | `30070669e0eadc3c0caf5fd97f67b68877ecbf869fb14dcfd411a808eeed0111` | `6fe6d1684c419046fd73e03ffb235e91cf9b6208e6e5f53596c0167975a85950` |
| `E02_ATR60_DENOM` | `PREDECESSOR_E01_E03` | `786d7f87` | `207048` | `239e465392345be88e7bedacf8ffd331fa8155de9becf6b0163e7f4825206d23` | `33c557334caa3cc6fb472775c7fce4d42fc77d8d08cf77f56e018c42bacf5685` |
| `E03_WORLD_FIRST_PASSAGE` | `PREDECESSOR_E01_E03` | `786d7f87` | `208551` | `6461fc9e491eec91b90e38775f0054b5a11b8100d529d518d78210de462d6ab2` | `bf975e6bc2275cdd3d1c7f98f1d072c45258e713383115dae7b6390d76e6fb1b` |
| `CP1_01A_REV2_EV00` | `CP-1` | `161900c5` | `90917` | `5f011649bb72d362c7d1ec9c13bc9312bd86e7b414039072ad71d00c4c688f5e` | `4f5278276f3faf4d51b2a30a173228fd69d0311074f654fd7923333965a16afb` |
| `CP1_01B_EV01_PILOT` | `CP-1` | `5fd654fc` | `91075` | `04b1222a85c1cce7f0e53e6e1734baf07ff2a5dfbe9e3331b3f34d4b76c52f8c` | `14d8231e138dce337ddc4e881558fbfad7d41de0f416a58371f18bae9bfc0260` |
| `CP1_01C_EV01_D10` | `CP-1` | `df29943b` | `261680` | `23e51bd7222b240d11d9d2bf848079d16471695ca3f00caadba3c4d0633aad90` | `b8139fc0937a2362626ed55485a7351ce84a1c5c2c6576da5842fec12dfdffdb` |
| `CP2_02A_EV02_CORE_V2` | `CP-2` | `787ee7f8` | `180435` | `b1e60f2c0db42598e375af87b9dc609cade7f8b3b964c5141c9647ac2f522afd` | `86332783584257555ad32827b0a605651b7b7cb60f7303d3352a32b6a4212442` |
| `CP2_02B_EV03_FILL_BRIDGE` | `CP-2` | `787ee7f8` | `431023` | `fd4bde637cdf182ba842de5820be194abdf83ec50fb691684f7bc42ef1d69e41` | `6547e3485f1f69822c30759f65154b5c5d50f52d228857fc9c9632ee55ddf5f2` |
| `CP3_3A_U20_MOTHER_BASELINE` | `CP-3` | `a136a195` | `287303` | `fef2afab8df21e75f763ceca06938a93fefaee3af02099ac1cbaef46ea3f75f9` | `eb10d987bca7d953eda80b628295724fac8cb5f44549ee766623c751ac8e69bc` |
| `CP3_3B_PKG03_EV10_11_12` | `CP-3` | `a136a195` | `402093` | `8a0f66a7ae421e124097f09907a0961db96461d61694ffe4a8528e0a445609cf` | `7bfe4d40026d9318cd9d4ddc381a7169daf2151085ec74bd8d3bbeccc4c9a65c` |
| `CP3_3C_PKG04_EV16` | `CP-3` | `a136a195` | `354864` | `9363d582ee61f0fecc59d33728b0e981b2fe28eb046a79789524389877da3ae6` | `a1e6edc501d3da02aa5867db0351c98ed836146a3f30a996ce6097f7c52a12c2` |
| `CP4_4A_PKG05_EV14_EV13` | `CP-4` | `c264fe5a` | `431240` | `9a4762d8172fed31a1a1f3d4fb34fca3f9bb28b1c2fd01ab09e9aa7c426b8cb8` | `b443248b663c296f2d5c94d27e7189af55938beb157e4f567cbda93bbbb93b4d` |
| `CP4_4B_PKG07_EV30` | `CP-4` | `c264fe5a` | `402693` | `e988d5fb17635b8ee4066b7030110e0ccd7a3137f5fa827e6463580cc0212d43` | `88a61e7cd94c7c9d1a9ba9d793e549d92b636af446d1ac6af9d8a258024461d7` |
| `CP4_4C_X20_HANDOFF_BRIDGE` | `CP-4` | `c264fe5a` | `379265` | `e65d86a253232f08a51cc49eccb8666c658929a39683c03215bd110ed3caf711` | `599ad2c92308e8afda7530c91c0a4ca17a4757c30b6569c3169b905b02c98723` |
| `CP4_4D_PKG06_EV21` | `CP-4` | `c264fe5a` | `370317` | `973e83efeeac87250e56d1b6b6e79e428910c727756d86fd8ab013d7caa295ce` | `12a849d5ec23b5dd236ec98b6554c119ec6d0e3ea4e44023340761a259b13b9e` |

## 6. Governance, Protected Reconciliation & Budget

- **Protected Boundaries:** `core_v1` `FROZEN.sha256` `11/11`, `non_external_protected_files_identical = True`, `AGENTS.md` external parallel-session unstaged edit recorded with `0` builder opens/edits/reverts.
- **Budget (`5A`):** Builder wall `11.5197 / 20.0 min` (compute `0.0039 min`), CPU `0.000065 / 0.25 core-h`, Peak RSS `20.19 / 1024.0 MiB`, `within_all_caps = True`.
- **Relative Deliverable Links:** `AUTHORIZATION.md`, `PROTOCOL.json`, `INPUT_MANIFEST.json`, `EXPOSURE.json`, `FOLD_PROOF.json`, `BUDGET.json`, `PROTECTED_RECONCILE.json`, `INCIDENT.md`, `EV37_SUMMARY.md`, `ARTIFACT_MANIFEST.json`, `evidence/full_trial_master_ledger.json`, `evidence/exclusion_and_negative_heritage.json`, `evidence/dependency_dag.json`, `evidence/snapshot_registry.json`, `evidence/ledger_appends.json`.
~~~~~~~

### work/evo_p55_rc2p1_early_closure_v1/REPORT.md ｜ L1–66 ｜ 全文

SHA256 df60e31c918dad74d6e0abdb34f8bc5e443c93e5d3cacf42ad63ffc2c3c94c9f

~~~~~~~
# LC5-EVO-D1.2 CP-5 Container 5B — `V40-V43` Gate Audit, `S`-Domain `WRC/SPA`, and `P55` Early Research Closure

## 1. Formal Closure Verdict & Governance Seals
- **Protocol ID:** `LC5-EVO-D1.2-CP5-5B-P55-EARLY-CLOSURE-V1`
- **Work Order:** `LC5-EVO-D1.2-CP5-CLOSURE-V1 / Container 5B / V40-V43 & P55 Early Closure`
- **Final Closure Verdict:** `NO_CANDIDATE / RESEARCH_ONLY`
- **Promoted Winners (`EV37` Verified):** `0` (`m_U=6`: `0/6`, `|D|=8`: `0/8`, `m_action=12`: `0/12`)
- **Statutory Post-Closure Locks:** `auto_unblind_2025_permitted = False`, `shadow_deployment_permitted = False`, `production_config_change_permitted = False`
- **Exposure & Zero-Parquet Lock:** `real_market_parquet_opens = 0`, `outer_2020_2023_unblinded = False`, `a24_2024_opens = 0`, `t5_opens = 0`, `oot_2025_opens = 0`, `vault_2026_opens = 0`, `locked_domain_open_count = 0`, `agents_md_opens = 0`
- **Trace Reconciliation (`ADV-RT-EV16-01`):** `trace_total_events = 42` == `stage_audit_events_sum = 42` (`delta = 0`)
- **Protected Baseline & `core_v1`:** `FROZEN.sha256` `11/11`, `non_external_protected_files_identical = True`
- **Budget (`5B`):** compute wall `0.0440 min` (assignment-to-seal `8.0323 min` <= `25.0 min`), CPU `0.000734 core-h` <= `0.35 core-h`, peak RSS `22.27 MiB` <= `1024.0 MiB` (`within_all_caps = True`)

## 2. Statutory Validation Gate Dispositions (`D1.2 §8.4 V40-V44` & `RC2.1 §08-§09 P50-P54`)
| Gate | Statutory Disposition | Real-Market Executed | Basis |
|---|---|---|---|
| `V40 (A24_2024_Anchor)` | `NOT_RUN_LOCKED_ZERO_QUALIFIED_CANDIDATES` | `False` | D1.2 §8.4 & RC2.1 §08: promoted_winner_count == 0 in EV37; A24 (2024) remains 100% locked untouched. |
| `V41 (Friction_Degradation)` | `NOT_RUN_NO_CANDIDATE_G0_BRIDGE_READY_IN_EV03_EV30` | `False` | EV03 FILL_BRIDGE_G0 (6,425 fills conserved) and EV30 (6/6 capabilities) are G0-ready, but 0 promoted candidates exist. |
| `V42 (Slippage_Stress)` | `NOT_RUN_NO_CANDIDATE_G0_BRIDGE_READY_IN_EV03_EV30` | `False` | EV03 FILL_BRIDGE_G0 and EV30 G0 bridges are ready, but 0 promoted candidates exist for slippage stress evaluation. |
| `V43 (Full_Trial_WRC_SPA)` | `D_DOMAIN_ZERO_PROMOTED_CANDIDATE_S_DOMAIN_ADAPTER_CERTIFIED` | `False` | Zero promoted D-domain trade equity stream (no fake-zero filling per EV37); pure-stdlib WRC + Hansen (2005) SPA adapter certified in S-domain. |
| `V44 (Falsification_Summary)` | `FOLDED_INTO_EV37_EXCLUSION_LEDGER_AND_P55` | `False` | Quantitative negative heritage and 6-category statutory exclusion ledger sealed in EV37 and synthesized into P55. |
| `P50..P54 (Paper_Risk_Contract / OOT_2025 / Shadow / Vault_2026)` | `NOT_RUN_SEALED_BY_P55_EARLY_CLOSURE` | `False` | RC2.1 §09 P55 Early Research Closure seals all post-D validation, OOT_2025, shadow, and Vault_2026 stages untouched. |

## 3. `V43` `S`-Domain Pure-Stdlib `WRC` + `Hansen (2005) SPA` Certification (`S1..S4`)
- **Bootstrap:** `Politis & Romano (1994)` Stationary Block Bootstrap (`B = 1000`, `mean_block_len = 10.0`, `seed = 20261216`, pure Python 3.9.6 stdlib, `all_four_benchmarks_passed = True`)

| Benchmark | Setup | Key Metric(s) | `p_WRC (unstud / stud)` | `p_SPA (l / c / u)` | Pass |
|---|---|---|---|---|---|
| `S1_DATA_SNOOPING_NULL` | `K=60` zero-mean AR(1), `T=500` | `max_naive_t=2.7390`, `max_hac_t=1.8620` | `0.8951 / 0.8092` | `0.6154 / 0.7742 / 0.8092` | `True` |
| `S2_TRUE_DOMINANT_EDGE` | `59` null + `1` edge + `20` garbage (`K=80`, `T=500`) | `best=true_dominant_edge_00`, `excluded=22` | `0.0500 / 0.0010` | `0.0010 / 0.0010 / 0.0010` | `True` |
| `S3_SURVIVOR_BIAS_DELETION_ATTACK` | Best `1` stream of `S1`, `expected_trial_count=60` | `error=SurvivorBiasTamperError` | `LOCKED` | `LOCKED` | `True` |
| `S4_ZERO_CANDIDATE_OR_DEGENERATE_GUARD` | `K=0` short-circuit + `0`-variance stream | `S4a=NO_CANDIDATE_SHORT_CIRCUIT`, `S4b=DEGENERATE_STREAM_REJECTED` | `1.0000 / 1.0000` | `1.0000 / 1.0000 / 1.0000` | `True` |

- **Unstudentized Toggle Verification (`S2`):** `p_spa_l = 0.0010`, `p_spa_c = 0.0010`, `p_spa_u = 0.0500`, `p_wrc_unstudentized = 0.0500` (`p_spa_c <= p_wrc_unstudentized` verified).

## 4. Verified `CP-1..CP-5` Scientific Negative Heritage & Power Bounds
- **Multiple-Testing Families:** `m_U = 6` (`0/6` rejected), `|D| = 8` (`0/8` rejected), `m_action = 12` (`0/12` rejected).
- **Power / MDE Bounds:** `X20` `G3` (`582` purged outer episodes) `MDE = 0.4909 ATR60` vs target `0.05 ATR60`; `EV21` `G4` (`m_action = 12`) `MDE = 0.0976 R_ref` (single-slot `0.0697 R_ref`).
- **Key Card Results:** `U20` `delta_AUC = -0.000260`; `EV10` P1 fail (`732/2000`, `0` unblinded); `EV11` `p = 0.689016`; `EV12` `4/4` unstable; `EV16` `sweep_rate = 0.417246` (`1021/2447`), `p = 0.445878`; `EV14` `p = 0.068097`.

## 5. Certified Reusable Engineering Assets & Untouched Next-Stage Routes
| Asset / Route | Checkpoint / Scope | Status / Capability |
|---|---|---|
| `EV00_01A_REV2` | `CP-1` | Pure-stdlib synthetic contract & interface testbed (`work/evo_ev00_sandbox_v2`) |
| `EV01_01B_AND_01C` | `CP-1` | D10 blind capacity/MDE audit & pre-2024 clock-edge manifest (`work/evo_ev01_01c_d10_v1`) |
| `EV02_CORE_V2` | `CP-2` | Hardened core_v2 17/17 runtime + AST isolation guards (Four Hard Locks) (`work/evo_ev02_core_v2_isolation_v1`) |
| `EV03_FILL_BRIDGE_G0` | `CP-2` | Executable fill bridge conserving 6,425 fills to 0 residual (`work/evo_ev03_fill_bridge_v1`) |
| `EV30_CAPABILITY_MATRIX` | `CP-4` | 6/6 action-layer capability stamps certified for future W/H/R action protocols (`work/evo_pkg07_ev30_capabilities_v1`) |
| `EV37_MASTER_ARCHIVE_DAG_REGISTRY` | `CP-5 (5A)` | 29-card full-trial master ledger, 6-category exclusion ledger, 31-node/82-edge Kahn-acyclic DAG, 15-sandbox live snapshot registry (`work/evo_pkg13_ev37_master_archive_v1`) |
| `V43_WRC_HANSEN_SPA_ADAPTER` | `CP-5 (5B)` | Pure-stdlib Politis-Romano (1994) Stationary Block Bootstrap + WRC + Hansen (2005) SPA_l/SPA_c/SPA_u + EV37 survivor-bias lock (4/4 synthetic benchmarks S1..S4 certified) (`work/evo_p55_rc2p1_early_closure_v1`) |
| `W_ROUTE` (`W20-W25 / D1.2 §10.4-10.5`) | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | Structural wave-landmark geometry using continuous features (DC-WR-03) and explicit >= 42% post-impulse sweep physics (DC-WR-02), pre-powered against DC-WR-01 MDE bounds. |
| `H_ROUTE` (`H20-H21 / EV17`) | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | Cross-market / MT4 exogenous hypothesis route reusing core_v2 isolation and V43 SPA harness under a separate written work order. |
| `R_ROUTE` (`R20-R22`) | `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER` | Risk/sizing & structural stop route only after a pre-powered structural edge exists; reuses EV03/EV30 bridges directly (DC-WR-04). |

## 6. Quadruple-Prefix Append-Only Ledger Chain (`runs/evolution_ledger.jsonl` -> `345` Lines)
| Prefix / Final | Lines | Bytes | SHA-256 | Verified |
|---|---|---|---|---|
| `pre_cp3_L1_L319` | `319` | `212541` | `3f95d236657a0a677f3754347460bffadbeb7d5a1bb90438abba1811eddb185a` | `True` |
| `pre_cp4_L1_L331` | `331` | `227694` | `8df1cd39aeedb36a6e0f4d4218dd4a5d2904cb50c8b7a1ce9273d4fde226360f` | `True` |
| `pre_cp5_L1_L341` | `341` | `241161` | `a24e8d8de2aa13ceaf3f85e7b78c491f76aa853e9ad4fb431d89d75bcf8d48f3` | `True` |
| `post_5a_L1_L343` | `343` | `243412` | `ba1f74b138713c7b535ff9ce1b4bd386674b9b9fc6ab7ab0ccdf37b33dfffd0b` | `True` |
| `post_5b_L1_L345` (`trial_id = 435, 436`) | `345` | `245951` | `00ce1ee77e2371af7705bce054d9d19b365a71e6f112e39bcb26b2d33d290c91` | `True` |

- **Appended Rows (`5B`):** `L344` (`trial_id=435`, `P55_PRE_REGISTERED`, `PRE_REGISTERED`), `L345` (`trial_id=436`, `P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW`, `P55_EARLY_CLOSURE_NO_CANDIDATE_PENDING_REVIEW`)
- **Historical Footnote (`INC-E01-S2-01`):** `DCE.p` historical contained `E01` subprocess read (`zero D contamination`, `p55_new_post_2023_exposure = 0`).
- **Evidence Artifacts (Repo-Relative):** [PROTOCOL.json](PROTOCOL.json), [INPUT_MANIFEST.json](INPUT_MANIFEST.json), [EXPOSURE.json](EXPOSURE.json), [FOLD_PROOF.json](FOLD_PROOF.json), [BUDGET.json](BUDGET.json), [evidence/validation_gate_disposition.json](evidence/validation_gate_disposition.json), [evidence/v43_synthetic_audit.json](evidence/v43_synthetic_audit.json), [evidence/p55_closure_certificate.json](evidence/p55_closure_certificate.json), [evidence/ledger_prefix_chain.json](evidence/ledger_prefix_chain.json), [ARTIFACT_MANIFEST.json](ARTIFACT_MANIFEST.json).
~~~~~~~

## C 冻结条款和隔离依据

### handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md ｜ L118–137 ｜ 摘录

SHA256 6d07f681a90c4b2879c3fd2d00dbb49160b87447218fd03a7b97b7b3003e88e7

~~~~~~~
**每行都是单独签发、单独验收的最小授权单位。** W22 按 T、M、S 进一步明确范围与验收，不额外增加主单或预算。一张单内列出的扩展档只有在授权列明且低档通过时才能执行。`+` 要求全部满足，`或` 表示任选合格路径。上游完成表示其相应工程件已验收，只有“候选通过”才要求科学增量。所有行另需当前单授权、数据许可、冻结输入和独立审查安排。资源档见第 11 节。

| ID | 研究问题或工程目标 | 必须前置 | 域 / 资源 | 主要交付与失败去向 |
|---|---|---|---|---|
| E00 | WO-00 Rev.2，工具会不会泄漏或判错 | RC2 设计收口 + 本单施工令 | S / S | 8 个组件、14 组夹具、接线与成本，工程签收和统计放行分离 |
| E01 | 能否重建相同母池、路径和折 | E00 工程独立签收 + D 域范围另批 | D / M | 路径索引与时序对账，出错隔离对应源 |
| E02 | WO-R2-ATR60-02 A，只换分母能否恢复增量 | E01 | D / L | A2 主表、A1 附表，没增量仍可测路径 |
| E03 | WO-R2-ATR60-02 B，能否区分先推进或先失守 | E01 + E02 数据对账 | D / L | 路径与尾部卡，失败仅停该池 |
| E04 | WO-R2-ATR60-02 C，退出后有无方向差 | E01 + E1 退出对账 | D / M | 全退出事件表，证据不足不立再入规则 |
| W20 | F-Rail 仅盘点首次缩口与持仓覆盖 | E01 | D / S | 盲于结局的数量、覆盖和功效，稀疏转 HOLD |
| W21 | 外层均线在首次缩口后有无预测增量 | W20 可测 | D / M | 轨道预测与匹配反例，失败停本定义 |
| W22 | [T 首次转正、M 维持线形所需收盘路径、S 直线与圆弧寿命及预警](#w22) | E01。S 的 F 增强须 M 对拍通过 | D / M | 三项单列。机械、概率、价格、行动分层验收，不互代 |
| W23 | S 弯、圆弧、冲刺到衰竭是否可分 | E01 | D / L | 各族独立分支卡，失败按族停 |
| W24 | 回看窗、均线对与线束是否值得增加 | W21 或 W23 的可测事件 | D / L | 分层消融路径，退回最小可用层 |
| W25 | 已收盘大周期与四态背景有无增量 | E01 + 一条冻结候选 | D / M | 条件效应与覆盖，失败退回单周期 |
| W26 | 相似起点、相似结局和未知子族 | W21/W23/U20/R22/E03 任一已封存的折外预测流 | D / M | 家族卡或无稳定族，维持原评分 |
| H20 | 现有手绘样本能否支持留出 | E00 + 单独形态包许可 | D 形态 / S | 来源与暴露账，缺量只保留检索 |
| H21 | 自动分族是否优于逐锚检索 | H20 可测 | D 形态 / M | 冻结样本库，失败回到逐锚 |
| U20 | 全棒价格基准能否胜过同频随机 | E01 | D / L | 独立 U 母池与基准，失败只停基准候选 |
| U21 | 未知机会是否独立于旧策略 | U20 可测且评分已封存 | D / M | 覆盖差、时差与持仓冲突，证据弱只归档 |
~~~~~~~

### handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md ｜ L266–276 ｜ 摘录

SHA256 fe68e67aaec510cc6a9de546a3ccaaf79b606e27d1eeeb12a512b994ee31fcf4

~~~~~~~
| v3A 全无信息 | 训练与验证各自隔离，按预先可交换的域、长度和时序结构整波或同步整块映射。仅严格等长一一交换，保留内部顺序，记录每行供体。不同长度绝不裁、补、串接。固定相同分组内的所有标签联合变换 | 记录单例桶、有效换位率和未换位质量占比。可交换性不成立或能换的权重低于 80% 时 HOLD。先做已知全零合成，不用随意循环平移补票 |
| v3B 只有基线有效 | 固定 B、X 和全部时序。合成题先用已知真概率。真实适配时用仅训练内交叉拟合 V1 的概率，验证折概率由过去模型给出。波、同步月块和个体各抽独立标准正态，按非负方差份额开方加权，和为 1。`Y*=1{Φ(Z)<p}`。相关参数在内训校准至二元残差的组内相关，不能直接等同潜变量相关 | 这是对指定生成模型的压力测试。核对分层基率、相关、连续串长、跨周期和有效波数。对错设基线、遗漏聚簇和慢漂移做压力。复制不出依赖结构则 HOLD，不能宣称普适条件独立 |
| 交叉核验 | 可交换域内按波动层整波重排作敏感性。对实际增量以冻结外折配对损失和区间为主，不直接按行打乱 X。候选复杂度在零信息下可能有负估计损失 | 校准均值过线只证明当前实验的误差控制。分层与池化结果方向冲突先查跨折尺度和组成，禁止择优 |

- 先在源头隔离域与标签成熟时间，再建供体图。每次重走训练折标准化、缺失、内折正则、Top-K/稀疏筛选、阈值、所有候选挑选与最终裁决。基准臂与候选同预算。多次出现的事件在同一次模拟一致映射，不能让供体跨越自己可用的训练时间。实现不出兼容映射则该控件 HOLD。
- 合成环境 N0 独立噪声、N1 重叠窗与波内聚集、N2 波动率非线性代理、N3 多周期共同冲击、N4 年度漂移、P1 在基线之外注入真增量、P2 只改基率和尺度。P2 为反例，不能按正控验收。固定种子根 20261216，按单号、环境、重复号派生，独立保留验收种子，不挑选。
- **工程接线**。每环境 5 次小规模、可完全重放的合成演练。少量重复只查数据流、对称重选和异常拦截。N=200 也仅能用于另外获批的资源诊断，绝不出统计 PASS。禁止从 5 或 200 次偷看正式保留种子或滚动追加。
- **正式统计校准**。本次 E00 不启动。每个拟放行的管线版本先用接线耗时外推，事前登记所有适用环境、控制、族、效应、方向、种子、预算与代码。获该阶段单独授权才运行。固定每个适用环境及每个校准问题各 N=2,000 个独立完整重复。跨环境不得拼分母。每次从新的合成总体或独立零假设生成开始，完成 §4.2 的实际选择及检验。Bootstrap 抽样次数、候选数、同波行数均不计作 N。缺轮、失败或复用不补抽、不删分母，按 ERROR/INVALID/HOLD 封存，不给 PASS。
- **唯一计数门**。双侧 Wilson 95% 取 z=1.95996398454，不用四舍五入值判界。名义 α=5%，校准容忍上限 7.5%。在 N=2,000 时，每个预登记的主零假设拒绝率与全族误晋升率分别判定。误报数 0–126 过该项，127–173 为 HOLD，174 起 FAIL。P1 在真增量 δ 下验拒绝零效应的功效，在 2δ 下验整套晋升率，分别要求成功 ≥1,636，1,565–1,635 为 HOLD，≤1,564 为 FAIL。对应 Wilson 上限 ≤7.5% 或下限 ≥80%。所有必检项均过方可记 `CALIBRATION_PASS(scope)`。失败优先于待定。另报单/双侧频率、Wilson 区间、Monte Carlo 标准误和单侧精确二项 p 值，后者作诊断，不设第二套互相冲突的硬门。
- **适用性**。v3A 仅在可交换且全无信息的零环境验年度等权 ΔAUC 的均值及中位数绝对值各 ≤0.003。v3B 用于保留基线有效性的条件零，N2、N2 阶跃、N4 和 P2 不能任意按全局可交换处理。每项标出适用环境及覆盖，禁用错设控制换取 PASS。若生成机制不能重现依赖，或预算不足，保留 HOLD。对经校准验证的程序才允许下游科学裁决。
- v3B 另用已知生成真值的配对样机报告估计损失与方向偏差。类别概率伪标签不代表连续路径。G2 生存、G3 连续量与 G4 行动需匹配的完整合成路径和同一抽样家族的零效应测试，不能借用二元 AUC 门。拟用标准化的统计量和相同误晋升率、功效要求，另报原单位。
~~~~~~~

### handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md ｜ L375–384 ｜ 摘录

SHA256 e4ae55df785b6779c6f50087265c3d28cdff29a51196d07171ea7ede7da18cce

~~~~~~~
### W20–W21　首次缩口的发生与后果

**W20 只数事件。** [假] 快中轨第一次真正靠拢时，快线停顿与中线追赶可能代表不同后续。首轮 60m、算术 MA10/20/35，多空镜像，20/35/60 仅作事先列明的第二族。用 `g=s(MA10−MA20), h=s(MA20−MA35)`。

- 三线连续 3 个收盘 g、h 均正，且最近连续两次 Δg>0，进入等待。之后顺序未破时，首次 Δg<0 的收盘为 t0，持平继续等。先穿零记破轨，取消等待。触发后同一轮不重报，再次冲刺后缩口仅由 W23 另记，必须先出现 g 或 h 非正，再从头武装。数据断段重置。附报斜率不齐、无冲刺、触发即失败的事件。
- t0 按 `sΔMA10` 与 `sΔMA20` 同号正、同号负、夹零三种分解，边界归夹零。外轨 Δh 与慢线速度独立记录。t1 确认是新的观察，绝不倒写 t0。各年、方向、品种清点武装、触发、失效、可观察及真实持仓覆盖，不能因没有仓位而删掉行情事件。
- W20 只判 G0 和可测性。估计功效用合成基率网格与已许可历史设计参数，不读取本组结局。稀疏则标 HOLD，先申请扩同定义周期，不松触发条件。

**W21 只增加外轨信息。** M0 为世界 V1、最近 1/4/16 棒有向位移、内轨 g/A、快中线速度和本次排列年龄。M1 加 h/A、Δh/A、慢线速度与加速度。主检验 M1 对 M0 的 H32 首达 G1。另用相同 35 棒历史价格差序列的 ridge/logistic 作容量参照，在 M0 与该序列基础上再加外轨。均线是历史价格的函数，胜出只说明压缩表达有效。H16 终点、后续开口再扩/破轨、G3 和早衰为副表。若只会预测均线自身回弹，归入知识。不得因外轨无增量否决内轨。

~~~~~~~

### handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md ｜ L501–508 ｜ 摘录

SHA256 9fa6d5f1b8c9c31d57619761faf5aad8ee64881f4c7418eef6b409f0e8ed61c5

~~~~~~~
### H20–H21　保留人的图形经验，也允许机器回答“不认识”

- **H20** 以 [手绘协议](../../work/dual_route_review/MUSE_PACKET.md) 盘点来源、侧别、手绘区间、历史暴露、决策前裁切、关联波、训练/留出、许可证明。卡片授权与读取原始前缀授权分开。遮挡退出标记、文字和右侧走势。原图与不确定区间保留，不擅自改锚。历史 D3 的 ≤2023 只有 9 卡/6 波，放宽至 ≤2024 也仅 15 卡/12 波，不能拿卡数替代波数，更不能解封新年份凑数。
- **H21** [假] 分族与拒识能在同一未标注背景命中预算下改善留出召回。至少 30 卡且 30 独立波，正反两类各 ≥8 波，单训练族 ≥5 波。按自然波前向留出，无法支撑时只做逐锚检索。训练内同品种、周期、方向与相近波动的背景设所有族并集 1% 命中率，外折拟上限 1.25%。无同域背景则 HOLD。背景未标不等于真负。比较 18D 旧距离、84D 最近锚、84D 密度分族加拒识，最后分别加 B 或 E，不混加。拟用训练波距离第 5 近邻的中位数作 DBSCAN 半径，最小 5 波，簇内总距离最小的实卡作代表。波重采样 100 次，成员重合 Jaccard 中位 ≥0.60 才保留。按波均衡，主量为相对 84D 最近锚的留出召回差，拟 ≥5 个百分点且校正后下界>0。报告背景命中预算实际偏移、覆盖、拒识、族漂移和泄漏排查。小样本不满足功效仍 HOLD。
- 新 5 条先用冻结版评分，留首次预测，核验后再决定是否单独授权更新。每次改距离重算同槽分位，禁止沿用 0.38。正式召回 <10 另出 Top-15 最近邻并标 `DIAGNOSTIC_UNQUALIFIED_NO_STAGE2`。零收益检索不代签 Route-A 的 ≥70% 核图。样本投喂仅冻结 CLI。进入 X20 须另有未用于塑形的 D 事件与独立价格检验，已暴露波隔离。

### U20–U21　全棒价格发现

~~~~~~~

### handoff/lifecycle_to_batch5_20261216/BLUEPRINT_RC2_1.md ｜ L705–714 ｜ 摘录

SHA256 80f1e79605675de2d56167c87721dff8b1b802c5a2aae092ee144dd23f643a5f

~~~~~~~
**当前执行授权为零。** 以下为 [拟] 单次签发的封顶预算，含施工方自测、失败和复验开销。不是机器测速、工期预测、可用额度或总包授权。默认本地 CPU，不采购、不自动访问外部服务。GPU 唯一可申请项是 R21。额外机器、付费调用、上传和第三方存储各自列许可。

| 档 | 单数 | 单张墙钟上限 | CPU 并行上限 | 单张 CPU 核时上限 | 内存峰值 | 临时盘峰值 | 保留包上限 | GPU |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| S | 4 | 1 h | 2 | 2 | 4 GiB | 2 GiB | 0.25 GiB | 0 |
| M | 17 | 4 h | 4 | 16 | 8 GiB | 10 GiB | 1 GiB | 0 |
| L | 15 | 12 h | 6 | 72 | 16 GiB | 30 GiB | 4 GiB | 0 |
| G | 1 | 4 h | 4 | 16 | 12 GiB | 15 GiB | 2 GiB | 总设备时 ≤4 h |

- 按第 02 节每单各做一遍的极端串行上限为 `4×1+17×4+15×12+4=256` 小时、1,376 CPU 核时、保留包 80 GiB、GPU 设备时 ≤4 h。前 E00–04 合计上限 33 小时、178 核时、GPU 0。只做 E00 则为 1 小时、2 核时，不能把后面余额挪过来。复验在单内预留至少 20% CPU 与墙钟。若要求独立重新预训练且超过 4 设备小时，R21 HOLD。
~~~~~~~

### handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md ｜ L257–264 ｜ 摘录

SHA256 3265803d254a3b8b60354c2bc2e44c44cc04a5d6cbbe0fed9657996851131b03

~~~~~~~
### EV10　走势的先后顺序是否有用　〔03 · G1〕

- **假说与接口**　60m 同样的末端、过去总涨幅和波动水平，过去 32 棒的先后次序能改善未来 H32 明确先顺向的排序。按 §3 四态，非首顺的其他三种完整结局归非正，未成熟删失另列。
- **实施**　过去 32 棒从旧到新切 4 个连续 8 棒段。每段记有向收盘位移、最高最低差、绝对收盘增量和，均除以 t 的 A，起点用第一棒前收。B0 = B 加按位移、振幅、总路程字典序稳定排序的四个三元组，B1 = B 加原顺序四个三元组。维度与拟合预算一致。主比 B1−B0。另做仅末端、仅无序、逐窗独立固定种子打乱段描述子、只给最近一段。固定整列倒序可被线性模型重新命名，不能当破坏顺序的有效负控。
- **验收**　`order_pairs, order_ablation, first_hit_table`。G1 过门且超过打乱版，末端/幅度/缺失探针不能单独解释才称有顺序增量。若仅最近一段即可复现，降级为短窗信息。合成测试按 T01 锁定最近 20 棒、全局 TR 总和、末棒和段集合，交换前两段，先逐列断言 B0 不变、B1 改变。本卡封存预测及基准。只有原名单的增强版或正式增补的来源，才可另签 X20 验 G3，通过后才可进入新动作。

<a id="ev11"></a>

~~~~~~~

### handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md ｜ L525–540 ｜ 摘录

SHA256 6effa1e5e7e16fdcf50954ab1258295ed9ee5418f003bf1fcda8395bb1634dc5

~~~~~~~
### 8.1　先冻结能争取同一名额的全部试次

**最低槽数是防漏记的底数。** 首次查看该家族任何正式结果前，交 `family_manifest.json` 与可复算的 `slot_id → {gate, unit, comparator, scope, hypothesis, algorithm, input_hash, retry}`。每槽只有一个明确增量主张。下表为拟新增的首版最小清单。若已有原单、多个信号来源、方向分投、扩层、并列动作或新模型竞争同一结论，先按并集扩 m 并校准，不能各发一张单就重置 m。不得事后把不同量纲的裸指标排队挑最显著者。

**两个分母分别记**　包数管排期，唯一可晋升主张管显著性。方向、同题替代版本、跨周期、阈值和原父单凡可竞争同一结论者均须在第一次正式查看前取并集。下表是只计算这次增量的底数。最新 §10 已并入，未做的二期和扩层名额继续保留。补充前的 5 / 8 不再适用。

**先封名单再做任何选择。** 由原单、增量和层级清单枚举全部可单独过门的 slot_id。每行附 parent_id、版本、层级、方向、许可、共享出口、是否只作诊断、纳入理由、状态、p 与证据定位。独立人从工单逆向枚举，对称差须为空，主键唯一。按出口交取并集后的整数 m、分项和、去重表、同时区间组件数 K 和指纹。未知填 BLOCKED，禁止把空白当零。部署顺序、余额与当前开工数都不能决定 m。

| 账 | 最小展开示例与正式分母 |
|---|---|
| W | 父题若含 W21 一项、W22-T 一项及 S 直与弧各一、W23 四族、W25 两步，共 10。连新增 5 即至少 15。另加可晋升的 W24 轴、W26 来源、额外配置和层。W22-M 机械推导无票 |
| 行动 | 若 A31、32、33、35 各一且 A34 超时与换轨各一，父题共 6，连新增 12 即至少 18。另加所有可独立晋升的退出、版本与层。先写每个 slot，再核算，不能硬定 18 |
| 发现入口 | X20 择优前，所有能够争取同一入选结论的 E03、U、W、H、R22 等来源取唯一主张并集 D。U 至少新增 6，H 至少新增 1。只做诊断且制度上不可入选者单列。已停旧源没有复活资格。曾参与选择的失败源留账 |

**跨路线只发一次发现结论。** D 的每槽先依下文构造合法 p，再对整个 D 一次做 α=0.05 的 Holm，按 `m_D=|D|` 做对应同时下界。原族门仍守，跨族不能靠族内胜者复位。锁定各候选可比较的 G3 另在预定完整出口名单校正，发现与 G3 都过才可送行动。重复使用同一批结果时，选择过程须进入零环境和外层重放，不得把二次检验当作独立验证。不同终点不拼效应值。所有未跑、被挡、缺合法统计值者 p=1，已评失败者保留实值。首次看过才补登记的竞争只给探索性说明，重放不能把已见数据恢复成盲测。P51 从全名单重跑，V43 仅接有合法可比净值的同步列。若五族独立且各恰误放 5%，至少一家误放为 `1−0.95^5≈22.62%`。这只是反例。五个候选给 `(.02,1,1,1,1)` 时首门 .01，不得留下一个再用 .05。

~~~~~~~

### handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md ｜ L747–766 ｜ 摘录

SHA256 31a10763b30d8b33959f3238734f3e0ea85c2a0e0dd9b683e7f1fd0d4da9ff27

~~~~~~~
### 10.3　U20 / EV10 里补一个受控的长视野比较

**不改变 U20 十量、EV10 四段及 EV11 速度主问题。** 包 03 另预留一个可否决的 U 比较，固定 60m、同折、同一末端、H32 四态明确先顺的 G1。只输入 OHLC。用一个模型学习局部和慢背景的联合关系，禁止为每个尺度各选赢家。EV01 只查新增历史可用性和成本，不能碰标签。

1. 取 `h∈{8,32,128,512}` 的嵌套窗口，分别覆盖 h 个收益间隔，含起点共 h+1 个收盘。取前后半段，最长半段 256。近端 1/4/16 沿用 U20。按同约真实棒序截断，不能把跨约缺口挤掉。归一只用 t 已知的 A。所有尺度共用公式。
2. 每窗取五项。令 `x_i=s(C_{t−h+i}−C_{t−h})/A`，i 从 0 到 h。取斜率 `v=x_h/h`，离散加速度 `a=(x_h−2x_{h/2}+x_0)/(h/2)²`，通道宽度 `w=RMS(x_i−i·v)/√h`，收敛度 `q=w_后半−w_前半`（两半各自重定原点及斜率），有向回撤位置 `d=(max x−x_h)/(max x−min x)`。零幅取 0 并记掩码。a 的跨窗异号只代表不同尺度弯曲不同。**时间上变弯**另记同一 h 的 a 在 t 与 t−1 异号，零值不算翻转，供解释。w 只量价格贴近自身趋势，不能称发现某两条均线的细轨。
3. 冻结三臂。短臂是原 EV10 的有序表达。等历史臂加所有 h 的五项和同样的缺失、波动代理。联合臂在等历史臂上只加 (8,32)、(32,128)、(128,512) 三对相邻尺度，每对两列 `v短·max(0,v长)`、`max(0,−q短)·a长`。在有向无量纲原值的物理零点做门控，之后才按训练折标准化，缺失不伪作零。三对共 6 列，所有 20 项主效应保留。速度同为 +1 和同为 −1 时首列分别 1、0。收敛度与长加速度同为 −1 和同为 +1 时次列分别 −1、0。这仅改变交互表达，未断言旧主效应无法区分两者。不加可由主效应线性组合的速度差。以同一 L2、标准化、折和调参预算预测。另将每对交互的慢端改为训练内同波动层独立供体作错配负控，外折供体只能来自过去，禁止未来或跨域。实际连续 20 列与 6 列、拟合参数数目和正则次数全登记，不能把共享公式说成零复杂度。
4. **只争一个联合结论**。联合臂对短臂、等历史臂和错配对照均过 G1 与 §8.1 交并检验，才称这组尺度关系有增量。若只赢短臂，保留“历史更长可能有用”诊断。只赢波动代理或仅有长历史品种占优，不宣称懂演变。缺任一必需窗时两长臂回退短臂，不在评分后删点。同表交完整覆盖子集、全池、逐年覆盖损失、逐尺度去除、相同近 32 棒而慢前史不同的反例。增量不过不得断言所有尺度无效。
5. **归纳仍属于机器**。EV12 在训练内按原始 32/128 棒无名族交先前走势卡，另列长短窗摘要的族内分布、反向样本、相同末态不同前史、相同前史不同结局。原型与解释不得变成新过滤器。长窗不自动开启 15m。若功效或单包预算不足，优先原顺序、急逆及父单，长窗记 HOLD，不偷删对照。

### 10.4　W23 / W24 先学局部小均线簇

**先写清要分辨的失败**。同样是“20/35 顺向、价格回到夹角”，有时 5/10 在收缩后恢复，有时它们反向拉开，价格穿过 35。还有一种是价格没怎么动，20/35 自己追上来。机器要在可行动时刻区分这三者，不能把后来涨了的那条轨迹画回起点。

- **统一起点**　保留原 W23 四个独立生成器。局部新增比较用 W23 的 10/20/35 S 弯**观察首次成立**时刻建母池（快线由顺向转非正时，按父单要求检查顺序），不能等恢复再入池。未回到夹角、没有好 K、未重启、破轨与急反均留在分母。按相同固定时点和已知风险集另做阶段更新，触发后才可生成新的交易决策，禁止倒签。原 W23 确认事件的成绩单保持。新来源先过形态前置和 X20 增补许可。
- **角色**　3 为微观，5/10 为快组，20/35 为承接组。固定看 5–10、10–20、20–35 三对和 5–10–20、10–20–35 两组三线，3 只作更快视角。如果固定局部组超出原 W23 首版，先取得 W24 对相应线对与窗口的资格及 W23 增补许可。原 W24 的其他对和周期按原层级，禁止把任意一个组合有效写成同一策略的 OR。MA50/60、120/168、300/600 只在背景比较中用。相同角色能否换周期复用由检验决定。
- **时间顺序**　逐线按 RC2.1 §3.3 取有向速度、加速度、开口、间距变化和跨零。回看 32 棒，记录最近一次同向张开、价格触及两线间、快线斜率由正转非正再转正、重穿、首次同向实体且收过前棒顺向极值的确认 K。触及用当棒高低与已完成两线区间相交。同棒并列，不编造棒内次序。只用已发生事件的顺序、年龄和缺失。“拉开”取相邻有向开口为正且较前棒增加的首次完成棒，“回调”取其后第一次逆向收盘且触及承接区。先拉开之后首次回调单独建链，跨 5/10 的深回调保留，穿 35 后记失守，后续恢复另标。按有向价格变化和线自身移动分解接近距离，按速度和曲率分开记两线接力、中线笔直且慢线托底两类。
- **学习比较**　本章 L0、L1 是局部模型代号，不指旧生命周期早衰分类。此处与背景表的 P0/P1 同样仅在本章有效。同一观察点的 L0 为 V1、原历史位移、当前五线截面与末棒。L1 加上述有序过程，另给同窗口同统计量但去掉发生先后的无序对照。两臂均只用截至观察棒已经发生的历史，观察后才出现的回调或好 K 只进更新表。固定同型 L2。L1 同时对 L0 和无序版过 H32 G1，另交概率校准、早期失守、典型亏损、错失大波、同形异果、相同当前值而顺序颠倒的合成反例。逐组移除只作归因。W24 复杂版不得回救本题。
- **错误归类**　先报未触发、被拒、未成交、未成熟。可判样本报先失守后恢复、先有利后回吐、持续逆行与停滞。已成交后另报止损、超时、成本耗尽、再入再亏与错过右尾。机制可重叠，主表固定第一失败时刻，附表给交集，不以事后损失类别反向筛除。状态机只给可检验对照，模型看同一前缀自学条件概率。

~~~~~~~

### handoff/lifecycle_to_batch5_20261216/EVOLUTION_ADDENDUM_D1_2.md ｜ L812–836 ｜ 摘录

SHA256 59d9f75bad5ee11ac81872d4f45f0fe21a42a79e1f20f2934ac638d75b87f6fa

~~~~~~~
### 10.7　同一份验收表同时看胜率、效率、赔率与机会

**先锁止损，再谈胜率。** 每张适用报告逐臂列 `opportunity_id, wave_id, t0, A0, side, trigger_ts, fill_ts, qty, initial_stop_distance/A0, stop_updates, common_end, active_seconds, margin_time, net_R, exit_reason`。没有真实成交或权益时对应栏保持 NOT_AVAILABLE。沿用 RC2.1 的七项必报、原成本、资金压力、右尾和月度线。

| 维度 | 固定分母和计算 | 可以下什么结论 |
|---|---|---|
| 行情先顺 | 同一 t 收盘、H32、首次 +1.5A 与逆向 1A，明确先顺 / 全部成熟四态，另列歧义两界 | 只是路径概率。与 D8 逆行 1.5A、真实止损和扣费后盈利分开 |
| 成交胜率 | 手续费和滑点后正净值的已结交易 / 全部已结交易。平、亏另列。同波多腿先合并报整波胜平负 | 同时给每全部合格原段的正收益占比、空仓率、拒绝率和成交覆盖，不能仅报告留下的赢家 |
| 赔率与期望 | 平均正收益 W、平均亏损绝对值 L、W/L，非平局打平胜率 L/(W+L)，每段净期望 p赢·W−p亏·L | 真实零与未成交分列，Top 5% 同身份保留和去尾重算，双亏与最坏穿损都报。无亏损不报无限赔率 |
| 持仓效率 | 每臂合计净 R / 合计有仓自然日，单段内多腿按时间并集。另报净 R / 风险单位日、持仓时长中位数及 P90、总无仓等待和同段剩余时间 | 跨休市仍占用。风险单位日按每段实际开仓压力风险中尚未平掉部分的 R 单位逐时积分。账户并发另给有仓日并集，不能简单叠加 |
| 保证金效率 | 同一账户净利元 / Σ(实际冻结保证金元/10,000 × 占用自然日)，按成交、调保与结算分段积分 | 单位为元/万元日。含真实资金规则、峰值保证金、最小自由现金与挤出。无保证金证据或分母为零记 NA |
| 月度与机会 | 逐月列有效信号、可执行、成交、正净值交易、月度盯市净收益、无机会及被挤出数，完整月份补齐 | P50 建议线为有信号月 ≥90%、成交月 ≥75%、盈利月 >50%、连亏 ≤3 月。每月净正另列更强目标。无新成交的持仓月仍记损益 |

1. **同风险比较**　交易臂先冻结 t0 的可执行基础保护距离，按同一 A0 的价差和同一总风险上限换算整手。跨入场点时同距平移，不放宽、重启 H32 或独占更高保证金。原策略必须锚定绝对结构止损者，另列原制度表与等距离反事实表，缺等距执行许可不能声称入场胜率改善。退出题只改退出规则，标签写为策略胜率变化。持仓长短是结果，另报共同固定持期及共同截止对照。禁止把放宽止损或延时扛单算作信号更准。
2. **联合判词**　保留原 G4/G5/G6。G4 通过只说明相对增量。对每一对要求比较效率的非现金臂，挑战与对照在各自口径的绝对净收益同时下界均须 >0，且两边占用有正支持。否则只报实际损益、占用和下述诊断，联合效率结论 HOLD。只有同风险、同出口的整波净胜率和每原段盈利占比差的保守下界均 >0、单位时间与单位保证金净收益差的下界均 ≥0、真实净增量过门、月度机会与右尾均守住，才能称“胜率提高且效率守住”。说“效率也提高”需两项效率差下界均 >0。缺账户数据只能报局部证据。若单项相反，显式写“用时间换胜率”“低频高赔率”或“省保证金但错过右尾”等实际取舍。禁止打加权总分掩盖退步，未签最低胜率时无高胜率达标承诺。
3. **统计边界**　各比例和效率按同一次配对重采中重新汇总分子分母，整段及同步账户块重放，不能平均单笔比率。分母无效按 §3.4 处理。增量主检与各项护栏都沿用 §8.1 的同族同时界，禁止凭点值宣布双赢。联合判词只作必要证据描述，不另发晋升票。作为独立挑选标准须提前另计。释放保证金仅是可能腾出机会，V44 同步队列真正接住后才记新增收益。若 1R 在 3 日与 21 日赚到，单段时间效率分别 1/3 与 1/21 R/日，但不能假设其余 18 日必有同样好机会。
4. **固定效率检验。** 设 C、B 为挑战与对照，N 为该臂同口径净收益总额，T 为总占用。持仓用净 R 与段内有仓日，保证金用账户净元与万元日。主检对每个可判重采都算同一差 `N_C/T_C−N_B/T_B`，用 `N_C·T_B−N_B·T_C` 核对符号。负收益重采必须保留，绝不按符号切换统计量。零或缺失分母记不可判，报告次数，若有效不足或保守边界不能成立则 HOLD。现金无效率票。−15R/40 日看似高于 −10R/10 日，但两臂均亏，不能领效率改善。
5. **线性附表。** 每折先在训练侧以同单位冻结 `c=max(0,N_B(train)/T_B(train))`，报 `ΔN−c·ΔT`，再按原权重汇总。训练无可用占用则该列 NA。不得用外折收益事后定价或把附表当第二次过门机会。

### 10.8　试次、资源与反例增补

- W23 的 L1 同两对照为一个不可拆比较。W25 的 M1、P1 与冲突 I 各一，EV18 原比较一，共在 W 父族清单上预占 5 个增量主张。每个获批层若同题可晋升，另按层增加，不能从中择优。H、U 与行动底数见 §8.1。联合版若必胜全部对照，按交并法处理。选择性讲某个胜出组件一律扩族重审。
- **先做最短可判链**　不给每个组合单建一套参数网格。合包同预算，W23、W25、A31、EV21 先保父题与已登记主比较，再对增量分臂定额。新增校准必须同样完整。盲检若已算出做不完，标 HOLD、保留失败记录和未跑槽，请 ZPJ 选是否另给资源。不能用延期解锁外折、拆分子集或承诺短期出结果。 具体削减顺序与停线见 §8.3，未获余量的增量不作负面科学结论。
- **交付**　`scale_features, local_state_trace, background_match, conflict_pairs, trigger_forks, hold_ablation, win_efficiency, monthly_capacity` 及信号冻结清单。标新字段可见时刻、来源、均线角色、重聚与原生偏差、每个诊断是否有投票权。未完成时明确停在哪个模块。
- **增补验收用例，均未执行**　相同末 32 棒而不同慢前史、同父 OHLC 不同细棒均值、短线反向推进与锯齿低效、反弯后仍延续、静态空排下真实反转、15m 报警早于父级发布、无确认但原臂大赚、只靠放宽止损或多扛 18 日提高胜率、两腿重叠时间和零保证金分母。检查原始 D8 不随动作变化，真实止损和费用可变，撤掉人工目录不影响 U，删去父级动态后不应仍读到其衍生变量。
~~~~~~~

### handoff/lifecycle_to_batch5_20261216/ADDENDUM_PATTERN_ANCHOR_PREGATE_REV1_1.md ｜ L1–52 ｜ 全文

SHA256 8f150294e072dacc7a8ea634b0ce53b481c9da8a0b94e3631abafca4308100a6

~~~~~~~
# LC5 形态类工单通用前置补充约定（Rev.1.1）· 样本锚自动对质与 `H20` 手绘资产有条件几何豁免及盲 `Y` 自动分桶

- **生效属性**：`DESIGN_ADDENDUM_REV1_1_RECORDED / PENDING_GEMINI_REVIEW / NO_EXECUTION_AUTHORITY`
- **日期与签发人**：2026-12-16 · ZPJ 书面补充约定 Rev.1.1（只增修订稿，不覆盖原 v1 [ADDENDUM_PATTERN_ANCHOR_PREGATE.md](ADDENDUM_PATTERN_ANCHOR_PREGATE.md) SHA-256 `8aef24437998da0235f53424318ff211dc2801e9539a8f2297de388e115bd658`）
- **挂接基线**：挂接于冻结设计 [BLUEPRINT_RC2.md](BLUEPRINT_RC2.md)（SHA-256 `d550ceddf4dfe9e66d6812708dd8f359fbe2f1856a2d50b295f58e55c3a8c9bf`）与 [BLUEPRINT_RC2_1.md](BLUEPRINT_RC2_1.md)（SHA-256 `8496663e3e46f5491ae38f09ca81cda5b52b89029e774b7fcc2329f25a24a5fd`）
- **起草期零数据接触声明**：本次立项备案全程 **0 字节读取 `strategy-research-v2/` 内任何样本 JSON/JSONL、行情切片或图片载荷**；所有清点与几何模板提取仅在未来 ZPJ 另行书面签发 `H20` 工单后方可按本规范执行。

---

## 一、延续 v1 全部通用硬约束（零人工翻图找 Bug + 看 `Y` 重调封顶）

1. **`<= t` 五维机器自动样本锚对质硬前置**：凡存在手绘/黄金样本锚对应的形态类工单（`H20–H21`、`W21–W26` 及经形态锚进 `X20` 的候选），在揭晓未来结局 `Y` 与运行 `G1–G5` 前，必须先在严格因果 `<= t` 前缀上完成五维自动对质（① 线间序关系对齐率/越序率；② 扇面张合度与无量纲开口分布；③ 托底/持续棒数与驻留时长；④ 关键状态时序先后；⑤ 归一化形态距离分布与锚库拒识率）。对质未过严禁计算或查看 `Y`、严禁报统计胜负、**严禁向 ZPJ 抛图人工找代码/翻译差异**。
2. **盲 `Y` 预注册槽位校准 + 最小样本下限 + 看 `Y` 后 `<= 2` 次重调封顶**：
   - 各形态单发单前须同时预注册：① 允许盲 `Y` 修正的几何参数槽位；② **盲 `Y` 过滤后的母池最小非重叠独立波/样本数下限**（防盲收紧导致样本枯竭）；③ 纯代数无手绘锚子题（如 `W22-M` 路径反解）的合成真值锚或无锚豁免声明。
   - 一旦已计算或查看任何 `> t` 结局标签 `Y`，此后任何几何收紧必须升版本号、全额计入多重检验试次族预算（Holm 与 V43 WRC/SPA）、外折完整重测，且**单工单上限 `<= 2` 次**；仍未过门直接记 `HOLD` 或退役，禁止调到显著为止。
   - **人工介入唯一触发点**：仅当机器自动对质通过且统计门得出重大结论需最终拍板时，才按固定种子抽少量代表图供 ZPJ 终审确认。

---

## 二、`H20` 手绘样本资产（`strategy-research-v2/`）专项有条件几何豁免与盲 `Y` 三层自动分桶（Rev.1.1 新增）

### 1. 全局时间域铁律保持绝对不变
- **D 域统计检验池**：所有候选生成、训练拟合、统计校准（`Control-N3_v3`）、假设检验（`G1–G5`）与回测评价池严格锁定 **`< 2024-01-01 00:00:00`（项目上海墙钟 `< 1704067200`，即 `2016–2023`）**。
- **`A24`（`2024` 全年，`[1704067200, 1735689600)`）纯盲终考红线**：`2024` 全年保持 **100% 零触碰纯盲区**（仅限未来 `P52` 冻结后单次描述申请），任何形态锚提取、几何聚类、对质标尺或样本盘点**严禁触碰 `2024` 年记录**。

### 2. 有条件几何豁免 1：只借 `2025–2026` `<= t` 纯几何长相，加载前物理跳过 `2024`（`A24`）
- **适用边界（符合 `AGENTS.md` 第 8 条样本形态研究例外，但施加更严物理脱敏）**：未来 `H20` 获签盘点 `strategy-research-v2/`（含 `STR-V2-0012_入场研究_S-Trend-Pullback-Resume`、`STR-V2-0010_入场研究_K-好K`、`STR-V2-0013_离场研究_危险K`、`STR-V2-0014_离场研究_均线离场`、`STR-V2-0015_行情演变研究_NiceTrend` 等目录）时，允许仅提取 **`< 2024-01-01`** 与 **`2025–2026`** 手绘样本在锚点时刻 `t` 之前的 **`<= t` 严格因果截断、无量纲 / `ATR` 归一化纯几何形态模板**，专用于机器自动几何对质标尺。
- **`2024`（`A24`）加载前物理跳过硬门**：`H20` 扫描器在读取任何样本载荷前必须先检元数据时间戳（锚点/窗口覆盖区间）；**凡锚点、前置窗口或标注区间触及 `2024` 全年（`[1704067200, 1735689600)`）的手绘记录，必须在加载前物理跳过（`0` 字节读取其 K 线载荷、均线序列、标注点位与结局字段）**，仅在 `H20` 排除账本记 `SKIPPED_A24_BLIND_ZONE` 计数。
- **`< 2024` 折内隔离继续有效**：凡源自 `< 2024-01-01`（D 域）的手绘锚，在用于 `H21` 或 `W21–W26` 原型聚类/检索时，继续遵守外折时间因果（年份 `y` 的样本锚严禁进入外折 `v <= y` 的训练原型库）。

### 3. 有条件几何豁免 2：零未来结局（`> t`）物理剥离与 `EXPOSURE_H20_ANCHOR_WINDOWS.json` 强制挖除账本
- **零未来、零绝对价格出模**：提取出的几何锚模板必须物理剥离一切 `> t` 右侧 K 线、离场标记、事后盈亏/净推进标签、文字批注、绝对价格水平与合约月份名，仅保留相对 `C_t` 与因果 `ATR`（及均线周期 `sqrt(p/20)`）无量纲化后的 `<= t` 几何描述子。
- **严禁在 `2025–2026` 跑收益统计**：绝对禁止在 `2025–2026` 行情或手绘样本上计算 `Y`、运行 `G1–G5` 收益/胜率统计、筛选高收益锚点或按 `2025–2026` 表现调优阈值（严防幸存者偏差回流 D 域）。
- **远期 OOT 强制挖除（Mask-Out）登记**：未来 `H20` 凡读取过 `2025–2026` 手绘样本的 `<= t` 几何窗口，必须将该样本对应的 `(sample_id, directory, symbol, timeframe, prefix_start_ts, anchor_t_ts, window_sha256)` 逐条写入只增暴露账本 `EXPOSURE_H20_ANCHOR_WINDOWS.json`。未来任何经 ZPJ 另批的 `OOT_2025 / Vault_2026` 闭卷抽检，必须先加载该账本并将上述已见形态窗口及其同自然波段**强制物理挖除（Mask Out）**，杜绝自召回污染。

### 4. 有条件几何豁免 3：机器盲 `Y` 三层自动分桶（免人工翻图理样本）
- 鉴于 `STR-V2-0012_入场研究_S-Trend-Pullback-Resume` 等主库内混合了不同层级结构与多类标注，未来 `H20` **严禁**要求 ZPJ 人工逐张翻图分拣，必须在**完全盲于 `> t` 结局 `Y`** 的前提下，结合样本既有元数据标签（目录名、工具类型、画线/点位角色标签）与 `<= t` 无量纲几何特征自动聚类，按以下**三层结构体系**自动分桶并输出结构化清点摘要表与拒识/未归类清单：
  1. **第 ① 层 · 环境层（Environment / Regime Layer）**：双轨多空排列背景、`STR-V2-0015_行情演变研究_NiceTrend` 顺畅趋势主干与大级别慢线托底环境；
  2. **第 ② 层 · 结构层（Structure / Setup Layer）**：`fans` 彩虹均线扇面张合结构、`s curve` 趋势回踩再启动（缩口—止跌—再开口 / 换轨收回）核心中观结构（对应 `STR-V2-0012` 主体拆分）；
  3. **第 ③ 层 · 触发与离场 K 线层（Trigger & Exit Bar Layer）**：`STR-V2-0010_入场研究_K-好K`（入场关键触发棒几何）、`STR-V2-0013_离场研究_危险K`（逆向失速/警示棒几何）、`STR-V2-0014_离场研究_均线离场`（均线破位/收口离场结构）。

---

## 三、工单影响矩阵更新（Rev.1.1）

| 工单范围 | Rev.1.1 适用边界 |
|---|---|
| `E00`（已封板）、`E01`（已终验封板） | **零回改**：纯工程与 D 域数据桥已签收封板，不受影响 |
| `E02–E04` | **不适用手绘锚**：仅评估冻结旧队列 `W2-B v2 / E1` 波动率分母、首达路径与退出后对称性，不读取任何 `strategy-research-v2/` 数据 |
| `H20`（未来另签） | **直接执行本 Rev.1.1 第二节**：盲 `Y` 盘点 `< 2024` 与 `2025–2026` `<= t` 无量纲几何锚、加载前物理跳过 `2024`（`A24`）、生成 `EXPOSURE_H20_ANCHOR_WINDOWS.json` 与三层自动分桶清点表 |
| `H21`、`W21–W26`（未来另签） | 强制执行 `<= t` 五维自动对质硬前置、预注册盲 `Y` 槽位与最小样本下限、看 `Y` 后重调 `<= 2` 次封顶；严禁在 `2025–2026` 跑 `Y` 或将 `2024` 入锚 |
| `U20–U21`、`R20–R22` | 无手绘形态锚前置（保持原蓝图独立无约束/自监督发现定位） |
~~~~~~~

### shotcut/conversations/2026-12-16_e01_data_bridge_closure_archive.md ｜ L48–48 ｜ 摘录

SHA256 0711ecde233be390695f987c3dd71502c2057b7c9a543ab0cfb7114e63524e47

~~~~~~~
1. **历史事故 `INC-E01-S2-01` 永久台账脚注**：Step 2 v1 中 `TestCoreV1Spec17.setUpClass()`（L53–64）子进程读取 `research-ui/data_adapter.py:945,1014 -> market-data/tq-pro-archive/session_bars/futures_index/DCE_p/`（默认窗 `>= 2025-07-01..2026-11-09`）已定性为 `CONTAINED_SUBPROCESS_READ_NO_D_CONTAMINATION`；`DCE.p` 保留 D 域（`< 2024-01-01`）资格，但一切后续含 `DCE.p` 产出须继续携带 `INC-E01-S2-01` 历史脚注。
~~~~~~~

## D 终审原文与本地 Git 树清单复核

- ac93aefb 共 28 项。

- 8d65cf6abfd56ed9935862685aeca8825870b1b9 共 28 项。

上述扩展名的差异路径共 0 项。仅核对 Git 树和路径。

### Gemini CP-5 终审（ZPJ 提供） ｜ L1–49 ｜ 全文

SHA256 3b6f24dff6ffb275d5ec2222e94fd620f849977af2e4c97f6ebf52eeddd781ca

~~~~~~~
# LC5-EVO-D1.2 云端终局关口 CP-5 独立终审裁决书暨全周期结案凭证（Cloud L3 Final Sign-Off）

- **审计角色**：Cloud Gemini（`LC5-EVO-D1.2` 云端独立 L3 终审裁判，按 ZPJ 授权 `D-87` + `D-88` 执行）
- **工单编号**：`LC5-EVO-D1.2-CP5-CLOSURE-V1`
- **审计仓库与分支**：`https://github.com/zpjingok/projectai-source.git` ｜ `origin/codex/stop-r2p1-closure-archive`
- **终局签收提交（HEAD）**：`8d65cf6abfd56ed9935862685aeca8825870b1b9`
  - 全链路云端签收锚点链：
    - 只读合同基线：`ac93aefb6fe14dd1941b3144b2221b010fc1f209`
    - `CP-1`：`df29943beeeaf802469b59fcaa1273bd23842a56`（`ACCEPTED_BY_CLOUD_GEMINI`）
    - `CP-2`：`787ee7f8b3a13e69f2dcbb5226e7c2e4c2f0083c`（`ACCEPTED_BY_CLOUD_GEMINI`）
    - `CP-3`：`a136a19501688d7c1077cdb1c3eba55c84519e1f`（`ACCEPTED_BY_CLOUD_GEMINI`）
    - `CP-4`：`c264fe5ab54d125020e3a882fc8731bb47465103`（`ACCEPTED_BY_CLOUD_GEMINI`）
    - `CP-5`：`8d65cf6abfd56ed9935862685aeca8825870b1b9`（**`ACCEPTED_BY_CLOUD_GEMINI_FINAL_CLOSURE`**）
- **云端先验封存（拉取任何 `CP-5` 仓库字节前独立写入）**：
  - 封存时间戳（UTC）：`2026-12-19T03:51:10.522445+00:00`
  - 先验文件字节数与 SHA-256：`3,408` B ｜ `058895fe3da14c75ddc39ba00e07f77572914f4f0375158ead30212b365b3eac`

---

## 1. 终局工程与科学总裁决

- **工程终审结论**：**`PASS / ACCEPTED_BY_CLOUD_GEMINI @ 8d65cf6abfd56ed9935862685aeca8825870b1b9`**（**`0` 项阻塞缺陷、`0` 项非阻塞备忘**；`ADV-CP4-GEM-01..02`、`ADV-CP2-GEM-01..02`、`ADV-RT-EV16-01`、`ADV-RT-PKG05-01` 全部机检清零）。
- **本批次法定终局结案裁定（`BLUEPRINT_RC2_1.md §02 L171 & §09 P55` + `EVOLUTION_ADDENDUM_D1_2.md §2.3 & §7 EV37`）**：
  - **结案等级**：**`NO_CANDIDATE / RESEARCH_ONLY`**（`promoted_winner_count = 0`）；
  - **下游生产与锁区权限**：`auto_unblind_2025_permitted = False`、`shadow_deployment_permitted = False`、`production_config_change_permitted = False`、`NEXT_AUTHORITY = NEXT_NONE`；
  - **容器 `5A`（包 `13` / `EV37`）签收状态**：**`EV37_MASTER_ARCHIVE_CERTIFIED`**（`341` 行历史科学账本 `100%` 对账、`29` 张卡片统一主总账、`6` 类法定排除账与 `8` 项定量负结果遗产、`31` 节点 / `82` 边 Kahn 拓扑无环依赖 DAG 及 `query_archive.py` 溯源/影响传播工具、`15` 个历史官方沙盒 `30/30` 哈希对齐、包 `09–12` `EV31 / EV33 / EV35 / EV36` 法定阻塞入账）；
  - **容器 `5B`（`V40–V43` + `P55`）签收状态**：**`P55_EARLY_CLOSURE_AND_V43_S_ADAPTER_CERTIFIED`**（`V40–V42` 与 `P50–P54` 法定锁定 `NOT_RUN`；`S` 域纯标准库确定性 `White Reality Check / Hansen (2005) SPA` 检验器 `v43_spa_adapter.py` 通过 `S1..S4` 及云端独立新种子与 `SurvivorBiasTamperError` 活体攻击认证）；
  - **跨路线与锁区零污染保留凭证**：**`W` 路线（`W20–W25 / D1.2 §10.4–10.6`）、`H` 路线（`H20–H21 / EV17`）、`R` 路线（`R20–R22`）、独立单 `E04`，以及锁定数据域 `A24 (2024)`、`T5`、`OOT_2025`、`Vault_2026` 均确认为 `UNTOUCHED_ELIGIBLE_FOR_FUTURE_WORK_ORDER`（`0` 污染、`0` 消耗）**。

---

## 2. 四级证据分层核验矩阵（`REPLAYED / ARTIFACT_ONLY / DOCUMENT_ONLY / UNVERIFIED`）

| 审计项 | 证据等级 | 云端实测结果 | 结论 |
| :--- | :---: | :--- | :---: |
| Git 边界、只读保护区与零二进制审计（`c264fe5a..8d65cf6a` & `ac93aefb..8d65cf6a`） | `REPLAYED` | `CP-5` 共 `103` 项变更 `100%` 限落于 `5A`、`5B`、`runs/evolution_ledger.jsonl`、`work/LC5_EVO_CHECKPOINT_GATE.md`、`NOW.md`；累计 `763` 项变更对 `e08_backtest/core_v1/`（`FROZEN.sha256` `11/11 OK`）、`handoff/`、`knowledge/`、`AGENTS.md`、`quant_lib/`、`live_monitor/` 及 `CP-1..CP-4` 历史沙盒 `0` 字节改动；Git 全树 `0` 个 `.parquet/.npz/.npy/.pkl/.pt` | **PASS** |
| `runs/evolution_ledger.jsonl` 四重历史前缀锁与 `345` 行终局链核验 | `REPLAYED` | `L1..319`（`212,541` B, `3f95d236...`）、`L1..331`（`227,694` B, `8df1cd39...`）、`L1..341`（`241,161` B, `a24e8d8d...`）、`L1..343`（`243,412` B, `ba1f74b1...`）、`L1..345`（`245,951` B, `00ce1ee7...`）全部 `100%` 逐字节精确匹配；新增 `trial_id = 433..436`（`EV37` + `P55`）结构完整 | **PASS** |
| 外层 `13/13` 交付件与双 `*_REVIEW.zip`（`46 + 46 = 92` 文件）哈希及 `ADV-CP4-GEM-01..02` 机检 | `REPLAYED` | `13/13` 外层文件字节数与 64 位 SHA-256 与汇报摘要表逐字符 `100%` 吻合；内外同名文件 `100%` 恒等；全量 `103` 份暂存文件与双 zip 内核正则扫描 **`0` 处 `file:///Users/` 或真实宿主机路径泄露**、`0` 符号链接、`0` 路径穿越 | **PASS** |
| `CP5-GEM-CE-07`：双空白目录（`r1/r2`）+ 浅层 `/tmp` 纯标准库离线重放 | `REPLAYED` | `ev37`（单测 `OK`、`verify` `0` 错误、`24/24` 内置篡改拦截、`query_archive.py --lineage EV37 / --impact E01` 正常、`46/46` 文件重渲染逐字节恒等）与 `p55`（单测 `OK`、`verify` `0` 错误、`26/26` 内置篡改拦截、`46/46` 文件重渲染逐字节恒等）在 `r1`、`r2` 与浅层 `/tmp` 全部一次通过 | **PASS** |
| `CP5-GEM-CE-01 / 04 / 06`：AST 零禁用导入、DAG 拓扑无环与文件轨迹审计 | `REPLAYED` | 独立 AST 扫描 `40` 个 `.py` 文件 `0` 禁用导入；独立 Kahn 算法验证 `31` 节点 / `82` 边 DAG 无环且 `snapshot_registry.json` 与云端历史签收 zip 哈希一致；逐行审计 `171 + 42 = 213` 条 `file_access_trace.jsonl`：`0` 次 `.parquet` 打开、`0` 次锁区放行、`stage_sum == trace_events` | **PASS** |
| `CP5-GEM-CE-05`：云端活体导入 `v43_spa_adapter.py` 新随机种子与幸存者偏差攻击 | `REPLAYED` | 复核 `S1..S4` 全过（`S1 max_naive_t=2.739` -> `SPA_c p=0.774`；`S2` `20` 条深负策略混入下 `SPA_c p=0.000999 < WRC_unstud p=0.04995`）；云端另用全新种子构造纯噪音/强信号/零候选测试满足 `p_spa_l <= p_spa_c <= p_spa_u`，且人为删减 `49` 条败者时当场触发 `SurvivorBiasTamperError` | **PASS** |
| `CP5-GEM-CE-08`：重刷 Manifest 哈希后的跨文件语义篡改攻击（`2/2`） | `REPLAYED` | 重算 `ARTIFACT_MANIFEST.json` SHA-256 后篡改 `ev37` `promoted_winner_count: 0 -> 1`（被 `verify_ev37.py` 以 `PROMOTED_WINNER_COUNT_NONZERO`, `rc=1` 拦截）；篡改 `p55` 结案结论并开启 `auto_unblind_2025_permitted`（被 `verify_p55.py` 以 `P55_CLOSURE_VERDICT_MUTATED` & `P55_FORBIDDEN_PERMISSION_ENABLED`, `rc=1` 拦截） | **PASS** |
| 本机历史沙盒原始磁盘实体与未入库 `D` 域 `.parquet` | `ARTIFACT_ONLY` | 本机 `15` 个历史官方沙盒通过 `CP-1..CP-4` 既有云端重放记录与 `5A` 受控 `file_access_trace.jsonl` 交叉确认；`CP-5` 本身 `0` 依赖任何未入库 `.parquet` | **CONFIRMED** |

---

## 3. 本地登记收尾动作（仅限可选一笔纯文档门禁归档，严禁执行任何计算）

- 若需在 `work/LC5_EVO_CHECKPOINT_GATE.md` 与 `NOW.md` 中将 `CP-5` 状态由 `PENDING_CLOUD_GEMINI_FINAL_SIGNOFF` 更新为 **`ACCEPTED_BY_CLOUD_GEMINI @ 8d65cf6abfd56ed9935862685aeca8825870b1b9（LC5-EVO-D1.2 CLOSED: NO_CANDIDATE / RESEARCH_ONLY）`**，仅允许修改该两份状态文档（严禁暂存 `AGENTS.md` 或触碰任何沙盒/账本），随后保持 **`NEXT_NONE` 静默待命**，等待 ZPJ 拍板签发下一阶段路线（默认主线：`W20–W25` 多均线与 K 线动态结构路线）。
~~~~~~~
