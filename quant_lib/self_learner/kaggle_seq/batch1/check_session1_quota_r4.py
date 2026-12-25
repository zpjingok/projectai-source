"""Session 1 hard quota accounting & full-batch projection check (Batch 1 r4)."""
import json
from pathlib import Path
from .common import OUT, ledger


def main():
    first = json.loads((OUT / 'FIRST_ARM_RESULT.json').read_text())
    s1 = json.loads((OUT / 'paired_sessions/session1_a1/session_result.json').read_text())
    assert s1['status'] == 'PASS_SESSION_COMPLETE', f"Session 1 not passed: {s1['status']}"

    t_first_s = first['official_quota']['first_arm_delta_seconds']
    t_s1_quota_s = s1['official_quota']['session_delta_seconds']
    t_m3_s43 = s1['arm_results']['M3-B2-seed43']['worker_seconds']
    t_m0_s17 = s1['arm_results']['M0-B2-seed17']['worker_seconds']
    s1_overhead_s = max(0.0, t_s1_quota_s - max(t_m3_s43, t_m0_s17))

    # Conservative upper-bound projection for remaining 3 sessions:
    # - Session 2 (M3-s89 + M0-s43): identical heavy+light profile -> t_s1_quota_s
    # - Session 3 (M1-s17 + M0-s89): M1 is ~0.40x M3 view work (conservative 0.55x t_m3_s43 + overhead)
    # - Session 4 (M1-s43 + M1-s89): dual M1 CPU sharing (conservative 0.70x t_m3_s43 + overhead)
    # Also compute ultra-conservative worst-case where S3 & S4 each take full t_s1_quota_s!
    est_s2_s = t_s1_quota_s
    est_s3_s = 0.55 * t_m3_s43 + s1_overhead_s
    est_s4_s = 0.70 * t_m3_s43 + s1_overhead_s

    proj_base_s = t_first_s + t_s1_quota_s + est_s2_s + est_s3_s + est_s4_s
    proj_with_25pct_reserve_h = 1.25 * proj_base_s / 3600.0

    worst_case_s = t_first_s + 4.0 * t_s1_quota_s
    worst_case_with_25pct_h = 1.25 * worst_case_s / 3600.0

    trim_triggered = proj_with_25pct_reserve_h > 20.0
    disclose_gt12h = proj_with_25pct_reserve_h > 12.0

    report = {
        'status': 'TRIM_REQUIRED_M1' if trim_triggered else 'PROCEED_FULL_4_SESSIONS',
        'first_arm_official_quota_seconds': t_first_s,
        'first_arm_official_quota_hours': round(t_first_s / 3600.0, 4),
        'session1_official_quota_seconds': t_s1_quota_s,
        'session1_official_quota_hours': round(t_s1_quota_s / 3600.0, 4),
        'session1_arms_worker_seconds': {
            'M3-B2-seed43_cuda0': round(t_m3_s43, 3),
            'M0-B2-seed17_cuda1': round(t_m0_s17, 3),
            'session_overhead_seconds': round(s1_overhead_s, 3),
        },
        'cumulative_used_batch1_hours': round((t_first_s + t_s1_quota_s) / 3600.0, 4),
        'projected_total_base_hours': round(proj_base_s / 3600.0, 4),
        'projected_total_with_25pct_reserve_hours': round(proj_with_25pct_reserve_h, 4),
        'worst_case_equal_s1_base_hours': round(worst_case_s / 3600.0, 4),
        'worst_case_equal_s1_with_25pct_reserve_hours': round(worst_case_with_25pct_h, 4),
        'budget_cap_hours': 20.0,
        'manual_disclosure_threshold_hours': 12.0,
        'trim_triggered_gt20h': trim_triggered,
        'requires_gt12h_disclosure': disclose_gt12h,
        'next_action': 'TRIM_M1_LAYER_KEEP_SEEDS' if trim_triggered else 'LAUNCH_SESSION2_FULL_PLAN',
    }
    out_p = OUT / 'session1_quota_projection_r4.json'
    out_p.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    row = ledger('R4_SESSION1_QUOTA_CHECKPOINT', report['status'], report)
    report['trial_id'] = row['trial_id']
    out_p.write_text(json.dumps(report, indent=2, allow_nan=False) + '\n')
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
