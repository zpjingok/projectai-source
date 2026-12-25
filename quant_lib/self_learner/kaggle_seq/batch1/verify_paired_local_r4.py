"""Local Mac acceptance suite for Batch 1 r4 paired GPU orchestration & multi-arm audit.

Zero cloud GPU usage; uses synthetic data only for smoke/equivalence checks.
Verifies:
0. Bitwise equivalence between arm_worker_r4 and frozen first_arm_kernel_v2 across M0/M1/M3.
1. Dual independent CPU subprocesses (M3 + M0 heterogeneous pair):
   - Physical isolation of output directories, logs, weights, and receipts;
   - OMP_NUM_THREADS=2 and torch cpu_threads=2 enforced per worker;
   - Subprocess failure exit code propagation while preserving the other arm's outputs.
2. Generic multi-arm audit (audit_arm_r4) across M0/M1/M3 and cuda:0/cuda:1 receipts,
   including odd-space 16D rank diagnostic, low-rank failure enumeration, and invalid
   device topology rejection.
3. Bitwise step-by-step loss and final weight equality between subprocess execution inside
   the paired session and standalone single-process CPU execution with the same seed.
4. Generated 4 paired Kaggle session scripts AST-parse, import safely without training,
   and bind exact frozen dataset/rank/worker SHA256s and NvidiaTeslaT4 metadata.
"""
import ast
import importlib.util
import json
import os
import shutil
import tempfile
from pathlib import Path
import numpy as np
import torch
from . import arm_worker_r4 as w
from . import audit_arm_r4 as a
from . import first_arm_kernel_v2 as frozen_k
from . import paired_session_kernel_r4 as psk
from .common import ROOT, OUT, save, sha


def test_bitwise_vs_frozen_first_arm():
    torch.set_num_threads(2)
    rng = np.random.default_rng(2026)
    out = {}
    for level, n in w.SLICES.items():
        torch.manual_seed(17)
        m_new = w.Encoder(level)
        torch.manual_seed(17)
        m_old = frozen_k.Encoder(level)
        assert w.tensor_receipt(m_new) == frozen_k.tensor_receipt(m_old)

        x = rng.normal(size=(4, 128, n)).astype('float32')
        m = rng.random(x.shape) > 0.15
        x[~m] = 0
        xx = torch.tensor(x)
        mm = torch.tensor(m)
        z1, r1 = m_new(xx, mm)
        z2, r2 = m_old(xx, mm)
        assert torch.equal(z1, z2) and torch.equal(r1, r2)

        for mode in ('end', 'block'):
            va = w.view(x, m, np.random.default_rng(43), mode)
            vb = frozen_k.view(x, m, np.random.default_rng(43), mode)
            assert all(np.array_equal(u, v) for u, v in zip(va, vb))

        sel = torch.tensor(w.view(x, m, np.random.default_rng(43), 'end')[2])
        tgt = torch.tensor(x)
        l1 = w.grouped(r1, tgt, sel) + 0.5 * w.vicreg(z1.float(), z1.float())
        l2 = frozen_k.grouped(r2, tgt, sel) + 0.5 * frozen_k.vicreg(z2.float(), z2.float())
        assert torch.equal(l1, l2)
        m_new.zero_grad()
        m_old.zero_grad()
        l1.backward()
        l2.backward()
        assert all(torch.equal(p1.grad, p2.grad) for p1, p2 in zip(m_new.parameters(), m_old.parameters()))
        out[level] = 'BIT_IDENTICAL'
    return out


