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
sys.path.insert(0,str(S))
import demo


class DemoRollback(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.out = self.base/'demo'

    def snapshot(self):
        return {p.relative_to(self.base): p.read_bytes() if p.is_file() else None
                for p in self.base.rglob('*')}

    def seed(self):
        (self.out/'preview/builds/old').mkdir(parents=True)
        (self.out/'board.html').write_bytes(b'previous board')
        (self.out/'preview/manifest.json').write_bytes(b'previous manifest')
        for ext in ('mp4','srt'):
            (self.out/f'preview/builds/old/animatic.{ext}').write_bytes(b'previous '+ext.encode())

    def missing_encoder(self, *args):
        before = self.snapshot()
        result = subprocess.run([sys.executable,S/'demo.py','--base-dir',self.base,*args],
                                env=dict(os.environ,PATH=str(self.base)),capture_output=True)
        self.assertEqual(result.returncode,1)
        self.assertEqual(json.loads(result.stderr)['error'],'FFMPEG_MISSING')
        self.assertEqual(before,self.snapshot())

    def test_no_board_on_failure(self):
        self.missing_encoder()

    def test_preserve_prior_delivery(self):
        self.seed()
        self.missing_encoder('--overwrite')

    def test_manifest_fault(self):
        for overwrite in (False,True):
            if overwrite:
                self.seed()
            before = self.snapshot()
            with demo.staging_dir(self.out) as tmp:
                (tmp/'board.html').write_bytes(b'new')
                folder = tmp/'preview'
                folder.mkdir()
                info = dict(artifacts=[])
                for name in ('animatic.mp4','animatic.srt'):
                    (folder/name).write_bytes(b'new')
                    info['artifacts'].append(dict(path=name,sha256=hashlib.sha256(b'new').hexdigest()))
                (folder/'manifest.json').write_text(json.dumps(info),encoding='utf-8')
                with patch('core.atomic.publish',side_effect=OSError('manifest fault')):
                    with self.assertRaisesRegex(OSError,'manifest fault'):
                        demo.commit_demo(tmp,self.out/'preview',info,overwrite)
            self.assertEqual(before,self.snapshot())

    def test_obsolete_lock_does_not_prevent_retry(self):
        (self.out/'.demo-writer').mkdir(parents=True)
        self.missing_encoder('--overwrite')
