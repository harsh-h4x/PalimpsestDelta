import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from palimpsestdelta import CompareError, Limits, compare_bytes, compare_files


def snap(value):
    return json.dumps(value, separators=(",", ":")).encode()


def record(**kwargs):
    return {"id": "r", **kwargs}


class ComparisonTests(unittest.TestCase):
    def diff(self, old, new, **kwargs):
        return compare_bytes(snap(old), snap(new), **kwargs)

    def test_empty(self):
        self.assertEqual(self.diff([], [])["counts"], dict(added=0, removed=0, changed=0, unchanged=0))

    def test_add_remove(self):
        r = self.diff([{"id":"x"}], [{"id":"y"}])
        self.assertEqual(r["counts"]["added"], 1)
        self.assertEqual(r["counts"]["removed"], 1)
        self.assertIsNone(r["records"][0]["after_sha256"])

    def test_reorder(self):
        a=[{"id":"x","a":1,"b":2},{"id":"y"}]
        b=[{"id":"y"},{"b":2,"id":"x","a":1}]
        r=self.diff(a,b)
        self.assertEqual(r["counts"]["unchanged"],2)
        self.assertNotEqual(r["before"]["sha256"],r["after"]["sha256"])

    def test_nested(self):
        r=self.diff([record(x={"a":1,"b":2})],[record(x={"a":3,"c":4})])
        self.assertEqual([(x["path"],x["operation"]) for x in r["records"][0]["fields"]],
                         [("/x/a","changed"),("/x/b","removed"),("/x/c","added")])

    def test_array_atomic(self):
        r=self.diff([record(a=[1,2])],[record(a=[2,1])])
        self.assertEqual(r["records"][0]["fields"][0]["path"],"/a")

    def test_type_sensitive(self):
        for left,right in [(1,True),(1,1.0),(None,False),({},[])]:
            with self.subTest(left=left,right=right):
                self.assertEqual(self.diff([record(v=left)],[record(v=right)])["counts"]["changed"],1)

    def test_missing_vs_null(self):
        f=self.diff([record()],[record(v=None)])["records"][0]["fields"][0]
        self.assertEqual(f["operation"],"added")
        self.assertIsNone(f["before_sha256"])
        self.assertEqual(f["after_sha256"],hashlib.sha256(b"null").hexdigest())

    def test_escaped_field(self):
        f=self.diff([record(**{"a/b~":1})],[record(**{"a/b~":2})])["records"][0]["fields"][0]
        self.assertEqual(f["path"],"/a~1b~0")

    def test_custom_key(self):
        self.assertEqual(self.diff([{"k":"a"}],[{"k":"a"}],id_field="k")["counts"]["unchanged"],1)

    def test_raw_digest(self):
        raw=b'[ {"id":"x"} ]'
        self.assertEqual(compare_bytes(raw,raw)["before"]["sha256"],hashlib.sha256(raw).hexdigest())

    def test_value_not_printed(self):
        s=json.dumps(self.diff([{"id":"secret-id","v":"secret-before"}],[{"id":"secret-id","v":"secret-after"}]))
        for v in ["secret-id","secret-before","secret-after"]:
            self.assertNotIn(v,s)

    def test_deterministic(self):
        a=snap([record(x=1)]); b=snap([record(x=2)])
        self.assertEqual(compare_bytes(a,b),compare_bytes(a,b))

    def test_duplicate_id(self):
        with self.assertRaises(CompareError): self.diff([record(),record()],[])

    def test_duplicate_property(self):
        with self.assertRaises(CompareError): compare_bytes(b'[{"id":"a","x":{"a":1,"a":2}}]',b'[]')

    def test_bad_ids(self):
        for v in [{}, {"id":""}, {"id":1}, {"id":None}, {"id":True}]:
            with self.subTest(v=v), self.assertRaises(CompareError): self.diff([v],[])

    def test_bad_input(self):
        for raw in [b'{}',b'[1]',b'[',b'\xff',b'[{"id":"a","x":NaN}]',b'[{"id":"a","x":1e999}]']:
            with self.subTest(raw=raw), self.assertRaises(CompareError): compare_bytes(raw,b'[]')

    def test_limits(self):
        for limits in [Limits(max_bytes=1),Limits(max_nodes=1),Limits(max_depth=1),Limits(max_records=1)]:
            with self.subTest(limits=limits), self.assertRaises(CompareError):
                self.diff([record(x={"a":1}),{"id":"s"}],[],limits=limits)

    def test_change_limit(self):
        with self.assertRaises(CompareError):
            self.diff([record(a=1,b=1)],[record(a=2,b=2)],limits=Limits(max_changes=1))
        with self.assertRaises(CompareError):
            self.diff([], [{"id":"a"},{"id":"b"}],limits=Limits(max_changes=1))

    def test_invalid_limits(self):
        for kwargs in [{"max_nodes":0},{"max_depth":129},{"max_bytes":True}]:
            with self.subTest(kwargs=kwargs), self.assertRaises(CompareError): Limits(**kwargs)

    def test_unicode(self):
        r=self.diff([record(v="δ")],[record(v="अ")])
        self.assertEqual(r["counts"]["changed"],1)

    def test_file_input(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"a.json";p.write_bytes(b'[]')
            self.assertEqual(compare_files(p,p)["counts"]["unchanged"],0)
            with self.assertRaises(CompareError): compare_files(p,Path(d)/"missing")

    def test_cli(self):
        with tempfile.TemporaryDirectory() as d:
            a=Path(d)/"a.json";b=Path(d)/"b.json"
            a.write_bytes(b'[]');b.write_bytes(b'[{"id":"x"}]')
            command=[sys.executable,"-m","palimpsestdelta",str(a),str(b),"--fail-on-change"]
            r=subprocess.run(command,capture_output=True,text=True)
            self.assertEqual(r.returncode,1)
            self.assertEqual(json.loads(r.stdout)["counts"]["added"],1)
            b.write_bytes(b'bad')
            r=subprocess.run(command,capture_output=True,text=True)
            self.assertEqual(r.returncode,2)
            self.assertEqual(r.stdout,"")
            b.write_bytes(b'[]')
            self.assertEqual(subprocess.run(command,capture_output=True).returncode,0)
