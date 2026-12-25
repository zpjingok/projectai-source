"""Generate exact Kaggle paired-session scripts & metadata for Batch 1 r4 remaining 8 arms.

Reads the frozen dataset fingerprint and rank4096 fingerprint from local verified r4 artifacts
without modifying any frozen r4/r3/first-arm files.
"""
import hashlib
import json
from pathlib import Path
import numpy as np
from .common import ROOT, OUT, sha, save
from .first_arm_kernel_v2 import eligible, rank_index, fingerprint

DOCKER_IMAGE = 'gcr.io/kaggle-private-byod/python@sha256:fc720c15545eb096a510e1f085b17fc118387a007599424d953a4f327b71cacf'
DATASET_SLUG = 'pjingz/pattern-tensors-2016-2021-r4'
DATASET_DIR = 'pattern-tensors-2016-2021-r4'

SESSIONS = [
    {
        'session_id': 'session1',
        'slug': 'pjingz/batch1-r4-s1-m3s43-m0s17',
        'title': 'batch1-r4-s1-m3s43-m0s17',
        'arms': [
            {'arm_id': 'M3-B2-seed43', 'level': 'M3', 'seed': 43, 'device': 'cuda:0', 'subdir': 'batch1-r4-m3-b2-seed43'},
            {'arm_id': 'M0-B2-seed17', 'level': 'M0', 'seed': 17, 'device': 'cuda:1', 'subdir': 'batch1-r4-m0-b2-seed17'},
        ],
    },
    {
        'session_id': 'session2',
        'slug': 'pjingz/batch1-r4-s2-m3s89-m0s43',
        'title': 'batch1-r4-s2-m3s89-m0s43',
        'arms': [
            {'arm_id': 'M3-B2-seed89', 'level': 'M3', 'seed': 89, 'device': 'cuda:0', 'subdir': 'batch1-r4-m3-b2-seed89'},
            {'arm_id': 'M0-B2-seed43', 'level': 'M0', 'seed': 43, 'device': 'cuda:1', 'subdir': 'batch1-r4-m0-b2-seed43'},
        ],
    },
    {
        'session_id': 'session3',
        'slug': 'pjingz/batch1-r4-s3-m1s17-m0s89',
        'title': 'batch1-r4-s3-m1s17-m0s89',
        'arms': [
            {'arm_id': 'M1-B2-seed17', 'level': 'M1', 'seed': 17, 'device': 'cuda:0', 'subdir': 'batch1-r4-m1-b2-seed17'},
            {'arm_id': 'M0-B2-seed89', 'level': 'M0', 'seed': 89, 'device': 'cuda:1', 'subdir': 'batch1-r4-m0-b2-seed89'},
        ],
    },
    {
        'session_id': 'session4',
        'slug': 'pjingz/batch1-r4-s4-m1s43-m1s89',
        'title': 'batch1-r4-s4-m1s43-m1s89',
        'arms': [
            {'arm_id': 'M1-B2-seed43', 'level': 'M1', 'seed': 43, 'device': 'cuda:0', 'subdir': 'batch1-r4-m1-b2-seed43'},
            {'arm_id': 'M1-B2-seed89', 'level': 'M1', 'seed': 89, 'device': 'cuda:1', 'subdir': 'batch1-r4-m1-b2-seed89'},
        ],
    },
]


