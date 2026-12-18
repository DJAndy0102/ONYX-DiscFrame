"""Stop a separate writer at deterministic boundaries, including real OS kill."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

S = Path(__file__).resolve().parents[1]/'scripts'
sys.path.insert(0, str(S))
from core import atomic

# Distinct payloads per process make torn publications observable. Exercise the
# real demo, private staging, hashing, and publication, with only encoding stubbed.
WORKER = """
import sys, os, time, hashlib, json
from pathlib import Path
sys.path.insert(0, sys.argv.pop(1))
stop, token = sys.argv.pop(1), sys.argv.pop(1).encode()
import demo, core.atomic as atomic
def barrier(at):
    if stop == at:
        print('STOP', flush=True)
        time.sleep(60)
def fake(script, *args):
    if script == 'render_board.py':
        Path(args[args.index('--output')+1]).write_bytes(token)
        barrier('board')
        return {}
    folder = Path(args[args.index('--out-dir')+1])
    folder.mkdir()
    record = dict(artifacts=[],render_level='test',degraded=False,elapsed_s=0)
    for ext in ('mp4','srt'):
        f = folder/('animatic.'+ext)
        f.write_bytes(token)
        barrier('media')
        record['artifacts'].append(dict(path=f.name,sha256=hashlib.sha256(token).hexdigest()))
    (folder/'manifest.json').write_bytes(json.dumps(record).encode())
    return record
demo.invoke = fake
original = atomic.atomic_commit_file
def commit(*args, **kwargs):
    barrier('before')
    original(*args, **kwargs)
    barrier('after')
atomic.atomic_commit_file = commit
sys.exit(demo.cli(demo.main))
"""


class Publication(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name).resolve()
        self.root = self.base/'demo/preview'
        self.manifest = self.root/'manifest.json'

    def launch(self, token, stop='never', overwrite=True):
        return subprocess.Popen([sys.executable,'-c',WORKER,S,stop,token,'--base-dir','.',
                                 *(['--overwrite'] if overwrite else [])], cwd=self.base,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run_ok(self, token):
        with self.launch(token) as p:
            out, err = p.communicate(timeout=30)
            self.assertEqual(p.returncode,0,err)
            return json.loads(out)

    def kill(self, at):
        with self.launch('cut',at) as p:
            try:
                self.assertEqual(p.stdout.readline().strip(),b'STOP')
            finally:
                p.kill()
                p.communicate(timeout=10)
        self.assertNotEqual(p.returncode,0)
        self.assertFalse((self.base/'demo/.demo-writer').exists())

    def verify(self, token):
        m = json.loads(self.manifest.read_bytes())
        self.assertEqual(len(m['artifacts']),3)
        self.assertEqual({Path(a['path']).name for a in m['artifacts']},
                         {'board.html','animatic.mp4','animatic.srt'})
        for a in m['artifacts']:
            f = self.root/a['path']
            self.assertEqual(f.parent,self.root/'builds'/m['build_id'])
            self.assertEqual(f.read_bytes(),token.encode())
            self.assertEqual(hashlib.sha256(f.read_bytes()).hexdigest(),a['sha256'])

    def interrupted(self, phase):
        prev = self.run_ok('old')
        before = self.manifest.read_bytes()
        self.kill(phase)
        self.assertEqual(before,self.manifest.read_bytes())
        self.verify('old')
        self.run_ok('restart')
        self.verify('restart')
        for key in ('movie','board','subtitles'):
            self.assertEqual((self.base/prev[key]).read_bytes(),b'old')

    def test_kill_board(self):
        self.interrupted('board')

    def test_kill_media(self):
        self.interrupted('media')

    def test_kill_before_switch(self):
        self.interrupted('before')

    def test_kill_after_switch(self):
        self.run_ok('old')
        self.kill('after')
        self.verify('cut')

    def test_kill_first_then_no_overwrite(self):
        self.kill('before')
        self.assertFalse(self.manifest.exists())
        with self.launch('retry',overwrite=False) as p:
            _, err = p.communicate(timeout=30)
            self.assertEqual(p.returncode,0,err)
        self.verify('retry')

    def race(self, overwrite):
        children = [self.launch(str(i),overwrite=overwrite) for i in range(6)]
        winners = []
        for i,p in enumerate(children):
            with p:
                out, err = p.communicate(timeout=30)
                if p.returncode:
                    self.assertEqual(p.returncode,1,err)
                    self.assertEqual(json.loads(err)['error'],'OUTPUT_EXISTS')
                else:
                    winners.append(str(i))
                    for key in ('board','movie','subtitles'):
                        self.assertEqual((self.base/json.loads(out)[key]).read_bytes(),str(i).encode())
        self.assertEqual(len(winners),6 if overwrite else 1)
        latest = json.loads(self.manifest.read_bytes())
        token = (self.root/latest['artifacts'][0]['path']).read_bytes().decode()
        self.assertIn(token,winners)
        self.verify(token)

    def test_six_first(self):
        self.race(False)

    def test_six_overwrites(self):
        self.race(True)

    def test_windows_reader(self):
        err = PermissionError()
        err.winerror = 32
        with patch.object(os,'replace',side_effect=[err,err,None]) as replace:
            atomic.replace_file('a','b')
            self.assertEqual(replace.call_count,3)

    def test_windows_retry_bound(self):
        err = PermissionError()
        err.winerror = 5
        with patch.object(os,'replace',side_effect=err) as replace:
            with self.assertRaises(PermissionError):
                atomic.replace_file('a','b')
            self.assertEqual(replace.call_count,5)

    def test_no_retry_unrelated_error(self):
        with patch.object(os,'replace',side_effect=PermissionError()) as replace:
            with self.assertRaises(PermissionError):
                atomic.replace_file('a','b')
            self.assertEqual(replace.call_count,1)
