import collections, json
from pathlib import Path
import pandas as pd
ROOT = Path('/Users/zpjing/Downloads/ProjectAI/S_Research')
OLD = ROOT/'runs/kaggle_batch0_20261212'; V2 = ROOT/'runs/kaggle_batch0_finish_v2'
REVIEW = ROOT/'runs/kaggle_batch0_finish_v3_independent_review'
tfs = ('5m','10m','15m','30m','60m','120m','240m','1d')
universe = []
for tf in tfs: universe += sorted((OLD/'package').glob(f'*_{tf}.parquet'))
universe += sorted((V2/'aligned').glob('*.parquet'))
short = []
for p in universe:
    f = pd.read_parquet(p, columns=['close_ts'])
    rows = int((f.close_ts < 1640995200).sum())
    if rows < 64:
        short.append({'timeframe': p.stem.rsplit('_',1)[-1], 'rows_pre2022': rows, 'rows_total': len(f)})
out = {'universe': len(universe),
       'by_timeframe': dict(collections.Counter(p.stem.rsplit('_',1)[-1] for p in universe)),
       'short_pre2022': short}
(REVIEW/'skipped_check.json').write_text(json.dumps(out, indent=1))
print(json.dumps(out))