def main():
    stage_root = OUT / 'staged_paired_r4'
    if stage_root.exists():
        raise RuntimeError(f'{stage_root} already exists; preserve existing staged scripts')

    first_gen = json.loads((OUT / 'first_arm_generation_v2.json').read_text())
    pkg_ver = json.loads((OUT / 'r4_package_verification.json').read_text())
    package = OUT / 'upload_candidate_r4'
    fp, files = fingerprint(package)
    assert fp == pkg_ver['npz_fingerprint'] == first_gen['config']['expected_dataset_fingerprint']

    ends = []
    for name in files:
        with np.load(package / name, allow_pickle=False) as d:
            ends.append(eligible(d['window_ends'], d['pretrain_mask']))
    pairs, rankfp = rank_index(files, ends)
    saved_rank_pairs = np.load(OUT / 'rank4096_index.npy', allow_pickle=False)
    assert np.array_equal(pairs, saved_rank_pairs)
    assert rankfp == first_gen['rank_fingerprint']

    batch1_dir = ROOT / 'quant_lib/self_learner/kaggle_seq/batch1'
    template_path = batch1_dir / 'paired_session_kernel_r4.py'
    worker_path = batch1_dir / 'arm_worker_r4.py'
    audit_path = batch1_dir / 'audit_arm_r4.py'
    gen_path = batch1_dir / 'generate_paired_sessions_r4.py'

    template_text = template_path.read_text()
    worker_text = worker_path.read_text()
    worker_sha = hashlib.sha256(worker_text.encode('utf-8')).hexdigest()
    assert worker_sha == sha(worker_path)
    assert template_text.count('CONFIG = None') == 1
    assert template_text.count('WORKER_SOURCE = None') == 1

    stage_root.mkdir(parents=True, exist_ok=False)
    generated = []
    for sess in SESSIONS:
        sdir = stage_root / sess['session_id']
        sdir.mkdir(parents=True, exist_ok=False)
        work_root = '/kaggle/working'
        arm_configs = []
        for a in sess['arms']:
            arm_configs.append({
                'arm_id': a['arm_id'],
                'level': a['level'],
                'seed': a['seed'],
                'device': a['device'],
                'cpu_threads': 2,
                'data': f'/kaggle/input/{DATASET_DIR}',
                'dataset_directory': DATASET_DIR,
                'out': f"{work_root}/{a['subdir']}",
                'expected_dataset_fingerprint': fp,
                'expected_rank_fingerprint': rankfp,
            })
        sess_config = {
            'session_name': sess['title'],
            'session_out': work_root,
            'expected_worker_sha256': worker_sha,
            'poll_interval_seconds': 60.0,
            'arms': arm_configs,
        }
        code = template_text.replace('CONFIG = None', 'CONFIG = ' + repr(sess_config), 1)
        code = code.replace('WORKER_SOURCE = None', 'WORKER_SOURCE = ' + repr(worker_text), 1)
        src_path = sdir / 'source.py'
        src_path.write_text(code)

        meta = {
            'id': sess['slug'],
            'title': sess['title'],
            'code_file': 'source.py',
            'language': 'python',
            'kernel_type': 'script',
            'is_private': True,
            'enable_gpu': True,
            'enable_tpu': False,
            'enable_internet': False,
            'machine_shape': 'NvidiaTeslaT4',
            'docker_image_pinning_type': 'original',
            'docker_image': DOCKER_IMAGE,
            'dataset_sources': [DATASET_SLUG],
        }
        meta_path = sdir / 'kernel-metadata.json'
        meta_path.write_text(json.dumps(meta, indent=2) + '\n')

        generated.append({
            'session_id': sess['session_id'],
            'slug': sess['slug'],
            'script': str(src_path.relative_to(ROOT)),
            'script_sha256': sha(src_path),
            'metadata': str(meta_path.relative_to(ROOT)),
            'metadata_sha256': sha(meta_path),
            'arms': [{'arm_id': a['arm_id'], 'level': a['level'], 'seed': a['seed'], 'device': a['device']} for a in sess['arms']],
        })

    manifest = {
        'status': 'GENERATED_NOT_EXECUTED',
        'dataset_fingerprint': fp,
        'rank_fingerprint': rankfp,
        'rank_windows': 4096,
        'template_path': str(template_path.relative_to(ROOT)),
        'template_sha256': sha(template_path),
        'worker_path': str(worker_path.relative_to(ROOT)),
        'worker_sha256': worker_sha,
        'generator_path': str(gen_path.relative_to(ROOT)),
        'generator_sha256': sha(gen_path),
        'audit_path': str(audit_path.relative_to(ROOT)),
        'audit_sha256': sha(audit_path),
        'sessions': generated,
    }
    save('paired_sessions_generation_r4.json', manifest)
    print(json.dumps(manifest, indent=2))


if __name__ == '__main__':
    main()
