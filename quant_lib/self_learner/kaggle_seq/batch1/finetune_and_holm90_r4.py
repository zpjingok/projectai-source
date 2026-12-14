"""Batch 1 r4 local supervised fine-tuning (18 pipelines) + Holm90 one-shot settlement (Task 4).

Strictly aligns with frozen RESEARCH_DRAFT.md and foundation_r3/PROTOCOL.json:
- 18 independent pipelines: M0/M1/M3 x B1(verified cloud init.pt)/B2(verified cloud pretrained.pt) x seeds {17,43,89}
- Fine-tuning cohort: <=2019 resolved events with history>=128 (n=5,025 = 5,054 - 29),
  decision_ts<2020, outcome_end_ts<2020, available_at<=decision_ts, shared-wave purge
- Unweighted BCE, AdamW(lr=5e-4, weight_decay=1e-4), linear head, derived shuffle seed,
  batch_size=128 drop_last=False (40 steps/epoch x 30 epochs = 1,200 steps), per-step cosine,
  clip_grad_norm=1.0, fp32 CPU, final checkpoint only, all layers fine-tuned, no early stopping
- Downstream 5 outer folds (2020..2024, 2024 marked already_viewed): freeze fine-tuned encoder,
  discard head, z_aligned = concat(z_even, side * z_odd), per-fold train-only StandardScaler +
  LogisticRegression(C=1, penalty='l2', max_iter=1000), exact 5,457 pooled OOF rows aligned with B0
- Hard gates on ALL 18 fine-tuned pipelines:
  * Encoder future/suffix <= 1e-6, mirror/scale <= 1e-5, all-masked finite, finite weights
  * Per-fold end-to-end probability mirror error <= 1e-5 checked separately on every outer fold (2020..2024)
  * Three-stage rank (112D even + 16D odd) and anchor/rank cosine drift recorded
- One-shot Holm90 settlement via frozen foundation_r3.gate.evaluate_family (90 family, absent p=1,
  20,000 wave-stratified paired bootstrap draws seed 20261213, Holm alpha=0.05) + 4-tier legal decision table.
"""
import argparse
import json
import time
from pathlib import Path
import numpy as np
import pandas as pd
import torch
import torch.nn.functional as F
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, roc_auc_score
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from . import arm_worker_r4 as w
from . import audit_arm_r4 as audit_mod
from .adapter_r4 import features89
from .common import OUT, ROOT, ledger, sha
from .diagnostics_temporal_r4 import discover_pretrained_arm_dirs
from .preflight import TRANSFER
from ..foundation_r3.gate import evaluate_family
from ..foundation_r3.references import load_reference
from ..foundation_r3.statistics import aggregate_seeds, validate_pair
from ..foundation_v1.validation import fold_masks, wall_year

EVENT_LIB = ROOT / 'runs/kaggle_foundation_v1/event_library.parquet'
EVENT_PKG = ROOT / 'runs/kaggle_batch0_20261212/package'
FT_ROOT = OUT / 'finetune_r4'
CUTOFF_2025 = 1735689600  # 2025-01-01 00:00:00


def build_event_windows_cache():
    """Compute r4 features89 on the 6 <=2024 event files (zero 2025/2026, zero transfer symbols)."""
    ev = pd.read_parquet(EVENT_LIB)
    assert not (set(ev['symbol'].astype(str)) & TRANSFER), 'transfer symbol in event library'
    assert (ev['decision_ts'] < CUTOFF_2025).all(), '2025+ decision_ts in event library'
    assert (ev['outcome_end_ts'].dropna() < CUTOFF_2025).all(), '2025+ outcome_end_ts in event library'

    series = {}
    for fname in sorted(ev['file'].unique()):
        df = pd.read_parquet(EVENT_PKG / fname)
        assert (df['close_ts'] < CUTOFF_2025).all(), f'2025+ bar in {fname}'
        assert not (set(df['symbol'].astype(str)) & TRANSFER), f'transfer symbol in {fname}'
        x, valid = features89(df)
        series[fname] = (x[:, :83].astype(np.float32), valid[:, :83].astype(bool))

    n_ev = len(ev)
    has_w128 = ev['end'].to_numpy() >= 127
    # Extract windows only for rows with end >= 127
    idx_ok = np.flatnonzero(has_w128)
    X_ok = np.empty((len(idx_ok), 128, 83), dtype=np.float32)
    M_ok = np.empty((len(idx_ok), 128, 83), dtype=bool)
    fnames = ev['file'].to_numpy()
    ends = ev['end'].to_numpy()
    for pos, ridx in enumerate(idx_ok):
        x_s, m_s = series[fnames[ridx]]
        e = int(ends[ridx])
        X_ok[pos] = x_s[e - 127:e + 1]
        M_ok[pos] = m_s[e - 127:e + 1]
    ev_to_pos = np.full(n_ev, -1, dtype=np.int64)
    ev_to_pos[idx_ok] = np.arange(len(idx_ok), dtype=np.int64)
    return ev, X_ok, M_ok, ev_to_pos


