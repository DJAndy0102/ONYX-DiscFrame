"""Temporary Windows diagnosis of test_six_first; not for main."""
import collections, contextlib, json, os, pathlib, re, subprocess, sys, tempfile, threading, time, traceback
ROOT=pathlib.Path.cwd(); print('PY',sys.version.split()[0],flush=True)
wt=pathlib.Path(tempfile.mkdtemp()).resolve()/'old'
subprocess.run(['git','worktree','add','-q',str(wt),'ef83ce7'],check=True)
log=pathlib.Path(tempfile.mkdtemp())/'escape.log'; os.environ['ESC_LOG']=str(log)
f=wt/'scripts/core/paths.py'; s=f.read_text(encoding='utf-8')
a="or current.is_symlink() or not current.resolve().is_relative_to(base)):\n"
assert a in s
s=s.replace(a,"or current.is_symlink() or not (real := current.resolve()).is_relative_to(base)):\n            import os,traceback\n            open(os.environ['ESC_LOG'],'a').write(repr((raw,str(current),str(real)))+' @ '+' < '.join(f'{x.filename[-22:]}:{x.lineno}' for x in traceback.extract_stack()[-2::-1][:3])+chr(10))\n")
f.write_text(s,encoding='utf-8')
def shape(t): return re.sub(r'[0-9A-F]{8,}','<id>',re.sub(r'tmp\w+','<tmp>',t))
base=pathlib.Path(tempfile.mkdtemp()).resolve(); d=base/'demo'/'preview'; stop=False
def churn():
    while not stop:
        with contextlib.suppress(OSError): d.mkdir(parents=True)
        with contextlib.suppress(OSError): d.rmdir(); d.parent.rmdir()
th=[threading.Thread(target=churn) for _ in range(2)]; [x.start() for x in th]
forms=collections.Counter(); end=time.time()+15
while time.time()<end:
    try: forms[shape(str(d.resolve()))]+=1
    except OSError as e: forms['oserror %s'%e.winerror]+=1
for k,v in forms.most_common(12): print('F',v,k)
def load(where):
    g={'__name__':'p'}; exec((where/'scripts/core/paths.py').read_text(encoding='utf-8'),g); return g['safe_rel_path']
for name,where in (('old',wt),('new',ROOT)):
    fn=load(where); c=collections.Counter(); tb={}; end=time.time()+15
    while time.time()<end:
        try: fn(base,'demo/preview'); c['ok']+=1
        except (ValueError,OSError) as e:
            k=str(e)[:14]; c[k]+=1; tb.setdefault(k,traceback.format_exc().replace('\n',' | ')[-600:])
    print('G',name,dict(c)); [print('G   ',k,v) for k,v in tb.items() if name=='new' or k!='PATH_ESCAPE']
stop=True; [x.join() for x in th]; log.write_text('')
RUN='''
import sys,time,unittest,json,collections
sys.path.insert(0,'.')
import test_publication as T
end=time.time()+float(sys.argv[1]); c=collections.Counter()
while time.time()<end:
    r=unittest.TestResult(); T.Publication('test_six_first').run(r); c['runs']+=1
    for _,t in r.failures+r.errors: c['BAD '+t.strip().splitlines()[-1][:300]]+=1
print(json.dumps(c))
'''
for name,where in (('old',wt),('new',ROOT)):
    ps=[subprocess.Popen([sys.executable,'-c',RUN,'200'],cwd=where/'tests',stdout=subprocess.PIPE,text=True) for _ in range(3)]
    tot=collections.Counter()
    for p in ps: tot.update(json.loads(p.communicate()[0]))
    print('H test_six_first',name,json.dumps(tot,indent=0).replace('\n',' '),flush=True)
esc=collections.Counter(shape(x) for x in log.read_text().splitlines())
for k,v in esc.most_common(12): print('E',v,k)
