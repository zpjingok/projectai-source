"""Synthetic preimages are independent of the private tables."""
import gzip
import hashlib
import math
import os
import sys
import unittest

sys.path.insert(0,os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from src.checks import canonical_records, commitment, normalized, decode, semantic_diff


class CommitmentTests(unittest.TestCase):
    def test_fixed_precision_and_types(self):
        source=b'{"z":[1,1.0,true,0,false,null],"a":[-0.0,-1e-14,1.2345678912346]}'
        target=(b'{"a":[0.000000000000,0.000000000000,1.234567891235],'
                b'"z":[1,1.000000000000,true,0,false,null]}\n')
        self.assertEqual(normalized(decode(source)),target)
        self.assertEqual(commitment('timing.json',source),hashlib.sha256(target).hexdigest())
        self.assertEqual(commitment('timing.json',target),commitment('timing.json',source))
        self.assertNotEqual(commitment('timing.json',source),hashlib.sha256(source).hexdigest())
        for x,y in [(1,True),(0,False),(1,1.0),(0,0.0)]:
            self.assertNotEqual(normalized(x),normalized(y))
            self.assertTrue(semantic_diff(x,y))

    def test_ulp_and_tampering(self):
        def digest(x):
            return commitment('timing.json',repr(x).encode())
        self.assertEqual(digest(-0.0),digest(0.0))
        self.assertEqual(digest(1.0),digest(math.nextafter(1.0,2.0)))
        self.assertNotEqual(digest(1.0),digest(1.000000000002))
        self.assertTrue(semantic_diff(1.0,1.000000000002))
        # Absolute tolerance and rounding buckets are different relations.
        self.assertFalse(semantic_diff(0.0,1e-12))
        self.assertNotEqual(digest(0.0),digest(1e-12))

    def test_nonfinite_duplicates_and_invalid_rows(self):
        for bad in (b'NaN',b'Infinity',b'-Infinity',b'1e999',b'-1e999',b'{"a":1,"a":2}',b' '):
            with self.assertRaises(ValueError):
                commitment('timing.json',bad)
            with self.assertRaises(ValueError):
                commitment('events.jsonl.gz',gzip.compress(b'{}\n'+bad+b'\n',mtime=0))
        with self.assertRaises(ValueError):
            commitment('unknown.json',b'{}')

    def test_decoded_stream_order_and_metadata(self):
        rows=[b'{"i":1,"x":0.000000000000}\n',b'{"i":2,"x":0.125000000000}\n']
        raw=gzip.compress(b'{"x":-0.0,"i":1}\r\n{"i":2,"x":1.25e-1}',mtime=1)
        self.assertEqual(list(canonical_records('events.jsonl.gz',raw)),rows)
        expected=hashlib.sha256(b''.join(rows)).hexdigest()
        for stream in (raw,gzip.compress(b''.join(rows),mtime=2)):
            self.assertEqual(commitment('events.jsonl.gz',stream),expected)
        for changed in (rows[::-1],rows[:1],rows+rows[:1]):
            self.assertNotEqual(commitment('events.jsonl.gz',gzip.compress(b''.join(changed),mtime=0)),expected)