def encode_event_windows(model, X_ok, M_ok, level, mirrored=False, batch=256):
    n = w.SLICES[level]
    out = []
    model.eval()
    with torch.no_grad():
        for i in range(0, len(X_ok), batch):
            x = torch.from_numpy(X_ok[i:i + batch, :, :n])
            m = torch.from_numpy(M_ok[i:i + batch, :, :n])
            if mirrored:
                x, m = w.mirror(x, m)
            z = model(x, m)[0].cpu().numpy()
            out.append(z)
    return np.concatenate(out, axis=0)


def mean_row_cosine(a, b):
    na = np.linalg.norm(a, axis=1)
    nb = np.linalg.norm(b, axis=1)
    return float(np.mean(np.sum(a * b, axis=1) / np.maximum(na * nb, 1e-12)))


def finetune_single_arm(level, arm_type, seed, threads=2, cache=None):
    """Run one complete fine-tune + 5-fold OOF + per-fold mirror hard gate + encoder audit."""
    assert level in ('M0', 'M1', 'M3')
    assert arm_type in ('B1', 'B2')
    assert seed in (17, 43, 89)
    if threads != 2:
        raise ValueError('Canonical Batch 1 CPU thread count is locked to 2 (matching stage0.py and audit_first_arm_v2.py)')
    torch.set_num_threads(2)

    out_dir = FT_ROOT / f'{level}_{arm_type}_seed{seed}'
    res_path = out_dir / 'finetune_result.json'
    if res_path.exists():
        raise RuntimeError(f'{res_path} already exists; refuse overwrite')

    arm_dirs = discover_pretrained_arm_dirs()
    if seed not in arm_dirs[level]:
        raise RuntimeError(f'Missing audited cloud pretrain artifact for {level} seed {seed}')
    cloud_dir = arm_dirs[level][seed]
    source_ckpt = 'init' if arm_type == 'B1' else 'pretrained'

    # Load and strictly verify source checkpoint per-tensor SHA256 before fine-tuning
    model = w.Encoder(level)
    source_state, source_receipt = audit_mod.verify_weight_file_r4(cloud_dir, source_ckpt, model, level, seed)
    source_file_sha = source_receipt['file_sha256']

    # Build/reuse event window cache
    ev, X_ok, M_ok, ev_to_pos = build_event_windows_cache() if cache is None else cache
    n = w.SLICES[level]

    # Fine-tuning cohort: <=2019 resolved events with history >= 128
    tr20, te20 = fold_masks(ev, 2020, require_resolved=True)
    assert not (set(ev.loc[tr20, 'wave_id']) & set(ev.loc[te20, 'wave_id']))
    tr_w128 = tr20 & (ev['end'].to_numpy() >= 127)
    tr_idx = np.flatnonzero(tr_w128)
    assert len(tr_idx) == 5025, f'expected 5025 <=2019 W128 events, got {len(tr_idx)}'
    assert int(tr20.sum()) == 5054 and int((tr20 & (ev['end'].to_numpy() < 127)).sum()) == 29
    assert (ev.loc[tr_idx, 'decision_ts'] < wall_year(2020)).all()
    assert (ev.loc[tr_idx, 'outcome_end_ts'] < wall_year(2020)).all()
    assert (ev.loc[tr_idx, 'available_at'] <= ev.loc[tr_idx, 'decision_ts']).all()

    pos_tr = ev_to_pos[tr_idx]
    x_tr = torch.from_numpy(X_ok[pos_tr, :, :n].copy())
    m_tr = torch.from_numpy(M_ok[pos_tr, :, :n].copy())
    y_tr_np = ev.loc[tr_idx, 'resolved_label'].to_numpy(dtype=np.float32)
    y_tr = torch.from_numpy(y_tr_np)
    side_tr = torch.from_numpy(ev.loc[tr_idx, 'side'].to_numpy(dtype=np.float32))
    ft_class_counts = [int((y_tr_np == 0).sum()), int((y_tr_np == 1).sum())]

    # Derived independent shuffle & linear head seed matched across B1/B2 for same (level, seed)
    derived_seed = seed * 1000 + 1
    torch.manual_seed(derived_seed)
    head = torch.nn.Linear(128, 1)
    generator = torch.Generator().manual_seed(derived_seed)

    params = list(model.parameters()) + list(head.parameters())
    optimizer = torch.optim.AdamW(params, lr=5e-4, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, 1200)

    out_dir.mkdir(parents=True, exist_ok=True)
    started = time.perf_counter()
    epoch_logs = []
    steps = 0
    model.train()
    head.train()
    for epoch in range(30):
        ep_t0 = time.perf_counter()
        order = torch.randperm(len(tr_idx), generator=generator)
        loss_sum = 0.0
        ep_steps = 0
        for ix in order.split(128):
            z = model(x_tr[ix], m_tr[ix])[0]
            z_al = torch.cat((z[:, :112], side_tr[ix, None] * z[:, 112:]), dim=-1)
            loss = F.binary_cross_entropy_with_logits(head(z_al).flatten(), y_tr[ix])
            if not torch.isfinite(loss):
                raise ValueError(f'nonfinite fine-tune loss at epoch {epoch + 1} step {steps + 1}')
            optimizer.zero_grad()
            loss.backward()
            torch.nn.utils.clip_grad_norm_(params, 1.0)
            optimizer.step()
            scheduler.step()
            loss_sum += float(loss.detach())
            steps += 1
            ep_steps += 1
        ep_rec = {'epoch': epoch + 1, 'steps': steps, 'seconds': round(time.perf_counter() - ep_t0, 3), 'loss': loss_sum / ep_steps}
        epoch_logs.append(ep_rec)
        if (epoch + 1) in (1, 10, 20, 30):
            print(json.dumps({'arm': f'{level}_{arm_type}_s{seed}', **ep_rec}), flush=True)

    assert steps == 1200, f'expected exactly 1200 fine-tune steps, got {steps}'
    ft_seconds = time.perf_counter() - started

    # Discard head; freeze and save fine-tuned encoder + per-tensor receipt
    del head
    model.eval()
    ft_pt = out_dir / 'finetuned.pt'
    torch.save({k: v.detach().cpu() for k, v in model.state_dict().items()}, ft_pt)
    ft_receipt = {
        'file_sha256': sha(ft_pt),
        'level': level,
        'arm_type': arm_type,
        'seed': seed,
        'derived_shuffle_seed': derived_seed,
        'source_checkpoint': source_ckpt,
        'source_file_sha256': source_file_sha,
        'steps': steps,
        'tensors': w.tensor_receipt(model),
    }
    w.write_json(out_dir / 'finetuned_receipt.json', ft_receipt)
    changed_tensors = [k for k in source_state if not torch.equal(source_state[k], model.state_dict()[k].cpu())]
    assert len(changed_tensors) > 0, 'fine-tuning changed zero encoder tensors'

    # Downstream 5 outer folds evaluation + per-fold end-to-end probability mirror hard gate
    Z_orig = encode_event_windows(model, X_ok, M_ok, level, mirrored=False)
    Z_mirr = encode_event_windows(model, X_ok, M_ok, level, mirrored=True)
    sides_ok = ev.loc[ev['end'] >= 127, 'side'].to_numpy(dtype=np.float64)
    Z_aligned = np.concatenate([Z_orig[:, :112].astype(np.float64), sides_ok[:, None] * Z_orig[:, 112:].astype(np.float64)], axis=1)
    Z_aligned_mirr = np.concatenate([Z_mirr[:, :112].astype(np.float64), (-sides_ok)[:, None] * Z_mirr[:, 112:].astype(np.float64)], axis=1)

    oof_rows = []
    fold_details = {}
    training_summary = {}
    hard_failures = []

    for year in range(2020, 2025):
        tr_m, te_m = fold_masks(ev, year, require_resolved=True)
        assert not (set(ev.loc[tr_m, 'wave_id']) & set(ev.loc[te_m, 'wave_id']))
        tr_m_w128 = tr_m & (ev['end'].to_numpy() >= 127)
        te_m_w128 = te_m & (ev['end'].to_numpy() >= 127)
        assert int(te_m_w128.sum()) == int(te_m.sum()), f'fold {year} test event has history<128'

        tr_ev_idx = np.flatnonzero(tr_m_w128)
        te_ev_idx = np.flatnonzero(te_m_w128)
        assert (ev.loc[tr_ev_idx, 'outcome_end_ts'] < wall_year(year)).all()

        X_tr_f = Z_aligned[ev_to_pos[tr_ev_idx]]
        y_tr_f = ev.loc[tr_ev_idx, 'resolved_label'].to_numpy(dtype=np.int32)
        X_te_f = Z_aligned[ev_to_pos[te_ev_idx]]
        X_te_m = Z_aligned_mirr[ev_to_pos[te_ev_idx]]
        y_te_f = ev.loc[te_ev_idx, 'resolved_label'].to_numpy(dtype=np.int32)

        clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, random_state=42))
        clf.fit(X_tr_f, y_tr_f)
        p_te = clf.predict_proba(X_te_f)[:, 1]
        p_te_m = clf.predict_proba(X_te_m)[:, 1]
        prob_mirror_err = float(np.max(np.abs(p_te - p_te_m)))
        prob_mirror_pass = bool(np.isfinite(prob_mirror_err) and prob_mirror_err <= 1e-5)
        if not prob_mirror_pass:
            hard_failures.append(f'fold_{year}_e2e_prob_mirror:{prob_mirror_err}')

        fold_auc = float(roc_auc_score(y_te_f, p_te))
        fold_brier = float(brier_score_loss(y_te_f, p_te))
        tr_counts = np.bincount(y_tr_f, minlength=2).tolist()
        tr_waves = int(ev.loc[tr_ev_idx, 'wave_id'].nunique())
        training_summary[str(year)] = {'n': int(len(y_tr_f)), 'class_counts': tr_counts, 'wave_groups': tr_waves}
        fold_details[str(year)] = {
            'year': year,
            'status_2024': 'already_viewed' if year == 2024 else 'historical_outer',
            'n_train_w128': int(len(y_tr_f)),
            'train_excluded_short_history': int(tr_m.sum() - tr_m_w128.sum()),
            'train_class_counts': tr_counts,
            'train_wave_groups': tr_waves,
            'n_test': int(len(y_te_f)),
            'test_class_counts': np.bincount(y_te_f, minlength=2).tolist(),
            'test_wave_groups': int(ev.loc[te_ev_idx, 'wave_id'].nunique()),
            'auc': fold_auc,
            'brier': fold_brier,
            'e2e_prob_mirror_max_error': prob_mirror_err,
            'e2e_prob_mirror_status': 'PASS' if prob_mirror_pass else 'FAIL',
        }
        for idx, prob in zip(te_ev_idx, p_te):
            oof_rows.append({
                'event_index': int(idx),
                'event_id': ev.at[idx, 'event_id'],
                'wave_id': ev.at[idx, 'wave_id'],
                'fold': year,
                'label': int(ev.at[idx, 'resolved_label']),
                'seed': seed,
                'probability': float(prob),
            })

    oof_df = pd.DataFrame(oof_rows)
    ref = load_reference()
    validate_pair(oof_df, ref)
    oof_path = out_dir / 'oof.parquet'
    oof_df.to_parquet(oof_path, index=False)
    pooled_auc = float(roc_auc_score(oof_df['label'], oof_df['probability']))
    pooled_brier = float(brier_score_loss(oof_df['label'], oof_df['probability']))

    # Free event tensors before loading r4 Store to keep peak RAM low on 8GB Mac
    del x_tr, m_tr, Z_orig, Z_mirr, Z_aligned, Z_aligned_mirr
    if cache is None:
        del X_ok, M_ok

    # Fine-tuned encoder audit gates (future/suffix/mirror/scale/allmasked + rank4096 + anchor drift)
    torch.set_num_threads(2)
    gen = json.loads((OUT / 'first_arm_generation_v2.json').read_text())
    store = w.Store(OUT / 'upload_candidate_r4', level, gen['config']['expected_dataset_fingerprint'])
    anchor = np.load(cloud_dir / 'anchor128.npz', allow_pickle=False)
    xa, ma = store.windows(anchor['pairs'])
    gates = audit_mod.measured(model, xa[:4], ma[:4])
    scales = audit_mod.scale_measurements(model, level)
    scale_err = max(v['error'] for v in scales)
    gates['4_scale'] = {'status': 'PASS' if scale_err <= 1e-5 else 'FAIL', 'value': scale_err, 'threshold': 1e-5, 'measurements': scales}
    for gname, gval in gates.items():
        if gval['status'] == 'FAIL':
            hard_failures.append(f'finetuned_encoder:{gname}')

    # Effective rank + three-stage drift on fixed 4096 rank windows & 32 anchor windows
    ft_rank_raw = w.encode_windows(model, store, store.rank_pairs, 'cpu')
    np.save(out_dir / 'finetuned_rank_raw.npy', ft_rank_raw)
    ft_rank_even = w.effective_rank(ft_rank_raw)
    ft_rank_odd = w.effective_rank_slice(ft_rank_raw, 112, 128)
    ft_anchor_raw = w.encode_windows(model, store, anchor['pairs'], 'cpu')

    # Compare vs source checkpoint (init.pt for B1, pretrained.pt for B2) on anchor & rank4096
    src_model = w.Encoder(level)
    src_model.load_state_dict(source_state, strict=True)
    src_model.eval()
    src_rank_raw = np.load(cloud_dir / 'rank_raw.npy', allow_pickle=False) if arm_type == 'B2' else w.encode_windows(src_model, store, store.rank_pairs, 'cpu')
    src_anchor_raw = anchor['raw'] if arm_type == 'B2' else w.encode_windows(src_model, store, anchor['pairs'], 'cpu')

    drift = {
        'source_rank_112d': w.effective_rank(src_rank_raw),
        'source_odd_rank_16d': w.effective_rank_slice(src_rank_raw, 112, 128),
        'finetuned_rank_112d': ft_rank_even,
        'finetuned_odd_rank_16d': ft_rank_odd,
        'rank_112d_delta': ft_rank_even - w.effective_rank(src_rank_raw),
        'anchor128_max_abs_shift': float(np.max(np.abs(ft_anchor_raw - src_anchor_raw))),
        'anchor128_mean_cosine': mean_row_cosine(ft_anchor_raw[:, :112], src_anchor_raw[:, :112]),
        'rank4096_even_mean_cosine': mean_row_cosine(ft_rank_raw[:, :112], src_rank_raw[:, :112]),
        'rank4096_odd_mean_cosine': mean_row_cosine(ft_rank_raw[:, 112:], src_rank_raw[:, 112:]),
    }

    status = 'FAIL_HARD_GATE' if hard_failures else 'PASS'
    result = {
        'status': status,
        'level': level,
        'channels': n,
        'arm_type': arm_type,
        'seed': seed,
        'derived_shuffle_seed': derived_seed,
        'cloud_dir': str(cloud_dir.relative_to(ROOT)),
        'source_checkpoint': source_ckpt,
        'source_file_sha256': source_file_sha,
        'finetuned_file_sha256': ft_receipt['file_sha256'],
        'changed_tensor_count': len(changed_tensors),
        'finetune_cohort': {
            'n_events': 5025,
            'n_raw_resolved_pre2020': 5054,
            'n_excluded_short_history_lt128': 29,
            'class_counts_neg_pos': ft_class_counts,
            'steps': steps,
            'epochs': 30,
            'batch_size': 128,
            'drop_last': False,
            'seconds': round(ft_seconds, 3),
            'final_epoch_loss': epoch_logs[-1]['loss'],
        },
        'epochs': epoch_logs,
        'oof_file': str(oof_path.relative_to(ROOT)),
        'oof_sha256': sha(oof_path),
        'pooled_descriptive': {'n': len(oof_df), 'auc': pooled_auc, 'brier': pooled_brier},
        'folds': fold_details,
        'training_summary_for_gate': training_summary,
        'encoder_gates': gates,
        'drift_diagnostics': drift,
        'hard_failures': hard_failures,
        'dataset_fingerprint': store.fingerprint,
        'rank_fingerprint': store.rank_fingerprint,
    }
    w.write_json(res_path, result)
    print(json.dumps({
        'event': 'finetune_done',
        'arm': f'{level}_{arm_type}_s{seed}',
        'status': status,
        'pooled_auc': round(pooled_auc, 6),
        'ft_rank_112d': round(ft_rank_even, 3),
        'max_e2e_mirror': max(v['e2e_prob_mirror_max_error'] for v in fold_details.values()),
        'seconds': round(ft_seconds, 1),
        'hard_failures': hard_failures,
    }, indent=2), flush=True)
    if hard_failures:
        raise SystemExit(1)
    return result


