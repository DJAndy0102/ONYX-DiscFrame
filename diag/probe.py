"""Temporary Windows diagnosis. Reads old versions from git history; changes nothing."""
import collections, io, os, pathlib, shutil, subprocess, sys, tempfile, threading, time, contextlib
ROOT=pathlib.Path.cwd(); OLD='c8e20c1'
print('PY',sys.version.split()[0],sys.platform,flush=True)
wt=pathlib.Path(tempfile.mkdtemp()).resolve()/'old'
subprocess.run(['git','worktree','add','-q',str(wt),OLD],check=True)
t=(wt/'assets/workflows/blender_shot_template.py'); raw=t.read_bytes()
print('A template on disk: CRLF',raw.count(b'\r\n'),'LF total',raw.count(b'\n'))
code=r'''
import sys,unittest,io
sys.path.insert(0,'tests'); sys.path.insert(0,'scripts')
from pathlib import Path
from core import shot_binding as sb
real=sb.is_same_text
def spy(a,b):
    r=real(a,b); x,y=a.read_bytes(),b.read_bytes()
    print('B compare',a.name,'samefile',a.samefile(b),'CRCRLF',x.count(b'\r\r\n'),'vs',y.count(b'\r\r\n'),'->',r,flush=True); return r
sb.is_same_text=spy
import test_v1_core_defects as T
s=unittest.defaultTestLoader.loadTestsFromName('BlenderFallbackTests.test_bundled_template_cannot_be_delivered_as_film',T)
r=unittest.TextTestRunner(stream=sys.stdout).run(s)
b=Path('assets/workflows/blender_shot_template.py').resolve(); 
import tempfile
d=Path(tempfile.mkdtemp())
raw=b.read_bytes(); lf=raw.replace(b'\r',b'')
print('B path forms: slash',real(Path(str(b).replace(chr(92),'/')),b),'upper',real(Path(str(b).upper()),b),'relative',real(Path('assets/workflows/../workflows/blender_shot_template.py'),b))
for n,data in (('same',raw),('lf',lf),('crlf',lf.replace(b'\n',b'\r\n')),('crcrlf',lf.replace(b'\n',b'\r\r\n'))):
    (d/n).write_bytes(data); print('B bytes',n,'-> old rule',real(d/n,b))
'''
p=subprocess.run([sys.executable,'-c',code],cwd=wt,capture_output=True,text=True)
print(p.stdout); print('B 10038 in this test alone:',(p.stdout+p.stderr).count('10038'))
for name,where in (('old order',wt),('new order',ROOT)):
    n=ok=0
    for i in range(8):
        q=subprocess.run([sys.executable,'-m','unittest','test_v1_core_defects.ReferenceBindingTests' if False else 'test_video_backends.VideoBackendAndMotionGateTests' if False else 'test_orchestrator_and_content_gate.V1EndToEndOrchestratorTests.test_amd_16gb_with_fp16_submits_prompt_and_not_blocked_by_gguf_preflight'],cwd=where/'tests',capture_output=True,text=True)
        n+=q.stderr.count('WinError 10038'); ok+=q.returncode==0
    print('C',name,'8 runs: passed',ok,'10038 lines',n,flush=True)
def load(where):
    src=(where/'scripts/core/paths.py').read_text(encoding='utf-8'); g={'__name__':'p'}; exec(src,g); return g['safe_rel_path']
base=pathlib.Path(tempfile.mkdtemp()).resolve(); d=base/'demo'/'preview'
stop=False
def churn():
    while not stop:
        with contextlib.suppress(OSError): d.mkdir(parents=True)
        with contextlib.suppress(OSError): d.rmdir(); d.parent.rmdir()
th=[threading.Thread(target=churn) for _ in range(2)]; [x.start() for x in th]
forms=collections.Counter(); end=time.time()+20
while time.time()<end:
    try: forms['prefix' if str(d.resolve()).startswith('\\\\?\\') else 'plain']+=1
    except OSError as e: forms['oserror %s'%e.winerror]+=1
print('D resolve() forms',dict(forms),flush=True)
for name,where in (('old',wt),('new',ROOT)):
    f=load(where); c=collections.Counter(); end=time.time()+20
    while time.time()<end:
        try: f(base,'demo/preview'); c['ok']+=1
        except ValueError as e: c[str(e)]+=1
        except OSError as e: c['oserror %s'%e.winerror]+=1
    print('D safe_rel_path',name,dict(c),flush=True)
stop=True
