import json
import os
from pathlib import Path
import tempfile
import unittest

from aesthetic.k_evidence import _fingerprint
from frozen_datasets import make_reference, object_root


class TemplateContentCacheTests(unittest.TestCase):
    def fixture(self, root, shared=False):
        folder = root / 'strategy-research-v2/STR-V2-0010_入场研究_K-好K'
        samples = folder / '系统记录/samples'
        samples.mkdir(parents=True)
        snapshot = folder / 'snapshot.json'
        raw = b'{"bars":[{"close":1}]}'
        if shared:
            ref = make_reference(root, raw)
            snapshot.write_text(json.dumps(ref))
            target = object_root(root) / (ref['sha256'] + '.json.gz')
        else:
            snapshot.write_bytes(raw)
            target = snapshot
        (samples / 'S-1.json').write_text(json.dumps({'snapshot_path':str(snapshot.relative_to(root))}))
        (samples / 'current-index.json').write_text(json.dumps({'samples':[{'sample_path':'系统记录/samples/S-1.json'}]}))
        return target

    def test_equal_size_and_mtime_snapshot_revision_invalidates(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); target=self.fixture(root)
            before=_fingerprint(root); stat=target.stat()
            target.write_bytes(target.read_bytes().replace(b':1',b':2'))
            os.utime(target, ns=(stat.st_atime_ns,stat.st_mtime_ns))
            self.assertNotEqual(before,_fingerprint(root))

    def test_shared_object_content_change_invalidates_even_with_same_stat(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); target=self.fixture(root,shared=True)
            before=_fingerprint(root); stat=target.stat(); raw=bytearray(target.read_bytes())
            raw[-1]^=1;target.write_bytes(raw)
            os.utime(target,ns=(stat.st_atime_ns,stat.st_mtime_ns))
            self.assertNotEqual(before,_fingerprint(root))


if __name__ == '__main__':
    unittest.main()
