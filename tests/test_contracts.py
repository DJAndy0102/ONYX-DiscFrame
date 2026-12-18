"""V1 contract and media regressions. Standard library only."""
import json
import os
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
import qc_score as qc
import schema_check
import validate_shotlist as validator


def example():
    return json.loads((ROOT / 'assets/templates/shotlist.example.json').read_text(encoding='utf-8'))


def codes(data):
    return [e['code'] for e in validator.validate(data)[0]]


class Validation(unittest.TestCase):
    def test_vendor_tags(self):
        data = example()
        data['shots'][0]['prompt'] = '@Image99 @Video99 @Audio99 [missing] [char_lead_face]'
        self.assertEqual(codes(data).count('REF_UNBOUND'), 4)
        data['asset_registry'][0]['vendor_tag'] = '@Image99'
        self.assertEqual(codes(data).count('REF_UNBOUND'), 3)

    def test_structure_and_semantics_together(self):
        data = example()
        data['shots'][0].update(action=['a','b'], camera_move=['x','y'], prompt='@Audio9')
        data['shots'][1]['visible_objects'] = [{}]
        data['shots'][-1]['duration_s'] = 12
        self.assertTrue({'BAD_STRUCTURE','MULTI_ACTION','MULTI_MOVE','REF_UNBOUND',
                         'DURATION'} <= set(codes(data)))

    def test_blank_fields(self):
        for field in ('shot_id','action','camera_move','space'):
            data = example()
            data['shots'][0][field] = ' \t '
            self.assertIn('MISSING_FIELD', codes(data))
            if field == 'shot_id':
                with self.assertRaises(ValueError):
                    qc.template(data)

    def test_reset_changes_baseline(self):
        data = example()
        shots = data['shots'] = data['shots'][:3]
        shots[1].update(axis_reset=True, entry_side='right', exit_side='left')
        shots[2]['entry_side'] = 'right'  # Reset shot exits left on the new axis.
        for shot in shots[1:]:
            shot.update(axis_side='north', screen_direction='right_to_left')
        self.assertEqual(codes(data), [])
        shots[1]['screen_direction'] = 'static'
        self.assertEqual(codes(data), [])
        shots[1]['screen_direction'] = 'right_to_left'
        shots[2].update(axis_side='south', screen_direction='left_to_right')
        self.assertTrue({'DIRECTION_FLIP','AXIS_CROSS'} <= set(codes(data)))

    def test_end_anchor(self):
        data = example()
        data['asset_registry'][0]['asset_id'] = 'bad_id\n'
        self.assertIn('BAD_STRUCTURE', codes(data))
        self.assertTrue(list(schema_check.issues('bad_id\n', {'pattern': '^[a-z_]+$'})))

    def test_real_prompts_and_beats(self):
        data = example()
        self.assertEqual(len(data['shots']), 9)
        for shot in data['shots']:
            prompt = shot['prompt']
            for ref in shot['asset_refs']:
                self.assertIn(f'[{ref}]', prompt)
            if shot.get('dialogue'):
                self.assertEqual(prompt.count(shot['dialogue']), 1)
            beats = shot['timed_beats']
            self.assertEqual(len(set(b['action'] for b in beats)), len(beats))
            start = 0
            for beat in beats:
                self.assertEqual(beat['start_s'], start)
                self.assertNotRegex(beat['action'], r'\((first half|resolve)\)')
                self.assertIn(beat['action'], prompt)
                start = beat['end_s']
            self.assertEqual(start, shot['duration_s'])


class Quality(unittest.TestCase):
    def setUp(self):
        self.plan = {'shots':[{'shot_id':'s', 'dialogue':'  ',
                               'sound_design':dict.fromkeys(('speech','ambience','music','effects'),'none')}]}
        self.sheet = qc.template(self.plan)
        self.row = self.sheet['shots'][0]
        self.scores = self.row['scores']
        self.scores.update(dict.fromkeys(qc.DIMENSIONS, 5))

    def test_silence_requires_na_even_without_context(self):
        self.assertEqual(self.row.pop('context'), {'has_dialogue':False,'has_audio':False})
        result, failed = qc.evaluate(self.sheet, self.plan)
        self.assertEqual(failed, ['s'])
        self.assertEqual(len(result[0]['problems']), 2)

    def test_cli_rejects_inflated_silent_scores(self):
        with tempfile.TemporaryDirectory() as td:
            scores, plan = Path(td)/'scores.json', Path(td)/'plan.json'
            plan.write_text(json.dumps(self.plan), encoding='utf-8')
            scores.write_text(json.dumps(self.sheet), encoding='utf-8')
            cmd = [sys.executable, ROOT/'scripts/qc_score.py', scores, '--shotlist', plan]
            result = subprocess.run(cmd, capture_output=True, text=True)
            self.assertEqual(result.returncode, 1)
            for dim in qc.NA_CONTEXT:
                self.assertIn(dim, result.stdout)
                self.scores[dim] = None
                self.row['na_reasons'][dim] = 'intentional silence'
            scores.write_text(json.dumps(self.sheet), encoding='utf-8')
            self.assertEqual(subprocess.run(cmd, capture_output=True).returncode, 0)

    def test_dialogue_blank_with_effects(self):
        self.plan['shots'][0]['sound_design']['effects'] = 'bell'
        self.row['context']['has_audio'] = True
        self.assertTrue(qc.evaluate(self.sheet, self.plan)[1])
        self.scores['dialogue_verbatim'] = None
        self.row['na_reasons']['dialogue_verbatim'] = 'bell only'
        self.assertFalse(qc.evaluate(self.sheet, self.plan)[1])

    def test_weighted_only_failure(self):
        for silent in (False, True):
            self.row['context'] = dict.fromkeys(qc.NA_CONTEXT.values(), not silent)
            for dim, (_, minimum) in qc.DIMENSIONS.items():
                self.scores[dim] = minimum
                if silent and dim in qc.NA_CONTEXT:
                    self.scores[dim] = None
                    self.row['na_reasons'][dim] = 'silent'
            result, failed = qc.evaluate(self.sheet)
            self.assertEqual(failed, ['s'])
            self.assertEqual(len(result[0]['problems']), 1)
            self.assertIn('weighted mean', result[0]['problems'][0])
            self.assertEqual(result[0]['weighted_mean'], round(57/14 if silent else 71/17, 2))

    def test_threshold_inclusive(self):
        self.scores.update(identity_consistency=4, prompt_adherence=4,
                           aesthetic_quality=3, motion_smoothness=3.5)
        self.row['context'] = {}
        self.assertFalse(qc.evaluate(self.sheet)[1])
        self.scores['motion_smoothness'] = 3.49
        self.assertTrue(qc.evaluate(self.sheet)[1])

    @unittest.skipUnless(os.name == 'posix', 'POSIX mode')
    def test_executable(self):
        self.assertTrue(os.access(ROOT/'scripts/qc_score.py', os.X_OK))


