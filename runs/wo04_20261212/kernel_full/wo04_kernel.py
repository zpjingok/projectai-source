"""WO-04 self-supervised pretraining kernel (Kaggle GPU / local smoke).

Consumes only the desensitized tensor package (features float16, valid_bits,
window_ends). No labels, no identifiers, no timestamps. Arms:
  B1   : random-init encoder saved per seed (no pretraining; downstream control)
  B2-P : price channels only (first 5)
  B2-M : full 33 channels (price + MA bundle dynamics)
Loss: causal end-block reconstruction (dependency-closure masking v2)
      + 0.5 * VICReg between two masked views.
"""
import argparse, hashlib, json, time
from pathlib import Path
import numpy as np
import torch
import torch.nn.functional as F

MA_POOL = (3, 5, 10, 20, 35, 50, 60, 120, 168, 300, 600)
WINDOWS = (64, 128, 200, 256, 300, 384)
SHAPE_DIM = 112


def horizons():
    result = [15] * 5
    for p in MA_POOL:
        result.extend([max(p, 15), max(p + 1, 15)])
        if p in (5, 10, 20, 35, 60, 120):
            result.append(max(p + 2, 16))
    return np.array(result)


HORIZONS = horizons()


def mirror_transform(x):
    parity = torch.ones(x.shape[-1], device=x.device, dtype=x.dtype)
    parity[:2] = -1
    if x.shape[-1] > 5:
        parity[5:] = -1
    permutation = torch.arange(x.shape[-1], device=x.device)
    permutation[2] = 3
    permutation[3] = 2
    return x[..., permutation] * parity, permutation, parity


class EncoderWO04(torch.nn.Module):
    def __init__(self, channels, width=64):
        super().__init__()
        self.channels = channels
        self.input = torch.nn.Conv1d(channels * 2, width, 1)
        self.blocks = torch.nn.ModuleList(
            [torch.nn.Conv1d(width, width, 3, dilation=2 ** i) for i in range(8)])
        self.projection = torch.nn.Linear(width, 128)
        self.reconstruction = torch.nn.Conv1d(width, channels, 1)

    def _encode(self, x, mask):
        h = self.input(torch.cat([x, mask.to(x.dtype)], -1).transpose(1, 2))
        for i, layer in enumerate(self.blocks):
            h = h + F.gelu(layer(F.pad(h, (2 * 2 ** i, 0))))
        return self.projection(h[:, :, -1]), self.reconstruction(h).transpose(1, 2)

    def forward(self, x, mask):
        xm, permutation, parity = mirror_transform(x)
        z, r = self._encode(x, mask)
        zm, rm = self._encode(xm, mask[..., permutation])
        z_out = torch.cat([(z[:, :SHAPE_DIM] + zm[:, :SHAPE_DIM]) / 2,
                           (z[:, SHAPE_DIM:] - zm[:, SHAPE_DIM:]) / 2], dim=-1)
        reconstruction = (r + rm[..., permutation] * parity) / 2
        return z_out, F.normalize(z_out, dim=-1), reconstruction


def vicreg(a, b):
    invariance = F.mse_loss(a, b)
    variance = sum(F.relu(1 - torch.sqrt(z.var(0, unbiased=False) + 1e-4)).mean()
                   for z in (a, b))
    covariance = 0
    for z in (a, b):
        z = z - z.mean(0)
        cov = z.T @ z / max(len(z) - 1, 1)
        covariance += (cov.square().sum() - cov.diag().square().sum()) / z.shape[1]
    return 25 * invariance + 25 * variance + covariance