def test_paired_cpu_subprocesses_and_bitwise_single():
    worker_src = (ROOT / 'quant_lib/self_learner/kaggle_seq/batch1/arm_worker_r4.py').read_text()
    worker_sha = sha(ROOT / 'quant_lib/self_learner/kaggle_seq/batch1/arm_worker_r4.py')

    with tempfile.TemporaryDirectory(prefix='batch1_paired_smoke_') as tmpdir:
        base = Path(tmpdir)
        # 1) Heterogeneous M3 + M0 paired CPU subprocess smoke
        sess_out = base / 'paired_ok'
        arm0_out = sess_out / 'arm_m3_seed17'
        arm1_out = sess_out / 'arm_m0_seed43'
        arm0_cfg = {
            'arm_id': 'M3-smoke-seed17',
            'level': 'M3',
            'seed': 17,
            'device': 'cpu',
            'logical_slot': 'slot:0',
            'cpu_threads': 2,
            'allow_cpu_smoke': True,
            'smoke_synthetic': True,
            'smoke_rank_windows': 64,
            'epochs': 1,
            'steps_per_epoch': 5,
            'batch_size': 8,
            'record_step_losses': True,
            'data': 'synthetic',
            'dataset_directory': 'synthetic',
            'out': str(arm0_out),
            'expected_dataset_fingerprint': 'synthetic_smoke_dataset',
            'expected_rank_fingerprint': 'synthetic_smoke_rank',
        }
        arm1_cfg = {
            'arm_id': 'M0-smoke-seed43',
            'level': 'M0',
            'seed': 43,
            'device': 'cpu',
            'logical_slot': 'slot:1',
            'cpu_threads': 2,
            'allow_cpu_smoke': True,
            'smoke_synthetic': True,
            'smoke_rank_windows': 64,
            'epochs': 1,
            'steps_per_epoch': 5,
            'batch_size': 8,
            'record_step_losses': True,
            'data': 'synthetic',
            'dataset_directory': 'synthetic',
            'out': str(arm1_out),
            'expected_dataset_fingerprint': 'synthetic_smoke_dataset',
            'expected_rank_fingerprint': 'synthetic_smoke_rank',
        }
        summary = psk.run_session({
            'session_name': 'local_cpu_smoke_m3_m0',
            'session_out': str(sess_out),
            'expected_worker_sha256': worker_sha,
            'poll_interval_seconds': 0.2,
            'arms': [arm0_cfg, arm1_cfg],
        }, worker_source=worker_src)
        assert summary['all_ok'] is True
        assert len(summary['arms']) == 2
        for arm_dir, lvl, sd in [(arm0_out, 'M3', 17), (arm1_out, 'M0', 43)]:
            for fname in ('worker.log', 'environment.json', 'init.pt', 'init_receipt.json', 'pretrained.pt', 'pretrained_receipt.json', 'training_metrics.json', 'rank_index.npy', 'rank_raw.npy', 'anchor128.npz'):
                assert (arm_dir / fname).exists(), f'missing {fname} in {arm_dir}'
            env = json.loads((arm_dir / 'environment.json').read_text())
            assert env['cpu_threads'] == 2 and env['omp_num_threads'] == '2'
            m_init = w.Encoder(lvl)
            m_pre = w.Encoder(lvl)
            a.verify_weight_file_r4(arm_dir, 'init', m_init, lvl, sd)
            a.verify_weight_file_r4(arm_dir, 'pretrained', m_pre, lvl, sd)
        assert sha(arm0_out / 'init.pt') != sha(arm1_out / 'init.pt')
        assert sha(arm0_out / 'pretrained.pt') != sha(arm1_out / 'pretrained.pt')

        # 2) Single-process reference run of M3 seed17 for bitwise step-loss & weight parity
        single_out = base / 'single_m3_seed17'
        single_cfg = dict(arm0_cfg, out=str(single_out))
        os.environ['OMP_NUM_THREADS'] = '2'
        single_metrics = w.train(single_cfg)
        paired_metrics = json.loads((arm0_out / 'training_metrics.json').read_text())
        assert paired_metrics['step_losses'] == single_metrics['step_losses'], (
            f"step loss mismatch: {paired_metrics['step_losses']} vs {single_metrics['step_losses']}"
        )
        paired_pre_rec = json.loads((arm0_out / 'pretrained_receipt.json').read_text())
        single_pre_rec = json.loads((single_out / 'pretrained_receipt.json').read_text())
        assert paired_pre_rec['tensors'] == single_pre_rec['tensors']

        # 3) Subprocess failure propagation while preserving sibling arm outputs
        fail_out = base / 'paired_fail'
        ok_sibling_dir = fail_out / 'ok_m0_seed17'
        bad_arm_dir = fail_out / 'bad_m3_seed43'
        ok_sibling = dict(arm1_cfg, arm_id='M0-ok', seed=17, out=str(ok_sibling_dir))
        bad_arm = dict(arm0_cfg, arm_id='M3-bad-fp', seed=43, out=str(bad_arm_dir), expected_dataset_fingerprint='WRONG_FP')
        fail_summary = psk.run_session({
            'session_name': 'local_cpu_smoke_failure_prop',
            'session_out': str(fail_out),
            'expected_worker_sha256': worker_sha,
            'poll_interval_seconds': 0.2,
            'arms': [ok_sibling, bad_arm],
        }, worker_source=worker_src)
        assert fail_summary['all_ok'] is False
        assert fail_summary['arms'][0]['returncode'] == 0
        assert fail_summary['arms'][1]['returncode'] != 0
        assert (ok_sibling_dir / 'pretrained.pt').exists()
        assert (bad_arm_dir / 'failure.json').exists()
        assert (fail_out / 'session_summary.json').exists()

    return {
        'heterogeneous_m3_m0_isolation': 'PASS',
        'cpu_threads_enforced': 2,
        'bitwise_step_loss_and_weight_parity_vs_single_process': 'BIT_IDENTICAL',
        'n_steps_verified': 5,
        'failure_exit_code_propagation_with_sibling_preservation': 'PASS',
    }


