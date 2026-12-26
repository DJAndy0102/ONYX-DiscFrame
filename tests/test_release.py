"""Integration contracts and fault injection, run with unittest discover."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path, PureWindowsPath
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
S=ROOT/'scripts'
sys.path.insert(0,str(S))
from core import atomic, paths
from core.paths import safe_rel_path
from core.policy import BudgetLedger
from core.validation import read_json,check,canonical_json_dumps
from adapters.registry import get_adapter,list_adapters
from adapters.base import ShotRequest,ShotResult,AdapterCapabilities,verify_result
from run_benchmark import score
import animatic
import assemble
import render_board

PLAN=ROOT/'assets/templates/shotlist.example.json'
SUITE=ROOT/'benchmarks/v1'
MEDIA=bool(shutil.which('ffmpeg') and shutil.which('ffprobe'))


class Release(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name).resolve()
        self.plan=read_json(PLAN)
        self.file=self.base/'plan.json'
        shutil.copyfile(PLAN,self.file)

    def invoke(self,script,*args,status=0):
        r=subprocess.run([sys.executable,S/(script+'.py'),*args],cwd=self.base,capture_output=True)
        self.assertEqual(r.returncode,status,(r.stdout[:300],r.stderr[:500]))
        self.assertNotIn(b'Traceback',r.stderr)
        return json.loads(r.stdout or r.stderr)

    def board(self,*args,status=0):
        return self.invoke('render_board','--shotlist','plan.json','--output','out.html',*args,status=status)

    def test_board_inert_payload(self):
        text='</script><svg onload=alert(1)>'
        self.plan['shots'][0].update(action=text,cut_reason=text,shot_id=text)
        self.file.write_text(json.dumps(self.plan), encoding='utf-8')
        result=self.board()
        check(result,'board-summary')
        out=self.base/'out.html'
        self.assertNotIn(text,out.read_text(encoding='utf8'))
        self.assertIn(b'\\u003c/script',out.read_bytes())
        self.assertNotIn(b'innerHTML',out.read_bytes())
        original=out.read_bytes()
        self.board(status=1)
        self.assertEqual(original,out.read_bytes())

    def test_historical_and_verified(self):
        before=ROOT/'assets/templates/before.example.json'
        shutil.copyfile(before,self.base/'old.json')
        r=self.invoke('validate_shotlist','old.json','--json',status=1)
        (self.base/'report.json').write_text(json.dumps(r), encoding='utf-8')
        self.assertFalse(self.board('--before-validation','report.json')['replay_before_verified'])
        self.assertTrue(self.board('--before-validation','report.json','--before-shotlist','old.json',
                                   '--overwrite')['replay_before_verified'])
        self.assertEqual(self.board('--validation','report.json',status=2)['error'],'STALE_VALIDATION')

    def test_invalid_inputs(self):
        for dst in ('../outside.html','C:/dir.html','other.txt'):
            self.invoke('render_board','--shotlist','plan.json','--output',dst,status=2)
        for text in ('{}','{"shots":[]}', '{"shots":1,"shots":2}', '{"shots":NaN}'):
            self.file.write_text(text, encoding='utf-8')
            self.board(status=2)

    def test_strict_warning(self):
        self.plan['project']['target_duration_s']=1000
        self.file.write_text(json.dumps(self.plan), encoding='utf-8')
        self.assertGreater(self.board('--strict',status=1)['warnings'],0)

    def test_bad_paths(self):
        for raw in ('../x','x\x7f','a:b','/x','..\\x','a/COM1.txt','x.','a\n'):
            with self.assertRaises(ValueError):
                safe_rel_path(self.base,raw)

    def test_one_spelling_for_an_extended_windows_path(self):
        ext, unc = '\\\\?\\', '\\\\?\\UNC\\'
        long = r'C:\w' + r'\folder' * 40
        for text, expected in ((r'C:\w\demo', r'C:\w\demo'), (ext+r'C:\w\demo', r'C:\w\demo'),
                               (unc+r'nas\w\demo', '\\\\'+r'nas\w\demo'),
                               # No ordinary spelling names the same file, so the prefix must stay.
                               (ext+r'C:\w\demo.', ext+r'C:\w\demo.'), (ext+r'C:\w\a \b', ext+r'C:\w\a \b'),
                               (ext+r'C:\w\NUL', ext+r'C:\w\NUL'), (ext+long, ext+long),
                               ('/srv/demo', '/srv/demo')):
            with self.subTest(text=text):
                self.assertEqual(paths._plain_form(text), expected)

    def test_folder_removed_during_the_check(self):
        """What Windows returns when another writer removes the folder while it is being resolved."""
        class Vanishing(PureWindowsPath):
            where = {}
            def resolve(self):
                seen = self.where.get(str(self), str(self))
                return Vanishing(seen.pop(0) if isinstance(seen, list) else seen)
            def is_symlink(self):
                return False
        ext = '\\\\?\\'
        inside, outside = r'C:\w\demo\preview', r'C:\elsewhere\preview'
        with patch.object(paths, 'Path', Vanishing):
            Vanishing.where = {inside: ext+inside}
            self.assertEqual(str(safe_rel_path(r'C:\w', 'demo/preview')), inside)
            self.assertEqual(str(safe_rel_path(inside, 'builds')), inside+r'\builds')
            self.assertEqual(paths.to_posix_rel(r'C:\w', inside), 'demo/preview')
            # A folder already in the NTFS deletion area is looked up again; the second answer is judged as usual.
            gone = ext+r'C:\$Extend\$Deleted\0011\preview'
            Vanishing.where = {inside: [gone, gone[4:], ext+inside]}
            self.assertEqual(str(safe_rel_path(r'C:\w', 'demo/preview')), inside)
            for answers in ([gone, outside], [gone]*99):
                with self.subTest(answers=answers[:2]), self.assertRaisesRegex(ValueError, 'PATH_ESCAPE'):
                    Vanishing.where = {inside: answers}
                    safe_rel_path(r'C:\w', 'demo/preview')
            for target in (outside, ext+outside, ext+r'D:\w\demo\preview', ext+r'C:\w2\preview', ext+r'UNC\nas\w\demo'):
                with self.subTest(target=target), self.assertRaisesRegex(ValueError, 'PATH_ESCAPE'):
                    Vanishing.where = {inside: target}
                    safe_rel_path(r'C:\w', 'demo/preview')

    def test_symlink(self):
        try:
            (self.base/'link').symlink_to(self.base.parent,target_is_directory=True)
        except OSError:
            self.skipTest('symlinks unavailable')
        with self.assertRaises(ValueError):
            safe_rel_path(self.base,'link/escape.txt')

    def test_atomic_failure(self):
        with patch('os.link',side_effect=OSError('unsupported')):
            with self.assertRaises(atomic.AtomicCommitUnsupportedError):
                atomic.publish(self.base/'new/file',b'hello')
        self.assertFalse((self.base/'new').exists())

    def test_single_winner(self):
        target=self.base/'file'
        def job(i):
            try:
                atomic.publish(target,bytes([i])*2000)
                return i
            except FileExistsError:
                return None
        with ThreadPoolExecutor(4) as pool:
            wins=[i for i in pool.map(job,range(12)) if i is not None]
        self.assertEqual(len(wins),1)
        self.assertEqual(target.read_bytes(),bytes(wins)*2000)

    def test_bundle_rollback_and_switch(self):
        def commit(label,overwrite):
            with atomic.staging_dir(self.base) as tmp:
                item=tmp/'test'
                item.write_bytes(label)
                return atomic.commit_bundle_dir(tmp,self.base,[item],{},overwrite=overwrite)
        old=commit(b'old',False)
        with self.assertRaises(FileExistsError):
            commit(b'other',False)
        with patch('core.atomic.publish',side_effect=OSError('fault')):
            with self.assertRaises(OSError):
                commit(b'bad',True)
        self.assertEqual(read_json(self.base/'manifest.json'),old)
        self.assertEqual(len(list((self.base/'builds').iterdir())),1)
        new=commit(b'new',True)
        self.assertNotEqual(new['build_id'],old['build_id'])
        self.assertEqual((self.base/old['artifacts'][0]['path']).read_bytes(),b'old')

    def test_freeze(self):
        obj={'a':({'b':[1]},)}
        r=ShotResult(True,'s','a',provenance=obj)
        obj['a'][0]['b'].append(2)
        with self.assertRaises(TypeError):
            r.provenance['a'][0]['b']=1
        with self.assertRaises(AttributeError):
            r.provenance['a'][0]['b'].append(2)
        self.assertEqual(r.to_dict()['provenance']['a'][0]['b'],[1])
        check(r.to_dict(),'shot-result')

    def test_budget_lock(self):
        ledger=BudgetLedger(5)
        def reserve(_):
            try:
                return ledger.reserve(4)
            except ValueError:
                return None
        with ThreadPoolExecutor(5) as pool:
            wins=list(filter(None,pool.map(reserve,range(20))))
        self.assertEqual(len(wins),1)
        ledger.settle(wins[0],3)
        self.assertEqual(ledger.available,2)
        for bad in (None,-1,float('inf'),float('nan'),True):
            with self.assertRaises(ValueError):
                ledger.reserve(bad)

    def test_policy(self):
        self.assertEqual(list_adapters(),('animatic',))
        adapter=get_adapter('animatic',base_dir=self.base)
        req=ShotRequest('s','',2,'16:9',Path('out.mp4'),budget_remaining=1)
        with patch.object(adapter,'estimate_cost',return_value=None):
            self.assertEqual(adapter.generate(req).error_code,'COST_UNKNOWN')
        with patch.object(adapter,'estimate_cost',return_value=2):
            self.assertEqual(adapter.generate(req).error_code,'BUDGET_GATE_BLOCKED')
        with patch.object(adapter,'capabilities',return_value=AdapterCapabilities('x','video',False,True,True,10,('16:9',))):
            self.assertEqual(adapter.generate(req).error_code,'NETWORK_NOT_AUTHORIZED')
        with self.assertRaises(ValueError):
            verify_result(ShotResult(True,'s','a',output_path=Path('../bad.mp4')),self.base)

    def test_benchmark(self):
        r=self.invoke('run_benchmark','--suite',SUITE/'suite.json','--self-test')
        check(r,'benchmark-report')
        self.assertTrue(r['self_test_passed'])
        self.assertFalse(r['semantic_truth_verified'])
        r=self.invoke('run_benchmark','--suite',SUITE/'suite.json','--submissions','traps',status=1)
        self.assertEqual(r['cases_passed'],0)
        self.assertFalse(r['artistic_quality_scored'])

    def test_ledger_tampering(self):
        case=read_json(SUITE/'suite.json')['cases'][4]
        plan=read_json(SUITE/'reference/b05_causal_order.json')
        plan['shots'][1]['ledger_delta']={}
        self.assertIn('STATE_MISMATCH',score(case,plan)['causal_violations'])

    def test_resource_caps(self):
        for args in [('--fps','31'),('--width','1920','--height','1920'),('--width','153'),('--fps','0')]:
            self.invoke('animatic','--shotlist','plan.json','--output','a.mp4',*args,status=2)
        with self.assertRaises(ValueError):
            animatic.timing([dict(duration_s=601)],12)

    @unittest.skipUnless(MEDIA,'requires ffmpeg')
    def test_dry(self):
        r=self.invoke('animatic','--shotlist','plan.json','--out-dir','a','--dry-run')
        self.assertEqual(r['resolution'],'360x640')
        self.assertFalse((self.base/'a').exists())

    @unittest.skipUnless(MEDIA,'requires ffmpeg')
    def test_adapter_media(self):
        req=ShotRequest("':%[];\n", 'sample', 2,'16:9',Path('x.mp4'),dialogue='測試')
        result=get_adapter('animatic',base_dir=self.base).generate(req)
        self.assertTrue(result.ok,result)
        self.assertEqual(verify_result(result,self.base).cost_usd,0)
        self.assertIn('測試',(self.base/'x.srt').read_text(encoding='utf8'))

    @unittest.skipUnless(MEDIA,'requires ffmpeg')
    def test_no_drawtext(self):
        caps=animatic.capabilities()
        caps['drawtext']=False
        with patch.object(animatic,'capabilities',return_value=caps):
            r=animatic.render(self.plan['shots'][:1],self.base/'bundle',bundle=True,audio='silent')
        check(r,'bundle')
        self.assertTrue(r['degraded'])
        self.assertEqual(len(r['artifacts']),2)
        v,a,_=assemble.probe(self.base/'bundle'/r['artifacts'][0]['path'])
        self.assertAlmostEqual(float(a['duration']),float(v['duration']),delta=.25)

    def test_windows_filename_parity(self):
        for char in '<>"|?*':
            with self.subTest(char=char), self.assertRaisesRegex(ValueError,'PATH_ESCAPE'):
                safe_rel_path(self.base,'a'+char+'b.txt')

    def test_signal_and_adapter_message(self):
        failure=subprocess.CompletedProcess(['ffmpeg'],-11,'','')
        with patch('animatic.subprocess.run',return_value=failure):
            with self.assertRaisesRegex(RuntimeError,'rc=-11'):
                animatic.command(['ffmpeg'])
        adapter=get_adapter('animatic',base_dir=self.base)
        with patch.object(adapter,'_render',side_effect=RuntimeError('FFMPEG_FAILED: rc=-11 private')):
            result=adapter.generate(ShotRequest('s','',2,'16:9',Path('a.mp4')))
        check(result.to_dict(),'shot-result')
        self.assertFalse(result.ok)
        self.assertIn('rc=-11',result.error_message)
        self.assertNotIn('private',result.error_message)

    def test_srt_preflight(self):
        (self.base/'file.srt').write_bytes(b'preserve')
        for extra in [('--srt','sub/file.srt'),('--srt','file.srt','--overwrite')]:
            for flags in [(),('--dry-run',)]:
                result=self.invoke('animatic','--shotlist','plan.json','--output','file.mp4',
                                   *extra,*flags,status=2)
                self.assertEqual(result['error'],'BAD_PARAMS')
        self.assertFalse((self.base/'file.mp4').exists())
        self.assertEqual((self.base/'file.srt').read_bytes(),b'preserve')

    def test_packaged_suite_from_other_directory(self):
        result=self.invoke('run_benchmark','--self-test')
        self.assertTrue(result['self_test_passed'])
        self.invoke('run_benchmark','--base-dir',self.base,'--self-test','--output','r.json')
        self.assertEqual(read_json(self.base/'r.json'),result)

    def test_demo_child_failure_json(self):
        existing=self.base/'demo/board.html'
        existing.parent.mkdir()
        existing.write_bytes(b'keep')
        r=subprocess.run([sys.executable,S/'demo.py','--base-dir',self.base,'--json'],
                         cwd=self.base,capture_output=True)
        self.assertEqual(r.returncode,1)
        self.assertEqual(r.stdout,b'')
        self.assertEqual(json.loads(r.stderr)['error'],'OUTPUT_EXISTS')
        self.assertEqual(existing.read_bytes(),b'keep')
        self.assertEqual(list(existing.parent.iterdir()),[existing])

    @unittest.skipUnless(MEDIA,'requires ffmpeg')
    def test_demo_external_base_and_visible_actor(self):
        info=self.invoke('demo','--base-dir',self.base,'--out-dir','preview','--json')
        self.assertTrue((self.base/info['board']).is_file())
        check(read_json(self.base/'preview/preview/manifest.json'),'bundle')
        movie=self.base/info['movie']
        self.assertTrue(movie.with_suffix('.srt').is_file())
        raw=subprocess.check_output(assemble.ff()+['-ss','3']+assemble.source(movie)+
                                    ['-frames:v','1','-pix_fmt','rgb24','-f','rawvideo','-'])
        for x,y,color in [(180,372,(254,193,138)),(180,400,(135,222,199)),(164,366,(86,102,121))]:
            offset=3*(y*360+x)
            pixel=raw[offset:offset+3]
            self.assertEqual(len(pixel),3)
            self.assertLess(max(abs(a-b) for a,b in zip(pixel,color)),35,(x,y,pixel))