class Projects(unittest.TestCase):
    def test_state_errors(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/'demo/state.json'
            path.parent.mkdir()
            for state in ({'stage':'parse'}, {'stage_index':0}, [], {'stage_index':True,'stage':'parse'}):
                path.write_text(json.dumps(state), encoding='utf-8')
                p = subprocess.run([sys.executable, ROOT/'scripts/init_project.py','--out',td,'--name','demo'],
                                   capture_output=True, text=True)
                self.assertEqual(p.returncode, 2)
                self.assertNotIn('Traceback', p.stderr)
                self.assertEqual(json.loads(path.read_text(encoding='utf-8')), state)

    def test_skeleton_and_resume(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(init_project.init_project('demo', td)[0])
            self.assertTrue((root/'assets').is_dir())
            for file, schema in [('ledger','continuity-ledger'),('asset-registry','asset-registry')]:
                spec = json.loads((ROOT/f'schemas/{schema}.schema.json').read_text(encoding='utf-8'))
                self.assertFalse(list(schema_check.issues(json.loads((root/f'{file}.json').read_text(encoding='utf-8')), spec)))
            (root/'ledger.json').write_text('{"story":{"day":3}}', encoding='utf-8')
            (root/'asset-registry.json').unlink()
            init_project.init_project('demo', td)
            self.assertEqual((root/'ledger.json').read_text(encoding='utf-8'), '{"story":{"day":3}}')
            self.assertTrue((root/'asset-registry.json').exists())


class Media(unittest.TestCase):
    def test_rate_fallback(self):
        for rate in ('0/0','0/1',None,'N/A','121'):
            self.assertEqual(str(assemble.frame_rate(dict(avg_frame_rate=rate, r_frame_rate='30000/1001'))), '30000/1001')
        self.assertEqual(assemble.frame_rate(dict(avg_frame_rate='0/0', r_frame_rate='0/0')), 30)

    @unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'requires ffmpeg')
    def test_rotation_duration_and_cleanup(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            clip, rotated = root/'clip.mp4', root/'portrait.mp4'
            assemble.run(assemble.ff()+['-f','lavfi','-i','color=red:s=96x64:d=1.6:r=25',
                         '-f','lavfi','-i','sine=duration=0.3','-c:v','libx264','-threads','2','-c:a','aac',clip])
            help_text = subprocess.check_output(['ffmpeg','-hide_banner','-h','full'], text=True)
            cmd = assemble.ff()
            if '-display_rotation' in help_text:
                cmd += ['-display_rotation:v:0','90'] + assemble.source(clip)
            else:
                cmd += assemble.source(clip) + ['-metadata:s:v:0','rotate=90']
            assemble.run(cmd + ['-c','copy',rotated])
            self.assertEqual(assemble.display_size(assemble.probe(rotated)[0]), (64,96))
            out = root/'new/nested/final.mp4'
            with self.assertRaisesRegex(RuntimeError, 'duration mismatch'):
                assemble.assemble([clip], out, [], 1)
            self.assertFalse((root/'new').exists())
            assemble.assemble([rotated], out, [], 1, reencode=True)
            v,a,_ = assemble.probe(out)
            self.assertEqual((v['width'],v['height']), (64,96))
            self.assertEqual(assemble.display_size(v), (64,96))
            self.assertAlmostEqual(float(a['duration']),float(v['duration']),delta=.1)
            before = out.read_bytes()
            with self.assertRaisesRegex(RuntimeError, 'duration mismatch'):
                assemble.assemble([clip], out, [], 1, overwrite=True)
            self.assertEqual(out.read_bytes(), before)