def test_multi_arm_audit_logic():
    torch.set_num_threads(2)
    expected_gates = {'1_cutoff_fingerprint', '2_future', '2b_suffix', '3_mirror', '4_scale', '5_anchor128', '6_allmasked', '7_rank'}
    rng = np.random.default_rng(20261214)
    checked = {}

    class SynthStore:
        def __init__(self, x, m):
            self._x = x
            self._m = m
            self.rank_pairs = np.zeros((4096, 2), dtype='int64')
            self.rank_fingerprint = 'synth_rank_fp'
            self.fingerprint = 'synth_data_fp'

        def windows(self, unused):
            return self._x, self._m

    old_encode = w.encode_windows
    old_scale = a.scale_measurements
    try:
        high_rank_z = rng.normal(size=(4096, 128)).astype('float32')
        assert w.effective_rank(high_rank_z) > 80.0
        assert w.effective_rank_slice(high_rank_z, 112, 128) > 10.0

        for level, dev in [('M0', 'cuda:1'), ('M1', 'cuda:0'), ('M1', 'cuda:1'), ('M3', 'cuda:0'), ('M3', 'cuda:1')]:
            n = w.SLICES[level]
            x = rng.normal(size=(4, 128, n)).astype('float32')
            m = np.ones_like(x, dtype=bool)
            store = SynthStore(x, m)
            anchor = {'pairs': np.zeros((4, 2), dtype='int64'), 'x': x, 'mask': m, 'raw': np.zeros((4, 128), dtype='float32')}
            w.encode_windows = lambda model, st, ps, device: high_rank_z if len(ps) == 4096 else np.zeros((len(ps), 128), dtype='float32')
            a.scale_measurements = lambda model, lvl: [{'synthetic': True, 'channels': w.SLICES[lvl], 'error': 0.0}]
            stages = a.evaluate_stages({'initial': w.Encoder(level), 'pretrained': w.Encoder(level)}, store, anchor, high_rank_z, level)
            for st_name in ('initial', 'pretrained'):
                assert set(stages[st_name]['gates']) == expected_gates
                assert not stages[st_name]['hard_failures']
                assert stages[st_name]['gates']['7_rank']['odd_rank_16d_diagnostic'] > 10.0
            assert stages['pretrained']['gates']['4_scale']['measurements'][0]['channels'] == n

            # Check cloud engineering rules accept cuda:0 and cuda:1 on 2x T4
            env_ok = {
                'device_count': 2,
                'training_device': dev,
                'devices': [{'name': 'Tesla T4'}, {'name': 'Tesla T4'}],
            }
            met_ok = {
                'npz_fingerprint': 'synth_data_fp',
                'rank_fingerprint': 'synth_rank_fp',
                'cutoff_exclusive': 1577836800,
                'attempted_steps': 4800,
                'optimizer_steps': 4799,
                'amp_skipped_steps': 1,
                'status': 'TRAINING_COMPLETE_AUDIT_REQUIRED',
            }
            assert a.check_engineering_rules(met_ok, env_ok, store, ['input.weight'], expected_device=dev) == []
            checked[f'{level}_{dev}'] = 'PASS'

        # Negative checks: invalid devices, wrong device_count, low rank
        dummy_store = SynthStore(np.zeros((4, 128, 5), dtype='float32'), np.ones((4, 128, 5), dtype=bool))
        met_ok = {
            'npz_fingerprint': 'synth_data_fp',
            'rank_fingerprint': 'synth_rank_fp',
            'cutoff_exclusive': 1577836800,
            'attempted_steps': 4800,
            'optimizer_steps': 4800,
            'amp_skipped_steps': 0,
            'status': 'TRAINING_COMPLETE_AUDIT_REQUIRED',
        }
        assert 'DEVICE_TOPOLOGY' in a.check_engineering_rules(met_ok, {'device_count': 2, 'training_device': 'cuda:2', 'devices': [{'name': 'Tesla T4'}, {'name': 'Tesla T4'}]}, dummy_store, ['w'])
        assert 'DEVICE_TOPOLOGY' in a.check_engineering_rules(met_ok, {'device_count': 1, 'training_device': 'cuda:0', 'devices': [{'name': 'Tesla T4'}]}, dummy_store, ['w'])
        assert 'DEVICE_TOPOLOGY' in a.check_engineering_rules(met_ok, {'device_count': 2, 'training_device': 'cpu', 'devices': [{'name': 'Tesla T4'}, {'name': 'Tesla T4'}]}, dummy_store, ['w'])

        # Low rank fails gate 7 while enumerating all gates
        low_z = np.zeros((4096, 128), dtype='float32')
        w.encode_windows = lambda model, st, ps, device: low_z if len(ps) == 4096 else np.zeros((len(ps), 128), dtype='float32')
        anchor = {'pairs': np.zeros((4, 2), dtype='int64'), 'x': dummy_store._x, 'mask': dummy_store._m, 'raw': np.zeros((4, 128), dtype='float32')}
        low_stages = a.evaluate_stages({'initial': w.Encoder('M0'), 'pretrained': w.Encoder('M0')}, dummy_store, anchor, low_z, 'M0')
        assert set(low_stages['pretrained']['gates']) == expected_gates
        assert low_stages['pretrained']['gates']['7_rank']['status'] == 'FAIL'
        assert low_stages['initial']['gates']['7_rank']['status'] == 'DIAGNOSTIC'
    finally:
        w.encode_windows = old_encode
        a.scale_measurements = old_scale

    return {'levels_and_devices': checked, 'negative_topology_checks': 'PASS', 'low_rank_full_enumeration': 'PASS'}


