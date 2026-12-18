"""Regression and actual local media integration tests; no paid/API calls."""
import array
from concurrent.futures import ThreadPoolExecutor
import copy
import json
import math
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT/'scripts'))
import assemble
import init_project
import qc_score
import validate_shotlist
from schema_check import shotlist_issues


def load(path):
    return json.loads((ROOT/path).read_text(encoding='utf-8'))


def full():
    return {'shots':[{'shot_id':'s01','scores':{d:5 for d in qc_score.DIMENSIONS}}]}


class TestQCRegression(unittest.TestCase):
    def test_only_aesthetics_fails(self):
        d=full(); d['shots'][0]['scores']={'aesthetic_quality':5}
        self.assertEqual(qc_score.evaluate(d)[1],['s01'])

    def test_empty_and_invalid_structure(self):
        for d in ({'shots':[]}, {}, None, {'shots':[None]}, {'shots':[{'shot_id':'s01','scores':None}]}, {'shots':full()['shots']*2}):
            with self.subTest(d=d), self.assertRaises(ValueError): qc_score.evaluate(d)

    def test_bad_numeric_scores(self):
        for x in (True,False,float('nan'),float('inf'),-1,6,'5',{},[] ):
            d=full(); d['shots'][0]['scores']['aesthetic_quality']=x
            with self.subTest(x=x): self.assertEqual(qc_score.evaluate(d)[1],['s01'])

    def test_hard_fail_cannot_be_na(self):
        d=full(); s=d['shots'][0]; s['scores']['space_fusion_free']=None
        s['na_reasons']={'space_fusion_free':'skip'}
        self.assertEqual(qc_score.evaluate(d)[1],['s01'])

    def test_na_requires_reason_and_context(self):
        d=full(); s=d['shots'][0]; s['scores']['dialogue_verbatim']=None
        self.assertEqual(qc_score.evaluate(d)[1],['s01'])
        s['context']={'has_dialogue':False}; s['na_reasons']={'dialogue_verbatim':'No spoken lines in plan'}
        self.assertEqual(qc_score.evaluate(d)[1],[])
        s['na_reasons']['dialogue_verbatim']='  '
        self.assertEqual(qc_score.evaluate(d)[1],['s01'])

    def test_plan_disallows_fake_na_and_missing_shots(self):
        d=full(); s=d['shots'][0]; s['scores']['dialogue_verbatim']=None
        s['context']={'has_dialogue':False}; s['na_reasons']={'dialogue_verbatim':'claimed silent'}
        plan={'shots':[{'shot_id':'s01','dialogue':'hello'}]}
        self.assertEqual(qc_score.evaluate(d,plan)[1],['s01'])
        plan['shots'].append({'shot_id':'s02'})
        with self.assertRaises(ValueError): qc_score.evaluate(d,plan)

    def test_explicit_silent_plan(self):
        plan={'shots':[{'shot_id':'s01','sound_design':{k:'none' for k in ('speech','effects','ambience','music')}}]}
        d=qc_score.template(plan); s=d['shots'][0]; s['scores']={k:5 for k in qc_score.DIMENSIONS}
        for k in ('dialogue_verbatim','audio_sync'):
            s['scores'][k]=None; s['na_reasons'][k]='silent shot in plan'
        self.assertEqual(qc_score.evaluate(d,plan)[1],[])
        plan['shots'][0]['sound_design']['effects']='footsteps'
        self.assertEqual(qc_score.evaluate(d,plan)[1],['s01'])

    def test_cli_rejects_empty(self):
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'bad.json'; p.write_text('{"shots": []}', encoding='utf-8')
            r=subprocess.run([sys.executable,str(ROOT/'scripts/qc_score.py'),str(p)],capture_output=True)
            self.assertNotEqual(r.returncode,0)
            self.assertNotIn(b'Traceback',r.stderr)