class TensorStore:
    def __init__(self, data_dir, channels):
        self.channels = channels
        self.features, self.valid, self.endpoints = [], [], []
        files = sorted(Path(data_dir).glob('*.npz'))
        assert files, f'no npz in {data_dir}'
        for idx, path in enumerate(files):
            with np.load(path, allow_pickle=False) as d:
                feat = d['features'][:, :channels].astype('float32')
                count = int(d['feature_count'])
                valid = np.unpackbits(d['valid_bits'], axis=-1, count=count)
                valid = valid[:, :channels].astype(bool)
                ends = d['window_ends'].astype(int)
            self.features.append(feat)
            self.valid.append(valid)
            for end in ends:
                if end >= 63:
                    self.endpoints.append((idx, int(end)))
        self.endpoints = np.array(self.endpoints)
        self.input_npz_count=len(files)
        h=hashlib.sha256()
        for path in files:
            h.update(path.name.encode()); h.update(hashlib.sha256(path.read_bytes()).digest())
        self.input_npz_fingerprint=h.hexdigest()
        print(f'files={len(files)} endpoints={len(self.endpoints)}', flush=True)

    def batch(self, rng, batch_size, length):
        eligible = self.endpoints[self.endpoints[:, 1] >= length - 1]
        picks = eligible[rng.integers(0, len(eligible), batch_size)]
        x = np.empty((batch_size, length, self.channels), 'float32')
        m = np.empty((batch_size, length, self.channels), bool)
        for i, (idx, end) in enumerate(picks):
            x[i] = self.features[idx][end - length + 1:end + 1]
            m[i] = self.valid[idx][end - length + 1:end + 1]
        return x, m


def masked_view(x, valid, rng, mode):
    """Dependency-closure masking v2. mode='end': hide last 4-12 rows;
    mode='block': hide a random contiguous 15% block."""
    batch, length, channels = x.shape
    hidden = np.zeros((batch, length), bool)
    for i in range(batch):
        if mode == 'end':
            width = int(rng.integers(4, 13))
            hidden[i, length - width:] = True
        else:
            width = max(1, int(round(length * 0.15)))
            start = int(rng.integers(0, length - width + 1))
            hidden[i, start:start + width] = True
    blocked = np.zeros_like(valid)
    for col in range(channels):
        horizon = int(HORIZONS[col])
        for lag in range(min(horizon, length)):
            if lag == 0:
                blocked[:, :, col] |= hidden
            else:
                blocked[:, lag:, col] |= hidden[:, :-lag]
    visible = valid & ~blocked
    view = np.where(visible, x, 0).astype('float32')
    return view, visible, hidden[:, :, None] & valid


def save_weights(model, out, arm, seed):
    path = out / f'{arm}_seed{seed}.safetensors'
    try:
        from safetensors.torch import save_file
        save_file({k: v.detach().cpu().contiguous()
                   for k, v in model.state_dict().items()}, str(path))
    except ImportError:
        path = out / f'{arm}_seed{seed}.pt'
        torch.save(model.state_dict(), path)
    return path.name