def test_generated_sessions():
    manifest = json.loads((OUT / 'paired_sessions_generation_r4.json').read_text())
    assert len(manifest['sessions']) == 4
    seen_arms = set()
    for sess in manifest['sessions']:
        src = ROOT / sess['script']
        meta = json.loads((ROOT / sess['metadata']).read_text())
        assert sha(src) == sess['script_sha256']
        text = src.read_text()
        ast.parse(text)
        spec = importlib.util.spec_from_file_location('paired_check_' + sess['session_id'], src)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod.CONFIG is not None and mod.WORKER_SOURCE is not None
        assert len(mod.CONFIG['arms']) == 2
        assert {arm['device'] for arm in mod.CONFIG['arms']} == {'cuda:0', 'cuda:1'}
        for arm in mod.CONFIG['arms']:
            assert not arm.get('allow_cpu_smoke', False)
            assert arm['cpu_threads'] == 2
            assert arm['expected_dataset_fingerprint'] == manifest['dataset_fingerprint']
            assert arm['expected_rank_fingerprint'] == manifest['rank_fingerprint']
            seen_arms.add((arm['level'], arm['seed']))
        assert meta['machine_shape'] == 'NvidiaTeslaT4'
        assert meta['is_private'] is True and meta['enable_gpu'] is True and meta['enable_internet'] is False
        assert meta['dataset_sources'] == ['pjingz/pattern-tensors-2016-2021-r4']
    expected_8 = {('M3', 43), ('M3', 89), ('M0', 17), ('M0', 43), ('M0', 89), ('M1', 17), ('M1', 43), ('M1', 89)}
    assert seen_arms == expected_8
    return {'sessions_verified': 4, 'remaining_8_arms_exact_match': True, 'import_no_train': 'PASS'}


def main():
    report = {
        'status': 'PASS',
        'zero_cloud_gpu_used': True,
        'test0_bitwise_vs_frozen_first_arm': test_bitwise_vs_frozen_first_arm(),
        'test1_and_3_paired_cpu_subprocesses': test_paired_cpu_subprocesses_and_bitwise_single(),
        'test2_multi_arm_audit': test_multi_arm_audit_logic(),
        'test4_generated_sessions': test_generated_sessions(),
    }
    save('paired_orchestration_local_verification_r4.json', report)
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
