import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
S = ROOT/'scripts'
MEDIA = shutil.which('ffmpeg') and shutil.which('ffprobe')


class Director(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.plan = json.loads((ROOT/'assets/templates/shotlist.example.json').read_bytes())

    def call(self,*args,status=0,offline=False):
        (self.base/'s.json').write_text(json.dumps(self.plan),encoding='utf-8')
        r = subprocess.run([sys.executable,S/'director.py','--shotlist','s.json',*args],
            cwd=self.base, capture_output=True, env=dict(os.environ,PATH='') if offline else None)
        self.assertEqual(r.returncode,status,r.stderr)
        return json.loads(r.stdout or r.stderr)

    def test_no_providers_inferred(self):
        result = self.call()
        self.assertEqual({s['route'] for s in result['shots']},{'plan_only'})
        self.assertFalse(result['spend_authorized'])

    def test_low_cpu_preserves_direction(self):
        sys.path.insert(0,str(S))
        import director
        routes = [director.route(self.plan,{'image'},None,0,[],
                                 dict(cpus=n,physical_mib=16000)) for n in (2,8)]
        self.assertEqual([r['preview_fps'] for r in routes],[12,15])
        self.assertEqual(routes[0]['shots'],routes[1]['shots'])

    def test_no_ffmpeg(self):
        r = self.call('--preview','sample',offline=True)
        self.assertEqual(list(r['files']),['board.html'])
        self.assertTrue((self.base/r['files']['board.html']).is_file())
        self.assertTrue(r['preview']['degraded'])
        self.call('--preview','sample',offline=True,status=1)

    def test_precision_retake(self):
        r = self.call('--retake','s05','--available','local-video')
        self.assertEqual(r['review_neighbors'],['s04','s06'])
        self.assertEqual([s['shot_id'] for s in r['shots'] if s['route']!='preserve'],['s05'])
        self.call('--retake','absent',status=2)

    def test_budget_and_priority(self):
        r = self.call('--available','quoted-video','--remaining','1','--available','image')
        self.assertEqual([s['shot_id'] for s in r['shots'] if s['route']=='request_video_approval'],['s08'])
        self.assertEqual(r['remaining_estimate'],'0')
        self.assertEqual(r['shots'][0]['blocked'],'BUDGET_GATE_BLOCKED')

    def test_unknown_quote(self):
        del self.plan['project']['budget_ceiling']
        del self.plan['shots'][0]['estimated_cost']
        r = self.call('--available','quoted-video','--remaining','100','--video-seconds','0')
        self.assertEqual(r['shots'][0]['blocked'],'COST_UNKNOWN')
        self.assertEqual(r['shots'][1]['blocked'],'VIDEO_SECONDS_LIMIT')

    def test_intent_override(self):
        self.plan['shots'][0]['production_intent']='graphic'
        self.assertEqual(self.call('--available','graphics')['shots'][0]['route'],'graphics')
        self.plan['shots'][0]['production_intent']='bad'
        self.call(status=2)

    def test_reject_bad_parameters(self):
        for value in ('-1','NaN','inf','bad'):
            self.call('--remaining',value,status=2)
        self.call('--preview','../oops',status=2)
        self.call('--preview','s.json',status=2)
        self.call('--from-edit','a.json',status=2)

    def test_reject_wrong_order(self):
        (self.base/'edit.json').write_bytes(b'{"shot_ids":[]}')
        self.call('--from-edit','edit.json','--replace','s01','clip.mp4','--output','out.mp4',status=2)

    @unittest.skipUnless(MEDIA,'requires ffmpeg')
    def test_preview_and_real_replacement(self):
        self.plan['shots']=self.plan['shots'][:2]
        r = self.call('--preview','review')
        self.assertEqual(r['shotlist_sha256'],r['preview']['shotlist_sha256'])
        self.assertEqual(len(r['files']),3)
        for name,color in zip(('a','b','c'),('red','green','blue')):
            subprocess.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',
                            'color='+color+':s=48x64:r=12:d=6','-c:v','libx264',
                            self.base/(name+'.mp4')],check=True)
        edit = dict(shot_ids=['s01','s02'],clips=['a.mp4','b.mp4'],output='old.mp4')
        (self.base/'edit.json').write_text(json.dumps(edit),encoding='utf-8')
        args = ('--from-edit','edit.json','--replace','s02','c.mp4','--output')
        self.call(*args,'old.mp4',status=1)
        self.call(*args,'../escape.mp4',status=2)
        r = self.call(*args,'new.mp4')
        self.assertEqual(r['edit']['clips'],['a.mp4','c.mp4'])
        for t,channel in [('1',0),('8',2)]:
            rgb = subprocess.check_output(['ffmpeg','-nostdin','-v','error','-ss',t,'-i',
                self.base/'new.mp4','-frames:v','1','-f','rawvideo','-pix_fmt','rgb24','-'])
            self.assertGreater(rgb[channel],240)
        self.call(*args,'new.mp4',status=1)
