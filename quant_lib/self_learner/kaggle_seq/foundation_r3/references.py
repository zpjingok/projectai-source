import json
import pandas as pd
from .common import OUT,sha

def load_reference(model='18D+84D',fold='pooled'):
    protocol=json.loads((OUT/'PROTOCOL.json').read_text());entry=protocol['b0_reference']['files'][model][str(fold)];path=OUT/entry['file']
    if sha(path)!=entry['sha256']:raise ValueError('pinned OOF hash mismatch; refit cannot replace reference')
    return pd.read_parquet(path)

def assert_primary_reference(frame):
    from .statistics import validate_pair
    expected=load_reference();validate_pair(frame,expected)
    if not (frame.probability.to_numpy()==expected.probability.to_numpy()).all():raise ValueError('reference must equal pinned saved OOF; no refitted replacement')
    return True