def train_one(store, arm, seed, args, device):
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    channels = 5 if arm == 'B2-P' else 33
    model = EncoderWO04(channels).to(device)
    metrics = {'arm': arm, 'seed': seed, 'channels': channels,
               'parameters': sum(p.numel() for p in model.parameters()),
               'train_period': '2016-2021 (tensor package boundary)',
               'train_cutoff_epoch_exclusive': 1640995200,
               'input_npz_count': getattr(store, 'input_npz_count', None),
               'input_npz_fingerprint': getattr(store, 'input_npz_fingerprint', None),
               'epochs': []}
    if arm == 'B1':
        metrics['note'] = 'random init only; no pretraining'
        metrics['weights'] = save_weights(model, args.out, arm, seed)
        return model, metrics
    optimizer = torch.optim.Adam(model.parameters(), lr=1e-3)
    total_steps = args.epochs * args.steps
    scheduler = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, total_steps)
    scaler = torch.amp.GradScaler('cuda', enabled=device.type == 'cuda')
    step = 0
    for epoch in range(args.epochs):
        begin = time.perf_counter()
        losses, recons, vics = [], [], []
        model.train()
        for _ in range(args.steps):
            length = int(rng.choice(WINDOWS))
            x, m = store.batch(rng, args.batch, length)
            xa, ma, hidden = masked_view(x, m, rng, 'end')
            xb, mb, _ = masked_view(x, m, rng, 'block')
            xa_t = torch.tensor(xa, device=device)
            ma_t = torch.tensor(ma, device=device)
            xb_t = torch.tensor(xb, device=device)
            mb_t = torch.tensor(mb, device=device)
            target = torch.tensor(x, device=device)
            select = torch.tensor(hidden, device=device)
            with torch.amp.autocast('cuda', enabled=device.type == 'cuda'):
                z, _, reconstruction = model(xa_t, ma_t)
                zb, _, _ = model(xb_t, mb_t)
                recon_loss = ((reconstruction - target).square()[select].mean()
                              if select.any() else reconstruction.sum() * 0)
                vic = vicreg(z.float(), zb.float())
                loss = recon_loss + 0.5 * vic
            assert torch.isfinite(loss), 'nonfinite loss'
            optimizer.zero_grad()
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            losses.append(float(loss.detach()))
            recons.append(float(recon_loss.detach()))
            vics.append(float(vic.detach()))
            step += 1
            if args.smoke and step >= 2:
                break
        record = {'epoch': epoch, 'seconds': time.perf_counter() - begin,
                  'loss': float(np.mean(losses)),
                  'recon': float(np.mean(recons)),
                  'vicreg': float(np.mean(vics))}
        metrics['epochs'].append(record)
        print(arm, seed, record, flush=True)
        if args.smoke:
            break
    metrics['weights'] = save_weights(model, args.out, arm, seed)
    # 32 deterministic anchors for cross-device audit
    model.eval()
    rng_anchor = np.random.default_rng(20261212)
    x, m = store.batch(rng_anchor, 32, 384)
    with torch.no_grad():
        z, _, _ = model(torch.tensor(x, device=device),
                        torch.tensor(m, device=device))
    np.save(args.out / f'{arm}_seed{seed}_anchors.npy', z.cpu().numpy())
    np.savez(args.out / f'{arm}_seed{seed}_anchor_inputs.npz', x=x, mask=m)
    return model, metrics


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--data', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--arms', default='B1,B2-P,B2-M')
    ap.add_argument('--seeds', default='17,43,89')
    ap.add_argument('--epochs', type=int, default=8)
    ap.add_argument('--steps', type=int, default=600)
    ap.add_argument('--batch', type=int, default=256)
    ap.add_argument('--smoke', action='store_true')
    args = ap.parse_args()
    args.out = Path(args.out)
    args.out.mkdir(parents=True, exist_ok=True)
    device = torch.device('cuda' if torch.cuda.is_available() else 'cpu')
    print('device', device,
          torch.cuda.get_device_name(0) if device.type == 'cuda' else '', flush=True)
    arms = args.arms.split(',')
    seeds = [int(s) for s in args.seeds.split(',')]
    stores = {}
    all_metrics = []
    for arm in arms:
        channels = 5 if arm == 'B2-P' else 33
        if channels not in stores:
            stores[channels] = TensorStore(args.data, channels)
        for seed in seeds:
            _, metrics = train_one(stores[channels], arm, seed, args, device)
            all_metrics.append(metrics)
            (args.out / 'training_metrics.json').write_text(
                json.dumps(all_metrics, indent=2))
    print(json.dumps([{k: m[k] for k in ('arm', 'seed', 'weights')}
                      for m in all_metrics], indent=2))



# ---- Kaggle kernel entry ----
import os, sys
_candidates=[Path('/kaggle/input/pattern-tensors-2016-2021-v3'),Path('/kaggle/input/datasets/pjingz/pattern-tensors-2016-2021-v3')]
_data=next((p for p in _candidates if p.exists()),None)
if _data is None:
    for _root,_dirs,_files in os.walk('/kaggle/input'):
        if any(f.endswith('.npz') for f in _files):
            _data=Path(_root);break
print('data dir:',_data,flush=True)
assert _data is not None
print('npz count:',len(list(_data.glob('*.npz'))),flush=True)
print('cuda devices:',torch.cuda.device_count(),
      [torch.cuda.get_device_name(i) for i in range(torch.cuda.device_count())],flush=True)
sys.argv=['train_kernel','--data',str(_data),'--out','/kaggle/working/wo04',
          '--arms',os.environ.get('WO04_ARMS','B1,B2-P,B2-M'),
          '--seeds',os.environ.get('WO04_SEEDS','17,43,89'),
          '--epochs',os.environ.get('WO04_EPOCHS','8'),
          '--steps',os.environ.get('WO04_STEPS','600'),
          '--batch','256']
main()
