"""Frozen `PortfolioRiskConfig` constants (statically audited from `quant_lib/self_learner/portfolio_sim.py`)
and canonical `D10` exact-Decimal cost/tick/settlement-day contract specs.

Pure Python 3.9.6 standard library ONLY. ZERO runtime import or open of `quant_lib/`.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, Optional, Tuple


# =============================================================================
# 1. Statically Audited `PortfolioRiskConfig` Freeze (D1.2 §7.1 & EV30 L414-443)
#    Source: `quant_lib/self_learner/portfolio_sim.py`
#      SHA-256: eb830f0e32da3ca47b43762373f73c00fc3693cd90cf5516be88b05028e55153
#      Size:    110,318 bytes
#      Lines:   L54-64 (DEFAULT_CORRELATED_PAIRS), L67-99 (PortfolioRiskConfig),
#               L115-133 (CONSTRAINED_PORTFOLIO_RISK_CONFIG), L155-209 (3-tier
#               active-in-force stop protection weights), L436-445 (wave dedup &
#               same-symbol lock), L485-634 (pair/sector/unprotected/gross caps &
#               20d rolling sector throttle & 0.25u min_allocatable_unit gate).
# =============================================================================

PORTFOLIO_SIM_STATIC_PROVENANCE: Dict[str, Any] = {
    "source_path": "quant_lib/self_learner/portfolio_sim.py",
    "sha256": "eb830f0e32da3ca47b43762373f73c00fc3693cd90cf5516be88b05028e55153",
    "size_bytes": 110318,
    "audit_mode": "STATIC_READONLY_TEXT_AUDIT_NEVER_IMPORTED_AT_RUNTIME",
    "audited_line_ranges": [
        "L54-64: DEFAULT_CORRELATED_PAIRS (9 correlated industry clusters)",
        "L67-99: PortfolioRiskConfig dataclass defaults",
        "L115-133: CONSTRAINED_PORTFOLIO_RISK_CONFIG",
        "L155-209: _active_stop_r_at, _is_position_cost_protected_at, _unprotected_units_at, _residual_risk_weight_at",
        "L436-445: scale_isomorphic_wave_dedup & same_symbol_open lock",
        "L485-634: pair/sector/unprotected/gross caps, 20d rolling throttle, 0.25u min_allocatable_unit gate",
    ],
}

DEFAULT_CORRELATED_PAIRS: Tuple[Tuple[str, ...], ...] = (
    ("SHFE.au", "SHFE.ag"),
    ("SHFE.rb", "SHFE.hc"),
    ("DCE.i", "DCE.jm"),
    ("CFFEX.IF", "CFFEX.IC"),
    ("DCE.p", "CZCE.OI"),
    ("CZCE.TA", "DCE.eg", "CZCE.MA"),
    ("CZCE.FG", "CZCE.SA"),
    ("SHFE.cu", "SHFE.al"),
    ("SHFE.ni", "SHFE.sn"),
)

D10_SECTOR_MAP: Dict[str, str] = {
    "DCE.p": "Oils_Agri",
    "CZCE.OI": "Oils_Agri",
    "DCE.lh": "Oils_Agri",
    "CZCE.SA": "Energy_Chem",
    "INE.sc": "Energy_Chem",
    "SHFE.ru": "Energy_Chem",
    "SHFE.sp": "Energy_Chem",
    "DCE.jm": "Ferrous",
    "SHFE.ni": "Metals_NewEnergy",
    "SHFE.sn": "Metals_NewEnergy",
}

ALLOWED_INITIAL_REQUEST_TIERS: Tuple[Decimal, ...] = (
    Decimal("0"),
    Decimal("0.25"),
    Decimal("0.50"),
    Decimal("0.75"),
    Decimal("1.0"),
)
ALLOWED_INITIAL_REQUEST_TIER_SET: FrozenSet[Decimal] = frozenset(ALLOWED_INITIAL_REQUEST_TIERS)


@dataclass(frozen=True)
class FrozenPortfolioRiskConfig:
    """Exact Decimal freeze of `PortfolioRiskConfig` + `D1.2 §7.1` unified risk rules."""

    name: str = "phase2_v593_res35_50_gross8_unprot5_sec2_pair1_roll20d_s22_25_m4_r50bps"
    initial_equity_cny: Decimal = Decimal("1000000.00")
    fixed_r_ref_cny: Decimal = Decimal("5000.00")
    risk_per_unit_pct: Decimal = Decimal("0.0050")
    margin_rate_conservative: Decimal = Decimal("0.15")

    enforce_concurrency_caps: bool = True
    max_positions_per_symbol: int = 1
    max_wave_cluster_risk_units: Decimal = Decimal("1.0")
    max_segment_risk_units: Decimal = Decimal("1.0")
    max_pair_risk_units: Decimal = Decimal("1.0")
    max_sector_risk_units: Decimal = Decimal("2.0")
    max_total_unprotected_units: Decimal = Decimal("5.0")
    max_total_gross_units: Decimal = Decimal("8.0")
    min_allocatable_unit: Decimal = Decimal("0.25")

    # 3-tier active-in-force stop protection weights (`C-08` ①–③, L78-81 & L185-201)
    protected_tier1_stop_r: Decimal = Decimal("0.08")
    protected_tier2_stop_r: Decimal = Decimal("1.00")
    protected_tier1_residual_weight: Decimal = Decimal("0.50")
    protected_tier2_residual_weight: Decimal = Decimal("0.35")

    # Online 20-trading-day rolling sector throttle (L82-88)
    enable_rolling_sector_throttle: bool = True
    rolling_sector_window_days: int = 20
    rolling_sector_tier1_units: Decimal = Decimal("6.0")
    rolling_sector_tier2_units: Decimal = Decimal("9.0")
    rolling_sector_min_total_units: Decimal = Decimal("4.0")
    rolling_sector_tier1_share: Decimal = Decimal("0.22")
    rolling_sector_tier2_share: Decimal = Decimal("0.25")

    # Scale-isomorphic causal wave dedup (L94-98)
    enable_scale_isomorphic_dedup: bool = True
    isomorphic_scale_ratio_min: Decimal = Decimal("0.5")
    isomorphic_scale_ratio_max: Decimal = Decimal("2.0")
    isomorphic_time_window_mult: Decimal = Decimal("2.0")
    isomorphic_min_stop_ticks: Decimal = Decimal("10.0")

    correlated_pairs: Tuple[Tuple[str, ...], ...] = DEFAULT_CORRELATED_PAIRS

    def active_protection_weights(self, active_stop_r: Decimal, stop_in_force: bool = True) -> Tuple[Decimal, Decimal]:
        """Return `(unprotected_weight, residual_weight)` strictly from **active-in-force** stop.

        Pending / unactivated stop modifications (`stop_in_force=False`) NEVER grant protection relief!
        """
        if not stop_in_force:
            return Decimal("1.0"), Decimal("1.0")
        if active_stop_r >= self.protected_tier2_stop_r:
            return Decimal("0"), self.protected_tier2_residual_weight
        if active_stop_r >= self.protected_tier1_stop_r:
            return Decimal("0"), self.protected_tier1_residual_weight
        return Decimal("1.0"), Decimal("1.0")

    def pair_cluster_for(self, symbol: str) -> Optional[str]:
        for idx, grp in enumerate(self.correlated_pairs):
            if symbol in grp:
                return "cluster_%d_%s" % (idx, "_".join(sorted(grp)))
        return None

    def sector_for(self, symbol: str) -> str:
        return D10_SECTOR_MAP.get(symbol, "Other")

    def to_frozen_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "initial_equity_cny": str(self.initial_equity_cny),
            "fixed_r_ref_cny": str(self.fixed_r_ref_cny),
            "risk_per_unit_pct": str(self.risk_per_unit_pct),
            "margin_rate_conservative": str(self.margin_rate_conservative),
            "enforce_concurrency_caps": self.enforce_concurrency_caps,
            "max_positions_per_symbol": self.max_positions_per_symbol,
            "max_wave_cluster_risk_units": str(self.max_wave_cluster_risk_units),
            "max_segment_risk_units": str(self.max_segment_risk_units),
            "max_pair_risk_units": str(self.max_pair_risk_units),
            "max_sector_risk_units": str(self.max_sector_risk_units),
            "max_total_unprotected_units": str(self.max_total_unprotected_units),
            "max_total_gross_units": str(self.max_total_gross_units),
            "min_allocatable_unit": str(self.min_allocatable_unit),
            "protected_tier1_stop_r": str(self.protected_tier1_stop_r),
            "protected_tier2_stop_r": str(self.protected_tier2_stop_r),
            "protected_tier1_residual_weight": str(self.protected_tier1_residual_weight),
            "protected_tier2_residual_weight": str(self.protected_tier2_residual_weight),
            "enable_rolling_sector_throttle": self.enable_rolling_sector_throttle,
            "rolling_sector_window_days": self.rolling_sector_window_days,
            "rolling_sector_tier1_units": str(self.rolling_sector_tier1_units),
            "rolling_sector_tier2_units": str(self.rolling_sector_tier2_units),
            "rolling_sector_min_total_units": str(self.rolling_sector_min_total_units),
            "rolling_sector_tier1_share": str(self.rolling_sector_tier1_share),
            "rolling_sector_tier2_share": str(self.rolling_sector_tier2_share),
            "enable_scale_isomorphic_dedup": self.enable_scale_isomorphic_dedup,
            "isomorphic_scale_ratio_range": [str(self.isomorphic_scale_ratio_min), str(self.isomorphic_scale_ratio_max)],
            "isomorphic_time_window_mult": str(self.isomorphic_time_window_mult),
            "isomorphic_min_stop_ticks": str(self.isomorphic_min_stop_ticks),
            "correlated_pairs": [list(p) for p in self.correlated_pairs],
            "allowed_initial_request_tiers": [str(x) for x in ALLOWED_INITIAL_REQUEST_TIERS],
            "static_source_provenance": PORTFOLIO_SIM_STATIC_PROVENANCE,
        }


FROZEN_PORTFOLIO_RISK_CONFIG = FrozenPortfolioRiskConfig()


# =============================================================================
# 2. Canonical D10 Cost Contracts (`EV03` parity + `ADV-RT-EV03-03` calendar guard)
# =============================================================================

FEE_BUFFER_MULT = Decimal("1.2")
PROVISIONAL_3RD_FEE_SYMBOLS = frozenset({"CZCE.SA", "DCE.jm", "DCE.lh", "DCE.p"})


@dataclass(frozen=True)
class D10CostContract:
    code: str
    name: str
    multiplier: Decimal
    tick: Decimal
    tick_yuan: Decimal
    fee_intraday_base_rt_yuan: Decimal
    fee_overnight_base_rt_yuan: Decimal
    fee_open_base_yuan: Decimal
    fee_close_today_base_yuan: Decimal
    fee_close_overnight_base_yuan: Decimal
    fee_src: str
    spec_src: str
    provisional_3rd_fee: bool
    note: str

    def open_fee_cny(self, lots: int, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        return self.fee_open_base_yuan * buffer_mult * Decimal(lots)

    def close_fee_cny(self, lots: int, is_close_today: bool, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        base = self.fee_close_today_base_yuan if is_close_today else self.fee_close_overnight_base_yuan
        return base * buffer_mult * Decimal(lots)

    def roundtrip_fee_cny(self, lots: int, is_close_today: bool, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        return self.open_fee_cny(lots, buffer_mult) + self.close_fee_cny(lots, is_close_today, buffer_mult)

    def conservative_max_rt_fee_per_lot(self, buffer_mult: Decimal = FEE_BUFFER_MULT) -> Decimal:
        return max(self.fee_intraday_base_rt_yuan, self.fee_overnight_base_rt_yuan) * buffer_mult

    def slippage_cny(self, lots: int, slippage_ticks: int) -> Decimal:
        return Decimal(slippage_ticks) * self.tick * self.multiplier * Decimal(lots)

    def conservative_risk_per_lot_cny(
        self,
        stop_dist_price: Decimal,
        slippage_ticks: int,
        buffer_mult: Decimal = FEE_BUFFER_MULT,
        extra_stress_per_lot_cny: Decimal = Decimal("0"),
    ) -> Decimal:
        """Exact Decimal conservative 1-lot stress loss denominator."""
        stop_loss_cny = stop_dist_price * self.multiplier
        slip_cny = Decimal(slippage_ticks) * self.tick * self.multiplier
        fee_cny = self.conservative_max_rt_fee_per_lot(buffer_mult)
        return stop_loss_cny + slip_cny + fee_cny + extra_stress_per_lot_cny


_CANONICAL_D10_RAW: Tuple[Dict[str, str], ...] = (
    {
        "code": "CZCE.OI",
        "name": "菜油",
        "multiplier": "10",
        "tick": "1.0",
        "fee_intraday_yuan": "4.0",
        "fee_overnight_yuan": "4.0",
        "fee_src": "OFF",
        "spec_src": "GEN",
        "note": "Official fee (2.0 open + 2.0 close); multiplier 10 t/lot.",
    },
    {
        "code": "CZCE.SA",
        "name": "纯碱",
        "multiplier": "20",
        "tick": "1.0",
        "fee_intraday_yuan": "3.872",
        "fee_overnight_yuan": "3.872",
        "fee_src": "3RD",
        "spec_src": "OFF",
        "note": "PROVISIONAL 3RD fee tag (1 bps reference notional -> 3.872 CNY/rt).",
    },
    {
        "code": "DCE.jm",
        "name": "焦煤",
        "multiplier": "60",
        "tick": "0.5",
        "fee_intraday_yuan": "16.718",
        "fee_overnight_yuan": "16.718",
        "fee_src": "3RD",
        "spec_src": "GEN",
        "note": "PROVISIONAL 3RD fee tag (DCE website unavailable).",
    },
    {
        "code": "DCE.lh",
        "name": "生猪",
        "multiplier": "16",
        "tick": "5.0",
        "fee_intraday_yuan": "49.536",
        "fee_overnight_yuan": "33.024",
        "fee_src": "3RD",
        "spec_src": "GEN",
        "note": "PROVISIONAL 3RD fee tag; ADV-02B-RT-02 intraday punitive close-today (49.536 > 33.024 CNY).",
    },
    {
        "code": "DCE.p",
        "name": "棕榈油",
        "multiplier": "10",
        "tick": "2.0",
        "fee_intraday_yuan": "5.0",
        "fee_overnight_yuan": "5.0",
        "fee_src": "3RD",
        "spec_src": "GEN",
        "note": "PROVISIONAL 3RD fee tag; retains historical INC-E01-S2-01 footnote (0 new exposure).",
    },
    {
        "code": "INE.sc",
        "name": "原油",
        "multiplier": "1000",
        "tick": "0.1",
        "fee_intraday_yuan": "20.0",
        "fee_overnight_yuan": "40.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee: close-today free (20.0 open + 0 close-today vs 20.0 + 20.0 overnight).",
    },
    {
        "code": "SHFE.ni",
        "name": "镍",
        "multiplier": "1",
        "tick": "10.0",
        "fee_intraday_yuan": "6.0",
        "fee_overnight_yuan": "6.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee (3.0 open + 3.0 close).",
    },
    {
        "code": "SHFE.ru",
        "name": "橡胶",
        "multiplier": "10",
        "tick": "5.0",
        "fee_intraday_yuan": "3.0",
        "fee_overnight_yuan": "6.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee: close-today free (3.0 open + 0 close-today vs 3.0 + 3.0 overnight).",
    },
    {
        "code": "SHFE.sn",
        "name": "锡",
        "multiplier": "1",
        "tick": "10.0",
        "fee_intraday_yuan": "6.0",
        "fee_overnight_yuan": "6.0",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee (3.0 open + 3.0 close).",
    },
    {
        "code": "SHFE.sp",
        "name": "纸浆",
        "multiplier": "10",
        "tick": "2.0",
        "fee_intraday_yuan": "0.938",
        "fee_overnight_yuan": "1.877",
        "fee_src": "OFF",
        "spec_src": "OFF",
        "note": "Official fee: close-today free (0.938 open + 0 close-today vs 0.938 + 0.939 overnight).",
    },
)


def _build_contract_from_raw(row: Dict[str, Any]) -> D10CostContract:
    code = str(row["code"]).strip()
    mult = Decimal(str(row["multiplier"]))
    tick = Decimal(str(row.get("core_v1_tick", row["tick"])))
    fi = Decimal(str(row["fee_intraday_yuan"]))
    fo = Decimal(str(row["fee_overnight_yuan"]))

    if fi == fo:
        f_open = fi / Decimal("2")
        f_ct = fi - f_open
        f_co = fo - f_open
    elif fi < fo:
        f_open = fi
        f_ct = Decimal("0")
        f_co = fo - fi
    else:
        f_open = fo / Decimal("2")
        f_co = fo - f_open
        f_ct = fi - f_open

    assert f_open + f_ct == fi
    assert f_open + f_co == fo
    fee_src = str(row.get("fee_src", "OFF")).strip()
    return D10CostContract(
        code=code,
        name=str(row.get("name", code)),
        multiplier=mult,
        tick=tick,
        tick_yuan=mult * tick,
        fee_intraday_base_rt_yuan=fi,
        fee_overnight_base_rt_yuan=fo,
        fee_open_base_yuan=f_open,
        fee_close_today_base_yuan=f_ct,
        fee_close_overnight_base_yuan=f_co,
        fee_src=fee_src,
        spec_src=str(row.get("spec_src", "OFF")).strip(),
        provisional_3rd_fee=(fee_src == "3RD" or code in PROVISIONAL_3RD_FEE_SYMBOLS),
        note=str(row.get("note", "")),
    )


def get_canonical_d10_cost_contracts() -> Dict[str, D10CostContract]:
    return {row["code"]: _build_contract_from_raw(row) for row in _CANONICAL_D10_RAW}


def load_and_verify_cost_contracts(cost_table_json_path: Optional[Path] = None) -> Tuple[Dict[str, D10CostContract], Dict[str, Any]]:
    canon = get_canonical_d10_cost_contracts()
    if cost_table_json_path is None:
        return canon, {"source": "canonical_offline_table", "verified_against_cost_table_json": False, "mismatches": []}
    with cost_table_json_path.open("r", encoding="utf-8") as fh:
        raw_rows = json.load(fh)
    by_code = {str(r["code"]).strip(): r for r in raw_rows}
    mismatches: List[str] = []
    out: Dict[str, D10CostContract] = {}
    for code, c_spec in sorted(canon.items()):
        if code not in by_code:
            mismatches.append("MISSING:" + code)
            continue
        loaded = _build_contract_from_raw(by_code[code])
        for fld in (
            "multiplier",
            "tick",
            "fee_intraday_base_rt_yuan",
            "fee_overnight_base_rt_yuan",
            "fee_src",
            "provisional_3rd_fee",
        ):
            if getattr(loaded, fld) != getattr(c_spec, fld):
                mismatches.append("%s.%s:%r!=%r" % (code, fld, getattr(loaded, fld), getattr(c_spec, fld)))
        out[code] = loaded
    if mismatches:
        raise ValueError("cost_table.json parity mismatch: " + "; ".join(mismatches))
    return out, {
        "source": "cost_table.json",
        "verified_against_cost_table_json": True,
        "symbols_verified": len(out),
        "mismatches": mismatches,
        "fee_buffer_mult": str(FEE_BUFFER_MULT),
        "provisional_3rd_symbols": sorted(k for k, v in out.items() if v.provisional_3rd_fee),
    }


def quantize_price_to_tick(price_float: float, tick: Decimal) -> Decimal:
    d_raw = Decimal(str(round(float(price_float), 10)))
    ticks = (d_raw / tick).to_integral_value()
    return ticks * tick


def quantize_stop_dist_to_tick(raw_dist: float, tick: Decimal, min_ticks: int = 2) -> Decimal:
    d_raw = Decimal(str(round(max(0.0, float(raw_dist)), 10)))
    n_ticks = int((d_raw / tick).to_integral_value())
    if n_ticks < min_ticks:
        n_ticks = min_ticks
    return Decimal(n_ticks) * tick


def assign_settlement_day_ids(
    open_ts_seq: List[int],
    *,
    bar_minutes: int = 60,
    enable_daily_calendar_fallback: bool = True,
) -> List[int]:
    """Causal settlement-day counter (`EV03` exact parity on intraday + `ADV-RT-EV03-03` guard).

    On intraday bars (`30m/60m/240m`), a new China futures settlement day begins whenever the prior bar
    traded during daytime (`09:00 <= prev_open_min < 15:15`) and the next bar opens `>= 15:15` of that
    day or later (or gap >= 12 days).
    `ADV-RT-EV03-03`: if a series is sparse/night-only (`bar_minutes >= 1440` or `curr_ts - prev_ts >= 20h`
    when both bars open in the night session `>= 18:00`), advance `cur_id` so two distinct night sessions
    are never merged into one settlement day.
    """
    n = len(open_ts_seq)
    if n == 0:
        return []
    ids = [0] * n
    cur_id = 0
    for i in range(1, n):
        prev_ts = int(open_ts_seq[i - 1])
        curr_ts = int(open_ts_seq[i])
        dt_sec = curr_ts - prev_ts
        if dt_sec >= 12 * 86400:
            cur_id += 1
        else:
            prev_day_start = (prev_ts // 86400) * 86400
            prev_min = (prev_ts - prev_day_start) / 60.0
            prev_in_day = 9.0 * 60.0 <= prev_min < (15.0 * 60.0 + 15.0)
            if prev_in_day and curr_ts >= prev_day_start + (15 * 60 + 15) * 60:
                cur_id += 1
            elif enable_daily_calendar_fallback:
                # ADV-RT-EV03-03: night-only sparse or >=1d bars crossing a calendar settlement boundary
                curr_day_start = (curr_ts // 86400) * 86400
                curr_min = (curr_ts - curr_day_start) / 60.0
                if bar_minutes >= 1440 and curr_day_start > prev_day_start:
                    cur_id += 1
                elif prev_min >= 18.0 * 60.0 and curr_min >= 18.0 * 60.0 and dt_sec >= 20 * 3600:
                    cur_id += 1
        ids[i] = cur_id
    return ids