def settle_holm90(levels=('M0', 'M1', 'M3')):
    """One-shot Holm90 settlement after all fine-tunes complete."""
    settlement_path = OUT / 'HOLM90_FINAL_SETTLEMENT.json'
    if settlement_path.exists():
        raise RuntimeError(f'{settlement_path} already exists; Holm90 is strictly one-shot!')

    ref = load_reference()
    ref_auc = float(roc_auc_score(ref['label'], ref['probability']))
    ref_brier = float(brier_score_loss(ref['label'], ref['probability']))
    trimmed_layers = sorted(set(('M0', 'M1', 'M3')) - set(levels))

    # Load and verify all 18 (or active) fine-tuned results & OOF files
    all_ft = {}
    hard_failures = []
    candidates = {}
    candidate_oof_paths = {}
    per_seed_descriptive = {}
    per_fold_descriptive = {}
    training_summary = None

    for lvl in levels:
        for arm_type in ('B1', 'B2'):
            cand_name = f'{arm_type}_{lvl}_W128'
            seed_frames = []
            per_seed_descriptive[cand_name] = {}
            for sd in (17, 43, 89):
                d = FT_ROOT / f'{lvl}_{arm_type}_seed{sd}'
                rp = d / 'finetune_result.json'
                if not rp.exists():
                    raise RuntimeError(f'Missing fine-tune result: {rp}')
                rec = json.loads(rp.read_text())
                all_ft[f'{lvl}_{arm_type}_s{sd}'] = rec
                if rec['status'] != 'PASS' or rec['hard_failures']:
                    hard_failures.append(f'{lvl}_{arm_type}_s{sd}:{rec["hard_failures"]}')
                oof_p = ROOT / rec['oof_file']
                assert sha(oof_p) == rec['oof_sha256'], f'OOF sha mismatch: {oof_p}'
                df = pd.read_parquet(oof_p)
                validate_pair(df, ref)
                seed_frames.append(df)
                per_seed_descriptive[cand_name][str(sd)] = {
                    'pooled_auc': rec['pooled_descriptive']['auc'],
                    'pooled_brier': rec['pooled_descriptive']['brier'],
                    'per_fold_auc': {yr: fd['auc'] for yr, fd in rec['folds'].items()},
                    'max_e2e_prob_mirror_error': max(fd['e2e_prob_mirror_max_error'] for fd in rec['folds'].values()),
                    'ft_rank_112d': rec['drift_diagnostics']['finetuned_rank_112d'],
                    'ft_odd_rank_16d': rec['drift_diagnostics']['finetuned_odd_rank_16d'],
                }
                if training_summary is None:
                    training_summary = rec['training_summary_for_gate']
                else:
                    assert training_summary == rec['training_summary_for_gate']

            # Aggregate 3 seeds by exact arithmetic mean per event (frozen aggregate_seeds)
            combined = pd.concat(seed_frames, ignore_index=True)
            agg = aggregate_seeds(combined)
            # Align strictly to pinned B0 reference row order
            merged = ref[['event_index', 'event_id', 'wave_id', 'fold', 'label']].merge(
                agg[['event_id', 'fold', 'probability']], on=['event_id', 'fold'], how='left', validate='one_to_one'
            )
            validate_pair(merged, ref)
            cand_oof_p = FT_ROOT / f'{cand_name}_3seed_avg_oof.parquet'
            merged.to_parquet(cand_oof_p, index=False)
            candidates[cand_name] = merged
            candidate_oof_paths[cand_name] = {'file': str(cand_oof_p.relative_to(ROOT)), 'sha256': sha(cand_oof_p)}

            # Per-fold descriptive AUC/Brier for the 3-seed averaged candidate
            fold_desc = {}
            for yr in range(2020, 2025):
                m_yr = merged['fold'] == yr
                p_yr = merged.loc[m_yr, 'probability'].to_numpy()
                y_yr = merged.loc[m_yr, 'label'].to_numpy()
                b0_yr = ref.loc[m_yr, 'probability'].to_numpy()
                fold_desc[str(yr)] = {
                    'status': 'already_viewed' if yr == 2024 else 'historical_outer',
                    'n': int(m_yr.sum()),
                    'auc': float(roc_auc_score(y_yr, p_yr)),
                    'b0_auc': float(roc_auc_score(y_yr, b0_yr)),
                    'delta_vs_b0': float(roc_auc_score(y_yr, p_yr) - roc_auc_score(y_yr, b0_yr)),
                    'brier': float(brier_score_loss(y_yr, p_yr)),
                }
            per_fold_descriptive[cand_name] = {
                'pooled_auc': float(roc_auc_score(merged['label'], merged['probability'])),
                'pooled_brier': float(brier_score_loss(merged['label'], merged['probability'])),
                'folds': fold_desc,
            }

    # Check if any engineering hard failure invalidates efficacy evaluation
    if hard_failures:
        settlement = {
            'decision_at_batch_close': 'ENGINEERING_INVALID',
            'hard_failures': hard_failures,
            'holm90_executed': False,
        }
        w.write_json(settlement_path, settlement)
        ledger('R4_HOLM90_FINAL_SETTLEMENT', 'ENGINEERING_INVALID', settlement)
        raise SystemExit(1)

    # Run FROZEN foundation_r3.gate.evaluate_family (90 hypotheses, 20,000 draws, seed 20261213, Holm alpha=0.05)
    t0 = time.perf_counter()
    gate_out = evaluate_family(candidates, training_summary)
    gate_seconds = time.perf_counter() - t0

    if gate_out['status'] != 'EVALUATED':
        decision = 'ENGINEERING_INVALID'
        decision_reason = f"sample_gate failed: {gate_out.get('sample_gate')}"
    else:
        res_all = gate_out['results']
        evaluated_rows = {k: v for k, v in res_all.items() if v['status'] == 'EVALUATED'}
        promoted_keys = [
            k for k, v in evaluated_rows.items()
            if v['observed'] >= 0.02 and v['ci_low'] > 0.0 and v['p_holm'] <= 0.05
        ]
        # Verify exact match with gate_out['promotable_holm_only']
        for k, v in evaluated_rows.items():
            assert (k in promoted_keys) == bool(v['promotable_holm_only'])

        b2_vs_b1_keys = [f'B2_vs_B1_{lvl}_W128' for lvl in ('M0', 'M1', 'M3')]
        if promoted_keys:
            decision = 'PROMOTED'
            decision_zh = '正式晋升'
            decision_reason = f'Promoted comparisons meeting delta>=0.02, lower95CI>0, p_holm<=0.05: {promoted_keys}'
        elif not trimmed_layers and all(k in evaluated_rows and evaluated_rows[k]['observed'] > 0.0 for k in b2_vs_b1_keys):
            mean_b2_b1 = float(np.mean([evaluated_rows[k]['observed'] for k in b2_vs_b1_keys]))
            if mean_b2_b1 >= 0.01:
                decision = 'CONSISTENCY_CLUE'
                decision_zh = '一致性线索'
                decision_reason = f'No Holm90 promotion, but all 3 layers (M0/M1/M3) B2-B1 > 0 and mean={mean_b2_b1:.6f} >= 0.01'
            else:
                decision = 'INSUFFICIENT_EVIDENCE_STOP'
                decision_zh = '证据不足停扩'
                decision_reason = f'All 3 layers B2-B1 > 0 but mean={mean_b2_b1:.6f} < 0.01; engineering & sample gates passed'
        else:
            decision = 'INSUFFICIENT_EVIDENCE_STOP'
            decision_zh = '证据不足停扩'
            if trimmed_layers:
                decision_reason = f'No Holm90 promotion; consistency clue ineligible due to trimmed layers {trimmed_layers}'
            else:
                vals = {k: evaluated_rows[k]['observed'] for k in b2_vs_b1_keys if k in evaluated_rows}
                decision_reason = f'No Holm90 promotion and not all 3 layers B2-B1 > 0: {vals}'

    # Highlighted table of the 9 primary comparisons
    highlighted = {}
    if gate_out['status'] == 'EVALUATED':
        for lvl in levels:
            highlighted[lvl] = {
                'B1_vs_B0': gate_out['results'][f'B1_{lvl}_W128_vs_B0'],
                'B2_vs_B0': gate_out['results'][f'B2_{lvl}_W128_vs_B0'],
                'B2_vs_B1': gate_out['results'][f'B2_vs_B1_{lvl}_W128'],
            }

    settlement = {
        'decision_at_batch_close': decision,
        'decision_zh': decision_zh if gate_out['status'] == 'EVALUATED' else '工程无效',
        'decision_reason': decision_reason,
        'final_full_family_result': {
            'family_size': 90,
            'evaluated_comparisons': len([v for v in gate_out.get('results', {}).values() if v.get('status') == 'EVALUATED']),
            'absent_comparisons_p1': len([v for v in gate_out.get('results', {}).values() if v.get('status') == 'NOT_RUN']),
            'bootstrap_draws': 20000,
            'bootstrap_seed': 20261213,
            'valid_draws': gate_out.get('valid_draws'),
            'valid_draw_fraction': gate_out.get('valid_draws', 0) / 20000.0 if gate_out.get('valid_draws') else None,
            'matrix_sha256': gate_out.get('matrix_sha256'),
            'holm_alpha': 0.05,
            'gate_seconds': round(gate_seconds, 3),
        },
        'b0_pinned_reference': {
            'model': '18D+84D',
            'rows': int(len(ref)),
            'pooled_auc': ref_auc,
            'pooled_brier': ref_brier,
            'fold_2024_status': 'already_viewed',
        },
        'trimmed_layers': trimmed_layers,
        'highlighted_comparisons': highlighted,
        'candidate_3seed_oof_files': candidate_oof_paths,
        'per_fold_descriptive_3seed_avg': per_fold_descriptive,
        'per_seed_descriptive': per_seed_descriptive,
        'sample_gate': gate_out.get('sample_gate'),
        'all_90_results': gate_out.get('results'),
    }
    w.write_json(settlement_path, settlement)
    ev_row = ledger('R4_HOLM90_FINAL_SETTLEMENT', decision, {
        'decision_at_batch_close': decision,
        'decision_zh': settlement['decision_zh'],
        'decision_reason': decision_reason,
        'matrix_sha256': gate_out.get('matrix_sha256'),
        'valid_draws': gate_out.get('valid_draws'),
        'highlighted': {
            lvl: {
                k: {f: round(v[f], 6) for f in ('observed', 'ci_low', 'ci_high', 'p_raw', 'p_holm', 'p_maxT_diagnostic')}
                for k, v in grp.items()
            }
            for lvl, grp in highlighted.items()
        },
        'report': str(settlement_path.relative_to(OUT)),
    })
    settlement['trial_id'] = ev_row['trial_id']
    w.write_json(settlement_path, settlement)
    print(json.dumps({
        'decision_at_batch_close': decision,
        'decision_zh': settlement['decision_zh'],
        'decision_reason': decision_reason,
        'trial_id': ev_row['trial_id'],
        'highlighted': highlighted,
    }, indent=2))
    return settlement


def main():
    p = argparse.ArgumentParser()
    p.add_argument('--action', required=True, choices=['finetune-arm', 'finetune-layer', 'settle-holm90'])
    p.add_argument('--level', choices=['M0', 'M1', 'M3'], default=None)
    p.add_argument('--arm-type', choices=['B1', 'B2'], default=None)
    p.add_argument('--seed', type=int, choices=[17, 43, 89], default=None)
    p.add_argument('--threads', type=int, default=2)
    args = p.parse_args()

    if args.action == 'finetune-arm':
        assert args.level and args.arm_type and args.seed
        finetune_single_arm(args.level, args.arm_type, args.seed, threads=args.threads)
    elif args.action == 'finetune-layer':
        assert args.level
        cache = build_event_windows_cache()
        for sd in (17, 43, 89):
            for at in ('B1', 'B2'):
                res_p = FT_ROOT / f'{args.level}_{at}_seed{sd}' / 'finetune_result.json'
                if not res_p.exists():
                    finetune_single_arm(args.level, at, sd, threads=args.threads, cache=cache)
    elif args.action == 'settle-holm90':
        settle_holm90()


if __name__ == '__main__':
    main()