class TestStructure(unittest.TestCase):
    def test_schema_and_malformed_input(self):
        valid=load('tests/fixtures/shotlist.extended.valid.json')
        self.assertEqual(shotlist_issues(valid),[])
        for key,value in [('duration_s',True),('duration_s',float('nan')),('estimated_cost',-1),('timed_beats',[None]),('asset_refs',[{}]),('sound_design',[]),('shot_id',[])]:
            d=copy.deepcopy(valid); d['shots'][0][key]=value
            with self.subTest(key=key,value=value):
                self.assertTrue(shotlist_issues(d)); self.assertTrue(validate_shotlist.validate(d)[0])
        for d in ({'shots':[]},{'shots':[None]},{'project':None,'shots':valid['shots']}):
            self.assertTrue(validate_shotlist.validate(d)[0])

    def test_unregistered_assets_even_empty_registry(self):
        d=load('tests/fixtures/shotlist.extended.valid.json'); d['asset_registry']=[]
        self.assertIn('REF_UNBOUND',{e['code'] for e in validate_shotlist.validate(d)[0]})

    def test_budget_requires_cost(self):
        d=load('tests/fixtures/shotlist.extended.valid.json'); del d['shots'][0]['estimated_cost']
        self.assertIn('COST_UNSPECIFIED',{e['code'] for e in validate_shotlist.validate(d)[0]})

    def test_project_path_and_stage(self):
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(ValueError): init_project.init_project('../escape',td)
        self.assertEqual(len(init_project.STAGES),11)
        self.assertEqual(load('schemas/project-state.schema.json')['properties']['stage_index']['maximum'],10)

    def test_manifest_validation(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td).resolve()
            for d in ({'clips':[]},{'clips':['../x.mp4']},{'clips':['https://a/a.mp4']},{'clips':['x.mp4'],'output':'x.mp4'},{'clips':['x.mp4'],'audio_tracks':[{'path':'a.wav','role':'music','gain':True}]},{'clips':['x.mp4'],'audio_tracks':[{'path':'a.wav','role':'music','start_s':-1}]}):
                with self.subTest(d=d),self.assertRaises(ValueError): assemble.parse_manifest(d,base)


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'FFmpeg and ffprobe required')
class TestMedia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(); cls.base=Path(cls.tmp.name).resolve()
        for name,size,hz in [("shot '一'.mp4",'96x64',440),('b.mp4','96x64',660),('silent.mp4','64x96',None)]:
            cmd=assemble.ff()+['-f','lavfi','-i',f'color=c=blue:s={size}:r=25:d=1.2']
            if hz: cmd+=['-f','lavfi','-i',f'sine=frequency={hz}:sample_rate=48000:duration=1.2','-c:a','aac','-ac','2']
            assemble.run(cmd+['-c:v','libx264','-threads','2','-pix_fmt','yuv420p',cls.base/name])
        for i,hz in enumerate((880,1100,1320,1540)):
            assemble.run(assemble.ff()+['-f','lavfi','-i',f'sine=frequency={hz}:sample_rate=48000:duration=0.6',cls.base/f't{i}.wav'])

    @classmethod
    def tearDownClass(cls): cls.tmp.cleanup()

    def make(self,data,reencode=False,overwrite=False):
        return assemble.assemble(*assemble.parse_manifest(data,self.base),reencode,overwrite)

    def verify(self,p,dur=2.4):
        v,a,f=assemble.probe(p); self.assertIsNotNone(v); self.assertIsNotNone(a)
        self.assertAlmostEqual(assemble.duration(v,f),dur,delta=.16)
        self.assertEqual(list(self.base.glob('.onyx-discframe-*')),[])

    def amplitude(self,p,hz,start,end):
        cmd=assemble.ff()+['-ss',str(start)]+assemble.source(p)+['-t',str(end-start),'-vn','-ac','1','-ar','48000','-f','s16le','-']
        raw=subprocess.check_output([str(x) for x in cmd]); pcm=array.array('h'); pcm.frombytes(raw)
        if sys.byteorder!='little': pcm.byteswap()
        return 2*abs(sum(x*complex(math.cos(2*math.pi*hz*i/48000),math.sin(2*math.pi*hz*i/48000)) for i,x in enumerate(pcm)))/max(1,len(pcm))

    def test_four_stems_and_original_short_audio_preserve_video(self):
        tracks=[{'path':f't{i}.wav','role':role,'gain':.7,'start_s':.25} for i,role in enumerate(assemble.GAINS)]
        p=self.make({'clips':["shot '一'.mp4",'b.mp4'],'output':'mixed.mp4','audio_tracks':tracks})
        self.verify(p)
        for hz in (440,880,1100,1320,1540):
            self.assertGreater(self.amplitude(p,hz,.35,.65),200,hz)
        self.assertGreater(self.amplitude(p,660,1.6,2),500)
        self.assertLess(self.amplitude(p,880,1.6,2),100)

    def test_legacy_bed_and_no_overwrite(self):
        d={'clips':["shot '一'.mp4",'b.mp4'],'output':'legacy.mp4','audio_bed':'t0.wav'}
        p=self.make(d); self.verify(p)
        self.assertGreater(self.amplitude(p,440,.2,.5),500)
        self.assertGreater(self.amplitude(p,880,.2,.5),100)
        before=p.read_bytes()
        with self.assertRaises(FileExistsError): self.make(d)
        self.assertEqual(before,p.read_bytes())
        self.make(d,overwrite=True); self.verify(p)

    def test_mixed_resolution_and_silent_clip(self):
        d={'clips':["shot '一'.mp4",'silent.mp4'],'output':'normalized.mp4'}
        with self.assertRaises(ValueError): self.make(d)
        p=self.make(d,reencode=True); self.verify(p)
        self.assertLess(self.amplitude(p,440,1.6,2),100)
        v,_,_=assemble.probe(p); self.assertEqual((v['width'],v['height']),(96,64))

    def test_silent_clip_with_external_dialogue(self):
        p=self.make({'clips':['silent.mp4'],'output':'speech.mp4','audio_tracks':[{'path':'t0.wav','role':'dialogue','start_s':.2}]})
        self.verify(p,1.2); self.assertGreater(self.amplitude(p,880,.3,.6),500)

    def test_parallel_jobs(self):
        def job(i): return self.make({'clips':['b.mp4','b.mp4'],'output':f'parallel{i}.mp4'})
        with ThreadPoolExecutor(max_workers=2) as pool: paths=list(pool.map(job,range(2)))
        for p in paths: self.verify(p)

    def test_failed_mix_keeps_previous_and_cleans(self):
        d={'clips':['b.mp4'],'output':'keep.mp4'}; p=self.make(d); before=p.read_bytes()
        d['audio_tracks']=[{'path':'t0.wav','role':'music','start_s':4}]
        with self.assertRaises(ValueError): self.make(d,overwrite=True)
        self.assertEqual(before,p.read_bytes()); self.assertEqual(list(self.base.glob('.onyx-discframe-*')),[])

if __name__=='__main__': unittest.main()
