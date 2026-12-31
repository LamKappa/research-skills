"""Offline tests. The external reader is a synthetic command in a temporary directory."""
import concurrent.futures
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPT = Path(__file__).resolve().parents[2] / "skills/lean-certificate-batch/scripts/batch.py"
spec = importlib.util.spec_from_file_location("batch", SCRIPT)
batch = importlib.util.module_from_spec(spec)
spec.loader.exec_module(batch)

# Only two read operations are implemented. No artifact from a real project is needed.
STUB = r'''#!/usr/bin/env python3
from pathlib import Path
import argparse, hashlib, json, os, sys
assert sys.argv[1:3] == ["problem", "rules"]
a = argparse.ArgumentParser()
a.add_argument("--at")
a.add_argument("--expect")
a.add_argument("--json",action="store_true")
v = a.parse_args(sys.argv[3:])
assert not os.getenv("BASH_ENV") and not os.getenv("PYTHONPATH")
name = v.at or Path("active").read_text()
txt = Path(name).read_text()
digest = hashlib.sha256(txt.encode()).hexdigest()
if v.expect and digest != v.expect: sys.exit(3)
doc = "docs/rules."+name+".md"
info = dict(version=name,sha256=digest,document=doc,selector="synthetic",
            lean_commit="sample",audit_sha256="1"*64,permitted_axioms=[])
if v.json:
    print(json.dumps(info))
    if Path("race").exists():Path("active").write_text("v11.1")
    if Path("churn").exists():Path("active").write_text("v11" if name=="v11.1" else "v11.1")
else:
    print("current", name, doc)
    print("SHA-256", digest)
    print()
    print(txt if not Path("corrupt").exists() else "damaged",end="")
'''

