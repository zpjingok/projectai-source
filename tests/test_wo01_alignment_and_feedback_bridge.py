"""WO-01 acceptance: synthetic bars and existing pre-2025 judgments only."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import contextlib
import io
import json
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'research-ui'))
import model_review as mr
from quant_lib.self_learner.feedback_bridge import (
    DATASET_METADATA,
    is_preference_training_eligible,
    sync_workbench_judgments,
)
from quant_lib.self_learner.phase3_atlas import hinged_tube_memory as memory
from quant_lib.self_learner.phase3_atlas.seed_fast_query import (
    Stage2ApprovalRequiredError,
    build_stage1_alignment_queue_doc,
    verify_stage2_approval_receipt,
)


def _synthetic_cache(n=300, *, start_ts=1672531200, step=1800, symbol='SHFE.br2405', timeframe='30m'):
    from quant_lib.self_learner.phase3_atlas.wide_context_features import SeriesFeatureCache
    times = start_ts + np.arange(n, dtype=np.int64) * step
    base = 100.0 + np.linspace(0.0, 20.0, n) + 0.8 * np.sin(np.linspace(0.0, 12.0, n))
    return SeriesFeatureCache.from_arrays(
        open_ts=times, close_ts=times + step,
        open_p=base - 0.1, high_p=base + 0.6, low_p=base - 0.6, close_p=base + 0.1,
        symbol=symbol, timeframe=timeframe, tf_seconds=step,
    )


def test_contract_and_window_fidelity():
    times = list(range(1600000000, 1600000000 + 1800 * 180, 1800))
    sig = dict(symbol='KQ.i@SHFE.br', scoring_contract_id='SHFE.br2501',
               scoring_window_start_ts=times[50], scoring_decision_ts=times[155] + 1800,
               scoring_span_bars=106, signal_time=times[155])
    with patch.object(mr.mre, 'complete_bars', return_value={'bars': [{'time': t} for t in times]}) as loader:
        ds, cid, idx = mr.scoring_chart_rows(ROOT, sig, '30m')
        assert loader.call_args.args[1:4] == ('SHFE.br2501', '30m', 'tianqin:SHFE.br2501')
        assert idx == 155 and cid == 'tianqin:SHFE.br2501'
        assert idx - times.index(sig['scoring_window_start_ts']) + 1 == 106
        sig_bad_ts = dict(sig, scoring_decision_ts=sig['scoring_decision_ts'] + 1)
        with pytest.raises(mr.AnchorTimestampNotFoundError):
            mr.scoring_chart_rows(ROOT, sig_bad_ts, '30m')
        sig_bad_span = dict(sig, scoring_span_bars=105)
        with pytest.raises(mr.AnchorTimestampNotFoundError):
            mr.scoring_chart_rows(ROOT, sig_bad_span, '30m')

        mt4_sig = dict(symbol='XAUUSD', market='mt4', scoring_contract_id='mt4:XAUUSD',
                       scoring_window_start_ts=times[60], scoring_decision_ts=times[155] + 1800,
                       scoring_span_bars=96, signal_time=times[155])
        _, mt4_cid, mt4_idx = mr.scoring_chart_rows(ROOT, mt4_sig, '30m')
        assert loader.call_args.args[1:4] == ('XAUUSD', '30m', 'mt4:XAUUSD')
        assert mt4_cid == 'mt4:XAUUSD' and mt4_idx == 155

    # Domestic cross-lunch 30m session bar (11:15 -> 13:45 = 9000s) and morning-halt clamped bar (10:00 -> 10:15 = 900s).
    # Wall-clock timestamps stored as UTC seconds: 2024-06-12 10:00 = 1718186400, 11:15 = 1718190900.
    t_1000 = 1718186400
    t_1115 = 1718190900
    session_bars = [
        {'time': t_1000 - 1800, 'bar_end': '2024-06-12T10:00:00+08:00'},
        {'time': t_1000, 'bar_end': '2024-06-12T10:15:00+08:00'},
        {'time': t_1000 + 1800, 'bar_end': '2024-06-12T11:00:00+08:00'},
        {'time': t_1115, 'bar_end': '2024-06-12T13:45:00+08:00'},
    ]
    with patch.object(mr.mre, 'complete_bars', return_value={'bars': session_bars}):
        lunch_sig = dict(symbol='SHFE.br2409', scoring_contract_id='SHFE.br2409',
                         anchor_t_star=t_1115, signal_time=t_1115,
                         scoring_decision_ts=t_1115 + 9000, anchor_t_star_close=t_1115 + 9000,
                         scoring_window_start_ts=t_1000 - 1800, scoring_span_bars=4)
        _, cid_l, idx_l = mr.scoring_chart_rows(ROOT, lunch_sig, '30m')
        assert cid_l == 'tianqin:SHFE.br2409' and idx_l == 3
        with pytest.raises(mr.AnchorTimestampNotFoundError):
            mr.scoring_chart_rows(ROOT, dict(lunch_sig, scoring_decision_ts=t_1115 + 9001, anchor_t_star_close=t_1115 + 9001), '30m')

        halt_sig = dict(symbol='SHFE.br2409', scoring_contract_id='SHFE.br2409',
                        anchor_t_star=t_1000, signal_time=t_1000,
                        scoring_decision_ts=t_1000 + 900, anchor_t_star_close=t_1000 + 900,
                        scoring_window_start_ts=t_1000 - 1800, scoring_span_bars=2)
        _, cid_h, idx_h = mr.scoring_chart_rows(ROOT, halt_sig, '30m')
        assert cid_h == 'tianqin:SHFE.br2409' and idx_h == 1
        with pytest.raises(mr.AnchorTimestampNotFoundError):
            mr.scoring_chart_rows(ROOT, dict(halt_sig, scoring_decision_ts=t_1000 + 901, anchor_t_star_close=t_1000 + 901), '30m')

    # Raw Tianqin bar without bar_end (carries source_time) verifies via clamp_session_close_ts (10:00 -> 10:15 = 900s).
    raw_tq_bars = [
        {'time': t_1000 - 1800, 'source_time': '2024-06-12T09:30:00+08:00'},
        {'time': t_1000, 'source_time': '2024-06-12T10:00:00+08:00'},
        {'time': t_1000 + 1800, 'source_time': '2024-06-12T10:30:00+08:00'},
    ]
    with patch.object(mr.mre, 'complete_bars', return_value={'bars': raw_tq_bars}):
        raw_halt_sig = dict(symbol='SHFE.br2409', scoring_contract_id='SHFE.br2409',
                            anchor_t_star=t_1000, signal_time=t_1000,
                            scoring_decision_ts=t_1000 + 900,
                            scoring_window_start_ts=t_1000 - 1800, scoring_span_bars=2)
        _, _, idx_rh = mr.scoring_chart_rows(ROOT, raw_halt_sig, '30m')
        assert idx_rh == 1
        with pytest.raises(mr.AnchorTimestampNotFoundError):
            mr.scoring_chart_rows(ROOT, dict(raw_halt_sig, scoring_decision_ts=t_1000 + 901), '30m')


def test_general_queue_exporters_preserve_identity_and_window(tmp_path):
    from quant_lib.self_learner.phase3_atlas import seed_fast_query as sfq
    from quant_lib.self_learner.phase3_atlas import strategy_native_distiller as snd
    from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import CompactBarBaseTable, CompactBarEntry, TwinCandidateStage1

    cache = _synthetic_cache(n=260, symbol='SHFE.br2405', timeframe='30m')
    t_idx = 200
    w_bars = 84
    hl_start = t_idx - w_bars
    fake_twin = TwinCandidateStage1(
        rank=1, candidate_id='dom:SHFE.br2405:30m:1', market='domestic', source_kind='futures_contracts',
        symbol='SHFE.br', contract_id='SHFE.br2405', timeframe='30m', fms=(10, 20, 35), sgn=1,
        bar_idx=t_idx, t_star=int(cache.open_ts[t_idx]), t_star_close=int(cache.close_ts[t_idx]),
        representative_confirmed_at=int(cache.close_ts[t_idx]), wave_first_eligible_ts=int(cache.close_ts[t_idx - 2]),
        wave_span_bars=3, window_bars=w_bars, highlight_start_ts=int(cache.open_ts[hl_start]),
        highlight_end_ts=int(cache.close_ts[t_idx]), d_final=0.1, d_traj=0.1, d_shape=0.1,
        d_rhythm=0.1, d_wide_quantile=0.1, features_18=np.zeros(18), trajectory_84=np.zeros(84),
        d_fsm=0.0, nearest_anchor_id='S-SYN',
    )
    fake_mt4 = TwinCandidateStage1(
        rank=2, candidate_id='mt4:XAUUSD:30m:2', market='mt4', source_kind='mt4',
        symbol='XAUUSD', contract_id='mt4:XAUUSD', timeframe='30m', fms=(10, 20, 35), sgn=1,
        bar_idx=t_idx, t_star=int(cache.open_ts[t_idx]), t_star_close=int(cache.close_ts[t_idx]),
        representative_confirmed_at=int(cache.close_ts[t_idx]), wave_first_eligible_ts=int(cache.close_ts[t_idx - 2]),
        wave_span_bars=3, window_bars=w_bars, highlight_start_ts=int(cache.open_ts[hl_start]),
        highlight_end_ts=int(cache.close_ts[t_idx]), d_final=0.12, d_traj=0.12, d_shape=0.12,
        d_rhythm=0.12, d_wide_quantile=0.12, features_18=np.zeros(18), trajectory_84=np.zeros(84),
        d_fsm=0.0, nearest_anchor_id='S-SYN',
    )
    fake_scan = SimpleNamespace(
        status='OK', locked_fms=(10, 20, 35), trajectory_window_bars=w_bars, window_mode='dev_2y',
        funnel=SimpleNamespace(to_dict=lambda: {'n_same_fms_scanned': 2, 'n_top20_emitted': 2}),
        rank15_d_final=0.12, scarcity_threshold=0.38, scarcity_message='',
        top_twins=[fake_twin, fake_mt4], cross_scale_appendix=[],
        seed_vs_top10_geometry={'top10_d_final_mean': 0.11}, seed_phase_envelope={'active': False},
    )
    sample_doc = {
        'id': 'S-SYN', 'symbol': 'SHFE.br', 'contract_id': 'tianqin:SHFE.br2405',
        'timeframe': '30m', 'direction': 'long', 'main_judgment_time': int(cache.open_ts[t_idx]),
    }
    entry = CompactBarEntry('domestic', 'futures_contracts', 'KQ.i@SHFE.br', 'SHFE.br2405', '30m', cache)
    table = CompactBarBaseTable(entries=(entry,))

    with patch('quant_lib.self_learner.phase3_atlas.live_bar_window_scanner.scan_stage1_twins', return_value=fake_scan):
        res = sfq.run_stage1_align(
            task_id='syn_align', sample=sample_doc, seed_cache=cache, fms=(10, 20, 35),
            anchor_override=int(cache.open_ts[t_idx]), allow_zero_fsm=True, force_fms=True,
            base_table=table, queues_dir=tmp_path / 'q1', out_dir=tmp_path / 'out1',
        )
    s1_doc = json.loads(Path(res['queue_path']).read_text(encoding='utf-8'))
    s1_sig, mt4_sig = s1_doc['signals'][0], s1_doc['signals'][1]
    assert s1_sig['scoring_contract_id'] == 'SHFE.br2405'
    assert s1_sig['symbol'] == 'SHFE.br2405' and s1_sig['contract_id'] == 'tianqin:SHFE.br2405'
    assert mt4_sig['scoring_contract_id'] == 'mt4:XAUUSD'
    assert mt4_sig['symbol'] == 'XAUUSD' and mt4_sig['contract_id'] == 'mt4:XAUUSD'
    assert s1_sig['scoring_span_bars'] == w_bars + 1
    assert s1_sig['rank_index'] == 1 and mt4_sig['rank_index'] == 2
    assert s1_sig['active_ma_periods'] == [10, 20, 35]
    bars_payload = {'bars': [{'time': int(t)} for t in cache.open_ts]}
    with patch.object(mr.mre, 'complete_bars', return_value=bars_payload) as loader:
        _, cid, idx = mr.scoring_chart_rows(ROOT, s1_sig, '30m')
        assert loader.call_args.args[1:4] == ('SHFE.br2405', '30m', 'tianqin:SHFE.br2405')
        assert cid == 'tianqin:SHFE.br2405' and idx == t_idx
        _, cid_m, idx_m = mr.scoring_chart_rows(ROOT, mt4_sig, '30m')
        assert loader.call_args.args[1:4] == ('XAUUSD', '30m', 'mt4:XAUUSD')
        assert cid_m == 'mt4:XAUUSD' and idx_m == t_idx

    native_res = snd.generate_native_stage1_alignment_queue(
        task_id='syn_native', base_table=table,
        signal_fn=lambda sc: [(t_idx, 1)],
        fms=(10, 20, 35), queues_dir=tmp_path / 'q2',
    )
    n_doc = json.loads(Path(native_res['queue_path']).read_text(encoding='utf-8'))
    n_sig = n_doc['signals'][0]
    assert n_sig['scoring_contract_id'] == 'SHFE.br2405'
    assert n_sig['symbol'] == 'SHFE.br2405'
    assert n_sig['contract_id'] == 'tianqin:SHFE.br2405'
    assert n_sig['rank_index'] == 1
    assert n_sig['active_ma_periods'] == [10, 20, 35]
    assert n_sig['candidate_uid'] == f"syn_native:SHFE.br2405:30m:{int(cache.close_ts[t_idx])}"
    with patch.object(mr.mre, 'complete_bars', return_value=bars_payload) as loader:
        _, cid2, idx2 = mr.scoring_chart_rows(ROOT, n_sig, '30m')
        assert loader.call_args.args[1:4] == ('SHFE.br2405', '30m', 'tianqin:SHFE.br2405')
        assert cid2 == 'tianqin:SHFE.br2405' and idx2 == t_idx


def test_feedback_bridge_idempotent():
    rows = sync_workbench_judgments(ROOT)
    paths = [ROOT / 'strategy-research-v2' / name for name in ('human_feedback_ledger.jsonl', 'visual_memory_ledger.jsonl')]
    before = [p.read_bytes() for p in paths]
    assert sync_workbench_judgments(ROOT) == rows
    assert before == [p.read_bytes() for p in paths]
    expected = {'S-0374': {'MATCH': 0, 'MISMATCH': 8, 'UNSURE': 2},
                'S-0833': {'MATCH': 9, 'MISMATCH': 1}, 'S-0839': {'MATCH': 8, 'UNLABELED': 2}}
    for seed, counts in expected.items():
        subset = [r for r in rows if r['queue_id'] == f'hinged_tube_{seed}_alignment_queue']
        assert len(subset) == len({r['card_id'] for r in subset}) == 10
        assert +Counter(r['shape_label'] for r in subset) == +Counter(counts)
        assert all(r['git_commit'] != 'UNVERIFIED' and r['metric_version'] != 'UNVERIFIED' for r in subset)
        assert all(r['label'] != 'DISLIKE' and r['entry_label'] == 'UNLABELED' for r in subset if r['shape_label'] == 'UNLABELED')
        for path in paths:
            saved = {}
            for line in path.read_text(encoding='utf-8').splitlines():
                record = json.loads(line)
                if record.get('bridge_source') == 'workbench_v1' and record.get('queue_id') == f'hinged_tube_{seed}_alignment_queue':
                    saved[record['card_id']] = record
            assert Counter(r['shape_label'] for r in saved.values()) == +Counter(counts)
    assert all(before)
    h_lines = [json.loads(l) for l in paths[0].read_text(encoding='utf-8').splitlines() if l.strip()]
    v_lines = [json.loads(l) for l in paths[1].read_text(encoding='utf-8').splitlines() if l.strip()]
    assert len(h_lines) == len(v_lines)
    assert not any(r.get('metric_version') == 'tube_v3_1' and r.get('wave_id') is None and r.get('bridge_source') is None for r in v_lines)


def test_feedback_bridge_transitions_revoke_versions_and_concurrency(tmp_path):
    qdir = tmp_path / 'strategy-research-v2/MR-模型复盘/research_queues'
    qdir.mkdir(parents=True)
    sig = dict(signal_id='c1', symbol='SHFE.br2405', scoring_contract_id='SHFE.br2405',
               timeframe='30m', micro_tf='30m', direction='long',
               scoring_decision_ts=1710000000, anchor_t_star_close=1710000000,
               wave_first_eligible_ts=1709996400, representative_confirmed_at=1710000000)
    q_doc = dict(queue_id='syn_q', alignment_session_hash='v1', signals=[sig], seed_anchor={'slot_id': 'slotA'})
    (qdir / 'syn_q.json').write_text(json.dumps(q_doc), encoding='utf-8')
    jpath = qdir / 'syn_q.judgments.jsonl'

    # Non-git root + missing git_commit falls back to UNVERIFIED without crashing;
    # and missing metric_version does not match review.json with None == None.
    review_dir = tmp_path / 'runs/hinged_tube_reviews/'
    review_dir.mkdir(parents=True)
    (review_dir / 'review.json').write_text(json.dumps({'candidates': [{'candidate_id': 'c1', 'seg_diffs': [9.0] * 6}]}), encoding='utf-8')

    def append_ev(ev):
        with jpath.open('a', encoding='utf-8') as f:
            f.write(json.dumps(ev) + '\n')

    def latest_in_ledger():
        p = tmp_path / 'strategy-research-v2/human_feedback_ledger.jsonl'
        return [json.loads(l) for l in p.read_text(encoding='utf-8').splitlines() if l.strip()][-1]

    append_ev({'card_id': 'c1', 'label': 'note', 'shape_label': 'MATCH', 'entry_label': 'TAKE', 'queue_version': 'v1'})
    rows = sync_workbench_judgments(tmp_path)
    assert rows[0]['git_commit'] == 'UNVERIFIED' and rows[0]['metric_version'] == 'UNVERIFIED'
    assert 'seg_diffs' not in rows[0]
    assert latest_in_ledger()['shape_label'] == 'MATCH'

    # Flip MATCH -> MISMATCH -> MATCH -> clear(UNLABELED): latest ledger entry must track every transition!
    append_ev({'card_id': 'c1', 'label': 'note', 'shape_label': 'MISMATCH', 'queue_version': 'v1'})
    sync_workbench_judgments(tmp_path)
    assert latest_in_ledger()['shape_label'] == 'MISMATCH'

    append_ev({'card_id': 'c1', 'label': 'note', 'shape_label': 'MATCH', 'entry_label': 'TAKE', 'queue_version': 'v1'})
    sync_workbench_judgments(tmp_path)
    assert latest_in_ledger()['shape_label'] == 'MATCH'

    append_ev({'card_id': 'c1', 'label': 'clear', 'queue_version': 'v1'})
    sync_workbench_judgments(tmp_path)
    assert latest_in_ledger()['shape_label'] == 'UNLABELED'
    assert latest_in_ledger()['entry_label'] == 'UNLABELED'

    # Idempotent under concurrent writers.
    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda _: sync_workbench_judgments(tmp_path), range(4)))
    assert all(r == results[0] for r in results)
    for name in ('human_feedback_ledger.jsonl', 'visual_memory_ledger.jsonl'):
        lines = (tmp_path / 'strategy-research-v2' / name).read_text(encoding='utf-8').splitlines()
        parsed = [json.loads(l) for l in lines if l.strip()]
        assert parsed[-1]['shape_label'] == 'UNLABELED'

    # Post-2024 MT4 boundary (>= 2025-01-01 Beijing = 1735660800 UTC) must raise.
    q_mt4 = dict(q_doc, queue_id='mt4_q', signals=[dict(sig, market='mt4', scoring_contract_id='mt4:XAUUSD', scoring_decision_ts=1735660800)])
    (qdir / 'mt4_q.json').write_text(json.dumps(q_mt4), encoding='utf-8')
    (qdir / 'mt4_q.judgments.jsonl').write_text(json.dumps({'card_id': 'c1', 'label': 'note', 'shape_label': 'MATCH', 'queue_version': 'v1'}) + '\n', encoding='utf-8')
    with pytest.raises(ValueError):
        sync_workbench_judgments(tmp_path, queue_id='mt4_q')


def test_judge_save_sync_failure_no_duplicate_retry(tmp_path):
    qdir = tmp_path / 'strategy-research-v2/MR-模型复盘/research_queues'
    qdir.mkdir(parents=True)
    times = list(range(1700000000, 1700000000 + 1800 * 160, 1800))
    sig = dict(
        signal_id='c1', symbol='SHFE.br2405', scoring_contract_id='SHFE.br2405',
        contract_id='tianqin:SHFE.br2405', timeframe='30m', micro_tf='30m', direction='long',
        signal_time=times[120], scoring_decision_ts=times[120] + 1800,
        scoring_window_start_ts=times[60], scoring_span_bars=61,
        active_ma_periods=[20, 35], anchor_t_star_close=times[120] + 1800,
        wave_first_eligible_ts=times[118] + 1800, representative_confirmed_at=times[120] + 1800,
    )
    q_doc = dict(queue_id='q_fail', title='Sync fail test', alignment_session_hash='h1',
                 git_commit='abc123', metric_version='tube_v3_1', seed_anchor={'slot_id': 'slotA'}, signals=[sig])
    (qdir / 'q_fail.json').write_text(json.dumps(q_doc), encoding='utf-8')
    rev = mr.ModelReview(tmp_path, tmp_path / 'strategy-research-v2')
    bars_ds = {'dataset_id': 'ds1', 'contract_id': 'tianqin:SHFE.br2405', 'symbol': 'SHFE.br2405',
               'timeframe': '30m', 'bars': [{'time': t, 'open': 10.0, 'high': 11.0, 'low': 9.0, 'close': 10.5} for t in times]}
    with patch.object(mr.mre, 'complete_bars', return_value=bars_ds), \
         patch.object(mr, '_freeze', return_value='snap1'), \
         patch.object(mr.live_market_snapshots, 'get_snapshot', return_value=bars_ds), \
         patch('quant_lib.self_learner.feedback_bridge.sync_workbench_judgments', side_effect=OSError('disk full')):
        res = rev.judge_research_queue_card('q_fail', 'c1', {'label': 'note', 'shape_label': 'MATCH', 'future_visible': False})
    assert res['bridge_sync'] == {'ok': False, 'error': 'disk full'}
    assert res['judgment']['shape_label'] == 'MATCH' and res['judgment']['future_visible'] is False
    assert len((qdir / 'q_fail.judgments.jsonl').read_text(encoding='utf-8').splitlines()) == 1
    # Catch-up sync later succeeds idempotently with zero duplicate entries.
    rows = sync_workbench_judgments(tmp_path, queue_id='q_fail')
    assert len(rows) == 1 and rows[0]['shape_label'] == 'MATCH' and rows[0]['future_visible'] is False


def test_small_sample_weight_freeze_aes_archive_and_stale_guards(tmp_path):
    assert DATASET_METADATA['AES-审美复核/labels.jsonl']['dataset_tier'] == 'legacy_aesthetic_v1_archived'
    assert not is_preference_training_eligible('strategy-research-v2/AES-审美复核/labels.jsonl')
    assert not is_preference_training_eligible({'source_dataset': 'AES-审美复核/labels.jsonl', 'label': 'LIKE', 'wave_id': 'w1'})
    assert not is_preference_training_eligible({'dataset_tier': 'legacy_aesthetic_v1_archived', 'label': 'LIKE', 'wave_id': 'w1'})
    assert not is_preference_training_eligible({'queue_tier': 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2', 'label': 'LIKE', 'wave_id': 'w1'})
    assert not is_preference_training_eligible({'metric_version': 'UNVERIFIED', 'label': 'LIKE', 'wave_id': 'w1'})

    seed, review, slot = 'seed', 'review', 'slot'
    ledger, weights = memory.memory_paths(tmp_path, slot)
    ledger.parent.mkdir(parents=True)
    weights.parent.mkdir(parents=True)
    # Archived AES rows, old metric rows, and diagnostic rows must all be excluded by memory().
    ignored_rows = [
        dict(slot_id=slot, metric_version='old_v2', candidate_id='old', label='DISLIKE', wave_id='w_old', seg_diffs=[1.] * 6, profile=np.ones((6, 61)).tolist()),
        dict(slot_id=slot, metric_version=memory.METRIC_VERSION, candidate_id='aes', source_dataset='AES-审美复核/labels.jsonl', label='DISLIKE', wave_id='w_aes', seg_diffs=[1.] * 6, profile=np.ones((6, 61)).tolist()),
        dict(slot_id=slot, metric_version=memory.METRIC_VERSION, candidate_id='diag', queue_tier='DIAGNOSTIC_UNQUALIFIED_NO_STAGE2', label='DISLIKE', wave_id='w_diag', seg_diffs=[1.] * 6, profile=np.ones((6, 61)).tolist()),
    ]
    ledger.write_text('\n'.join(json.dumps(r) for r in ignored_rows) + '\n', encoding='utf-8')
    weight_doc = dict(metric_version='old_v2', weights=[4.] * 6)
    weights.write_text(json.dumps(weight_doc), encoding='utf-8')
    rows_read, w_read = memory.memory(tmp_path, slot)
    assert rows_read == [] and np.array_equal(w_read, np.ones(6))

    weight_doc = dict(metric_version=memory.METRIC_VERSION, weights=[1.] * 6)
    weights.write_text(json.dumps(weight_doc), encoding='utf-8')
    before = weights.read_bytes(), weights.stat().st_mtime_ns
    (tmp_path / 'runs' / f'hinged_tube_{seed}_review.json').write_text(json.dumps({'review_id': review}), encoding='utf-8')
    rows = [dict(rank=i + 1, candidate_id=str(i), wave_id='same-physical-wave',
                 seg_diffs=[1.] * 6, profile=np.ones((6, 61)).tolist()) for i in range(29)]
    manifest = dict(metric_version=memory.METRIC_VERSION, seed_id=seed, review_id=review, slot_id=slot, candidates=rows)
    with pytest.raises(ValueError):
        memory.feedback(tmp_path, seed, manifest, [1], [], review_id='stale')
    memory.feedback(tmp_path, seed, manifest, [1], list(range(2, 30)), review_id=review)
    assert (weights.read_bytes(), weights.stat().st_mtime_ns) == before
    assert ledger.read_text(encoding='utf-8')
    with pytest.raises(ValueError):
        memory.feedback(tmp_path, seed, manifest, [1], [], review_id=review)
    assert not memory.weight_update_diagnostics([dict(wave_id=str(i), label='LIKE') for i in range(40)])['can_update']
    # Archived / diagnostic rows never count toward wave threshold even if passed directly.
    assert not memory.weight_update_diagnostics(
        [dict(wave_id=f'p{i}', label='LIKE', dataset_tier='legacy_aesthetic_v1_archived') for i in range(20)]
        + [dict(wave_id=f'n{i}', label='DISLIKE', queue_tier='DIAGNOSTIC_UNQUALIFIED_NO_STAGE2') for i in range(20)]
    )['can_update']
    # Reaching >=30 independent waves and >=8 per class unlocks weight update.
    review2 = 'review2'
    (tmp_path / 'runs' / f'hinged_tube_{seed}_review.json').write_text(json.dumps({'review_id': review2}), encoding='utf-8')
    rows2 = [dict(rank=i + 1, candidate_id=f'u{i}', wave_id=f'wave-{i}',
                  seg_diffs=[0.1 if i < 15 else 0.4] * 6, profile=np.ones((6, 61)).tolist()) for i in range(30)]
    manifest2 = dict(metric_version=memory.METRIC_VERSION, seed_id=seed, review_id=review2, slot_id=slot, candidates=rows2)
    updated = memory.feedback(tmp_path, seed, manifest2, list(range(1, 16)), list(range(16, 31)), review_id=review2)
    assert np.all(updated > 1.0)
    assert json.loads(weights.read_text(encoding='utf-8'))['metric_version'] == memory.METRIC_VERSION


def test_diagnostic_never_unlocks_stage2_anti_bypass(tmp_path):
    # 1. Direct diagnostic queue blocked.
    with pytest.raises(Stage2ApprovalRequiredError):
        verify_stage2_approval_receipt({'approved_for_stage2': True}, review_queue={'queue_tier': 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'})
    # 2. Diagnostic queue built via general helper binds queue_tier into alignment_session_hash.
    diag_q = build_stage1_alignment_queue_doc(
        task_id='syn_case', channel='sample_atlas', title='diag', note='diag',
        seed_anchor={'anchor_id': 'S1'}, funnel={'queue_tier': 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'},
        scan_status='READY', signals=[{'signal_id': 'a', 'queue_tier': 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'}],
    )
    diag_receipt = {'task_id': 'syn_case', 'approved_for_stage2': True, 'alignment_session_hash': diag_q['alignment_session_hash']}
    with pytest.raises(Stage2ApprovalRequiredError):
        verify_stage2_approval_receipt(diag_receipt, review_queue=diag_q)
    # 3. Stripping surface markers (top-level + funnel + seed_anchor + signal) still fails via hash mismatch!
    tampered = json.loads(json.dumps(diag_q))
    tampered.pop('queue_tier', None)
    tampered['funnel'].pop('queue_tier', None)
    tampered['seed_anchor'].pop('queue_tier', None)
    tampered['signals'][0].pop('queue_tier', None)
    with pytest.raises(Stage2ApprovalRequiredError):
        verify_stage2_approval_receipt(diag_receipt, review_queue=tampered)
    # 4. Reusing a valid formal receipt against a diagnostic queue fails.
    formal_q = build_stage1_alignment_queue_doc(
        task_id='syn_formal', channel='sample_atlas', title='formal', note='formal',
        seed_anchor={'anchor_id': 'S1'}, funnel={}, scan_status='READY', signals=[{'signal_id': 'a'}],
    )
    formal_receipt = {'task_id': 'syn_formal', 'approved_for_stage2': True, 'alignment_session_hash': formal_q['alignment_session_hash']}
    assert verify_stage2_approval_receipt(formal_receipt, review_queue=formal_q)['approved_for_stage2'] is True
    with pytest.raises(Stage2ApprovalRequiredError):
        verify_stage2_approval_receipt(formal_receipt, review_queue=diag_q)
    # 5. Non-existent queue path raises Stage2ApprovalRequiredError cleanly.
    with pytest.raises(Stage2ApprovalRequiredError):
        verify_stage2_approval_receipt(formal_receipt, review_queue=tmp_path / 'missing_queue.json')


def test_export_identity_diagnostic_isolation_and_synthetic_scan_gate(tmp_path):
    from quant_lib.self_learner.phase3_atlas import hinged_tube_render as render
    from quant_lib.self_learner.phase3_atlas import hinged_tube_review as review
    from quant_lib.self_learner.phase3_atlas.live_bar_window_scanner import CompactBarEntry, WaveConfirmation
    from quant_lib.self_learner.phase3_atlas.seed_fast_query import write_stage1_alignment_queue

    cache = _synthetic_cache(n=300, start_ts=1672531200, step=1800, symbol='SHFE.br2405', timeframe='30m')
    entry = CompactBarEntry('domestic', 'futures_contracts', 'SHFE.br', 'SHFE.br2405', '30m', cache)
    role = {'lead': 20, 'hinge': 35, 'slot': 'FAMILY_TREND_MULTI_RAIL', 'fb3': 1.0}
    profile = np.tile(np.linspace(0, 1, 61), (6, 1))
    candidate = ((0, 150, .2, np.zeros(6), profile, (20, 35, 50, 60)),
                 WaveConfirmation(int(cache.close_ts[151]), int(cache.close_ts[149]), 2))
    (tmp_path / 'strategy-research-v2').mkdir()
    writer = lambda doc: write_stage1_alignment_queue(doc, queues_dir=tmp_path / 'queues')
    with patch.object(render, 'write_stage1_alignment_queue', writer):
        formal_queue, formal_png = render.export(tmp_path, 'seed', profile, role, 1, [entry], [candidate],
                                                 seed_chart=(cache, 150), funnel={'weights_used': [1.] * 6, '_diagnostic_selected': [candidate]})
    # When formal hits exist (<10), export() returns formal paths while diagnostic files are emitted separately.
    assert formal_queue.name == 'hinged_tube_seed_alignment_queue.json'
    assert formal_png.name == 'hinged_tube_seed_overlay.png' and formal_png.is_file()
    diag_queue = tmp_path / 'queues/hinged_tube_seed_diagnostic_alignment_queue.json'
    diag_png = tmp_path / 'runs/hinged_tube_seed_diagnostic_overlay.png'
    assert diag_queue.is_file() and diag_png.is_file()
    doc = json.loads(diag_queue.read_text(encoding='utf-8'))
    sig = doc['signals'][0]
    assert doc['queue_tier'] == 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
    assert sig['queue_tier'] == 'DIAGNOSTIC_UNQUALIFIED_NO_STAGE2'
    assert sig['wave_id'] is None
    assert sig['scoring_contract_id'] == 'SHFE.br2405'
    assert sig['scoring_span_bars'] == 106
    assert sig['scoring_window_start_ts'] == int(cache.open_ts[45])
    assert sig['candidate_uid'] == f"{sig['run_id']}:SHFE.br2405:30m:{int(cache.close_ts[150])}"
    assert sig['rank_index'] == 1 and sig['active_ma_periods'] == [20, 35, 50, 60]
    # Formal PNG and review manifest were NOT overwritten by diagnostic export!
    formal_manifest = json.loads((tmp_path / 'runs/hinged_tube_seed_review.json').read_text(encoding='utf-8'))
    diag_manifest = json.loads((tmp_path / 'runs/hinged_tube_seed_diagnostic_review.json').read_text(encoding='utf-8'))
    assert formal_manifest['review_id'] != diag_manifest['review_id']
    formal = json.loads(formal_queue.read_text(encoding='utf-8'))
    assert len(formal['signals']) == 1 and 'queue_tier' not in formal and formal['signals'][0]['wave_id'] is not None

    # When selected == [], export() returns diagnostic paths while formal empty queue/overlay still persist separately.
    with patch.object(render, 'write_stage1_alignment_queue', writer):
        empty_ret_q, empty_ret_png = render.export(tmp_path, 'seed_empty', profile, role, 1, [entry], [],
                                                   seed_chart=(cache, 150), funnel={'weights_used': [1.] * 6, '_diagnostic_selected': [candidate]})
    assert empty_ret_q.name == 'hinged_tube_seed_empty_diagnostic_alignment_queue.json'
    assert empty_ret_png.name == 'hinged_tube_seed_empty_diagnostic_overlay.png' and empty_ret_png.is_file()
    assert (tmp_path / 'queues/hinged_tube_seed_empty_alignment_queue.json').is_file()
    assert (tmp_path / 'runs/hinged_tube_seed_empty_overlay.png').is_file()

    # Synthetic true_ma24 gate + same-slot quantiles + diagnostic dedup (migrated safely to <=2024 synthetic fixture).
    seed_zero = np.zeros((6, 61))
    role_s = dict(slot='FAMILY_ARC_TURN', lead=10, hinge=20, fb3=1.0)
    for offset in (0.2, 0.4):
        def fake_profiles(c, indices, side, r, **kwargs):
            vals = np.zeros((len(indices), 6, 61))
            vals[:, :4, :] = offset
            return vals
        def fake_scores(s, cands, w):
            return np.full(len(cands), 0.1), np.zeros((len(cands), 6))
        with patch.object(review, 'tube_profiles', fake_profiles), \
             patch.object(review, 'tube_scores', fake_scores), \
             patch.object(review, 'role_stack', return_value=role_s), \
             contextlib.redirect_stdout(io.StringIO()):
            selected, funnel = review.scan([entry], 1, seed_zero, role_s, [], np.ones(6))
        assert funnel['threshold_metric_version'] == memory.METRIC_VERSION
        assert set(funnel['distance_quantiles_same_slot']) == {'p10', 'p25', 'p50', 'p75', 'p90'}
        if offset > 0.38:
            assert selected == [] and funnel['reject_true_ma24'] > 0 and funnel['pass_strict_038'] == 0
            diag_bars = [(c[0], c[1]) for c, _ in funnel['_diagnostic_selected']]
            assert len(diag_bars) == len(set(diag_bars)) <= 15
        else:
            assert len(selected) > 0
            for cand, wave in selected:
                assert float(np.quantile(np.abs(cand[4][:4, -25:] - seed_zero[:4, -25:]), 0.9)) <= 0.38
                assert wave.confirmed_at <= int(cache.close_ts[-1])
