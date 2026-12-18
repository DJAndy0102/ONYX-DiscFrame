"""Boundary regressions from the second independent review."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import assemble
import init_project
import validate_shotlist


def plan():
    return json.loads((ROOT / 'assets/templates/shotlist.example.json').read_text(encoding='utf-8'))


class Boundaries(unittest.TestCase):
    def test_n01_reset_incoming_only(self):
        data = plan()
        first, reset, after = data['shots'] = data['shots'][:3]
        first['exit_side'] = 'right'
        reset.update(axis_reset=True, entry_side='right')
        for side, opposite in [('left', 'right'), ('right', 'left')]:
            reset['exit_side'] = after['entry_side'] = side
            errors, _ = validate_shotlist.validate(data)
            self.assertEqual([(e['code'], e['shot_id']) for e in errors],
                             [('ENTRY_EXIT_MISMATCH', after['shot_id'])])
            after['entry_side'] = opposite
            self.assertEqual(validate_shotlist.validate(data)[0], [])

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires FFmpeg')
    def test_n02_mixed_copy_and_reencode(self):
        with tempfile.TemporaryDirectory() as td:
            a, b, target = [Path(td)/name for name in ('normal.mp4','rotated.mp4','joined.mp4')]
            assemble.run(assemble.ff()+['-f','lavfi','-i','color=red:s=96x64:r=25:d=1',
                                        '-c:v','libx264','-threads','2',a])
            help_text = subprocess.check_output(['ffmpeg','-hide_banner','-h','full'])
            cmd = assemble.ff()
            if b'-display_rotation' in help_text:
                cmd += ['-display_rotation:v:0','90'] + assemble.source(a)
            else:
                cmd += assemble.source(a) + ['-metadata:s:v:0','rotate=90']
            assemble.run(cmd+['-c','copy',b])
            self.assertEqual(assemble.display_size(assemble.probe(b)[0]), (64,96))
            with self.assertRaisesRegex(ValueError, 'reencode'):
                assemble.assemble([a,b],target,[],1)
            self.assertFalse(target.exists())
            assemble.assemble([a,b],target,[],1,reencode=True)
            video, _, fmt = assemble.probe(target)
            self.assertEqual(assemble.display_size(video), (96,64))
            self.assertAlmostEqual(assemble.duration(video,fmt),2,delta=.12)
            # The rotated red second shot should be pillarboxed, not stretched.
            raw = subprocess.check_output(assemble.ff()+assemble.source(target)+[
                '-ss','1.5','-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
            self.assertLess(raw[3*(32*96+4)], 20)
            self.assertGreater(raw[3*(32*96+48)], 220)

    def test_n02_distinguishes_same_size_rotations(self):
        def sig(angle):
            return assemble.signature(dict(width=96,height=64,tags={'rotate':angle}),None)
        self.assertNotEqual(sig(0), sig(180))
        self.assertNotEqual(sig(90), sig(-90))
        self.assertEqual(sig(-90), sig(270))
        self.assertEqual(sig(0), sig(360))

    def test_n03_bad_rotation(self):
        for value in ('invalid', None, 'nan', 'inf', {}, True, 10**400):
            for meta in (dict(tags={'rotate':value}),dict(side_data_list=[{'rotation':value}])):
                with self.subTest(value=value, source=list(meta)):
                    video = dict(width=96,height=64,**meta)
                    self.assertEqual(assemble.display_size(video), (96,64))
                    self.assertEqual(assemble.signature(video,None),
                                     assemble.signature(dict(width=96,height=64),None))

    def test_n04_blank_beat(self):
        data = plan()
        data['shots'][0]['timed_beats'][0]['action'] = ' \t\n　'
        self.assertIn('BEAT_NO_ACTION', [e['code'] for e in validate_shotlist.validate(data)[0]])

    def test_n05_control_characters(self):
        with tempfile.TemporaryDirectory() as td:
            for n in [10, *range(32), *range(127,160)]:
                with self.assertRaises(ValueError):
                    init_project.init_project('bad'+chr(n)+'name',td)
            self.assertEqual(list(Path(td).iterdir()), [])
            self.assertTrue(init_project.init_project('電影 01',td)[2])