class Batch(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.home = Path(t.name).resolve()
        self.auth = self.home / "independent reader"
        self.cwd = self.home / "separate task"
        (self.cwd/"scripts").mkdir(parents=True)
        self.cmd = self.auth/"verified-reader"
        self.cmd.parent.mkdir(parents=True)
        self.cmd.write_text(STUB)
        self.cmd.chmod(0o700)
        self.old = "Case A\n\n" + "Evidence\n"*7000
        self.new = "Case B\n"
        (self.auth/"v11").write_text(self.old)
        (self.auth/"v11.1").write_text(self.new)
        self.pointer = self.auth/"active"
        self.pointer.write_text("v11")
        self.receipt = self.cwd/"pin.json"
        self.env = {**os.environ, "HOME":str(self.home),"PYTHONPATH":str(self.cwd),
                    "BASH_ENV":str(self.cwd/"no.sh")}

    def call(self,*args):
        return subprocess.run([sys.executable,"-IB",str(SCRIPT),args[0],"--reader",str(self.cmd),*args[1:]],env=self.env,
                              cwd=self.cwd,capture_output=True,timeout=15)

    def good(self,*args):
        r=self.call(*args,"--json")
        self.assertEqual(r.returncode,0,r.stderr)
        obj=json.loads(r.stdout)
        self.assertEqual(hashlib.sha256(obj["body"].encode()).hexdigest(),obj["rules"]["sha256"])
        return obj

    def bad(self,*args):
        r=self.call(*args)
        self.assertNotEqual(r.returncode,0)
        self.assertEqual(r.stdout,b"")

    def test_same_process_reads_each_batch_including_rollback(self):
        with patch.dict(os.environ,self.env):
            for tag,text in [("v11",self.old),("v11.1",self.new),("v11",self.old)]:
                self.pointer.write_text(tag)
                info,body=batch.load(reader=self.cmd)
                self.assertEqual((info['version'],body),(tag,text))

    def test_full_unicode_output_and_no_default_files(self):
        before=set(self.cwd.iterdir())
        r=self.call('start')
        self.assertEqual(r.returncode,0)
        raw,body=r.stdout.split(b'\n\n',1)
        self.assertEqual(body,self.old.encode())
        self.assertEqual(json.loads(raw)['sha256'],hashlib.sha256(body).hexdigest())
        self.assertEqual(set(self.cwd.iterdir()),before)

    def test_pin_and_replay_use_original(self):
        a=self.good('start','--record','pin.json')
        saved=self.receipt.read_bytes()
        self.assertEqual(json.loads(saved),a['rules'])
        self.assertNotIn('Case A',saved.decode())
        self.pointer.write_text("v11.1")
        self.assertEqual(self.good("start")["body"],self.new)
        self.assertEqual(self.good("replay","--record","pin.json"),a)
        self.assertEqual(self.good("replay","--at","v11","--expect",a["rules"]["sha256"]),a)
        self.bad("start","--record","pin.json")
        self.assertEqual(self.receipt.read_bytes(),saved)

    def test_replay_is_not_a_fallback_to_current(self):
        self.good('start','--record','pin.json')
        self.pointer.write_text("v11.1")
        (self.auth/'v11').write_text('tampered')
        self.bad('replay','--record','pin.json')
        self.bad('replay','--at','v11.1')
        self.bad('replay','--at','v11','--expect','0'*64)
        self.bad('replay')
        self.bad('replay','--at','v11','--record','pin.json')
        self.bad('replay','--at','../../v11','--expect','1'*64)
        self.assertEqual(self.pointer.read_text(),'v11.1')

    def test_refuse_changed_trust(self):
        r=self.good('start')['rules']
        for key,value in [('permitted_axioms',['unexpected']),('selector','other'),('audit_sha256','a'*64)]:
            self.receipt.write_text(json.dumps({**r,key:value}))
            self.bad('replay','--record','pin.json')

    def test_corruption_never_binds(self):
        (self.auth/'corrupt').touch()
        self.bad('start','--record','pin.json')
        self.assertFalse(self.receipt.exists())

    def test_no_mixed_version_on_concurrent_switch(self):
        (self.auth/'race').touch()
        result=self.good('start','--record','pin.json')
        self.assertEqual(result['body'],self.new)
        self.assertEqual(json.loads(self.receipt.read_bytes()),result['rules'])

    def test_unstable_pointer_does_not_bind(self):
        (self.auth/'churn').touch()
        self.bad('start','--record','pin.json')
        self.assertFalse(self.receipt.exists())

    def test_no_fresh_read_for_an_existing_receipt(self):
        self.good('start','--record','pin.json')
        (self.auth/'race').touch()
        self.bad('start','--record','pin.json')
        self.assertEqual(self.pointer.read_text(),'v11')

    def test_missing_reader_and_executable_in_current_directory(self):
        local=self.cwd/'scripts/project'
        local.write_text('#!/bin/sh\ntouch victim\n')
        local.chmod(0o700)
        self.cmd.rename(self.cmd.with_name('unavailable'))
        self.bad('start','--record','pin.json')
        self.assertFalse((self.cwd/'victim').exists())
        self.assertFalse(self.receipt.exists())
        self.cmd.symlink_to(local)
        self.bad('start')
        self.assertFalse((self.cwd/'victim').exists())

    def test_reject_path_escapes_and_links(self):
        (self.cwd/'outside').symlink_to(self.home)
        for p in ('../pin.json',str(self.home/'pin.json'),'outside/pin.json'):
            self.bad('start','--record',p)
        self.assertFalse((self.home/'pin.json').exists())
        self.receipt.symlink_to(self.auth/'active')
        self.bad('start','--record','pin.json')
        self.bad('replay','--record','pin.json')
        self.assertEqual(self.pointer.read_text(),'v11')

    def test_two_starts_cannot_replace_one_receipt(self):
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(lambda _:self.call('start','--record','pin.json'),range(2)))
        self.assertEqual(sorted(x.returncode for x in results),[0,1])
        self.assertEqual(self.good('replay','--record','pin.json')['body'],self.old)
        self.assertFalse(list(self.cwd.glob('.batch-*')))

    def test_no_activation_or_session_control(self):
        for args in [('start','--activate','v11.1'),('resume',),('send',),('start','--at','v11')]:
            self.bad(*args)
        self.assertEqual(self.pointer.read_text(),"v11")


    def test_duplicate_fields_are_ambiguous(self):
        current = self.good('start')['rules']
        # The last occurrence is the intact value in all three examples.
        for key, wrong in (('version', 'v10'), ('sha256', '0'*64), ('permitted_axioms', ['other'])):
            with self.subTest(key=key):
                bad = json.dumps({key:wrong})[:-1] + ',' + json.dumps(current)[1:]
                self.receipt.write_text(bad)
                self.bad('replay', '--record', 'pin.json')
                self.assertEqual(self.receipt.read_text(), bad)

    def test_ambiguous_reader_metadata_never_binds(self):
        info = self.good('start')['rules']
        damaged = b'{"version":"v10",' + json.dumps(info).encode()[1:]
        with patch.object(batch, "executable_reader") as make_reader:
            local = make_reader.return_value
            local.return_value = damaged
            with self.assertRaisesRegex(ValueError, "Duplicate JSON fields"):
                batch.load(reader=self.cmd)
            local.assert_called_once_with("--json")

    def test_header_requires_exact_tokens(self):
        info = self.good('start')['rules']
        raw = json.dumps(info).encode()
        for key, suffix in (('version','0'), ('document','.copy'), ('sha256','0')):
            with self.subTest(key=key):
                altered = {**info, key:info[key]+suffix}
                reply = ("current {version} {document}\nSHA-256 {sha256}\n\n".format(**altered)
                         + self.old).encode()
                with patch.object(batch, "executable_reader") as reader, self.assertRaises(ValueError):
                    reader.return_value.side_effect = [raw, reply]
                    batch.load(reader=self.cmd)

    def test_final_dot_is_not_a_file(self):
        for path in ("subdir/.", "subdir/", "subdir//.", "."):
            with self.subTest(path=path):
                self.bad("start", "--record", path)
                self.assertFalse((self.cwd/"subdir").exists())
        self.good("start", "--record", "./pin.json")
        self.bad("replay", "--record", "pin.json/.")

    def test_nested_original_replays_across_batches(self):
        folder = self.cwd/"批次 1"
        folder.mkdir()
        key = "批次 1/规范.json"
        initial = self.good("start", "--record", key)
        self.pointer.write_text("v11.1")
        self.assertEqual(initial, self.good("replay", "--record", key))
        self.assertEqual(self.good("start")['rules']['version'], "v11.1")
        self.assertEqual([f.name for f in folder.iterdir()], ["规范.json"])

    def test_replaced_record_during_file_read(self):
        self.good("start","--record","pin.json")
        old = os.getcwd()
        original = os.fstat
        inode = self.receipt.stat().st_ino
        def inspect(fd):
            value = original(fd)
            if value.st_ino == inode and self.receipt.stat().st_ino == inode:
                replacement = self.cwd/"temporary"
                replacement.write_bytes(self.receipt.read_bytes())
                replacement.replace(self.receipt)
            return value
        try:
            os.chdir(self.cwd)
            with patch.object(batch.os, "fstat", side_effect=inspect), self.assertRaisesRegex(ValueError, "changed"):
                batch.read_record("pin.json")
        finally:
            os.chdir(old)

    def test_record_changed_during_reader_query(self):
        from contextlib import redirect_stdout, redirect_stderr
        import io
        first = self.good("start","--record","pin.json")
        self.pointer.write_text("v11.1")
        second = self.good("start")["rules"]
        def intervening(**kwargs):
            self.receipt.write_text(json.dumps(second))
            return first["rules"],first["body"]
        old = os.getcwd()
        output,err = io.StringIO(),io.StringIO()
        try:
            os.chdir(self.cwd)
            with patch.object(batch, "load", side_effect=intervening), \
                 redirect_stdout(output), redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                batch.main(["replay","--record","pin.json"])
            self.assertEqual(cm.exception.code,1)
            self.assertFalse(output.getvalue())
            self.assertIn("during replay",err.getvalue())
        finally:
            os.chdir(old)


if __name__ == "__main__":
    unittest.main()
