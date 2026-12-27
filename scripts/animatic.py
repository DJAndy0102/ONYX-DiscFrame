#!/usr/bin/env python3
"""Offline geometric animatic. All filter expressions are authored locally."""
import argparse
import math
from pathlib import Path
import shutil
import subprocess
import sys
import time
import assemble
from core.atomic import staging_dir, atomic_commit_file, commit_bundle_dir
from core.paths import primary, safe_rel_path, to_posix_rel
from core.validation import read_json, check
from core.errors import cli
from core.tools import find_tool, require_tool
from validate_shotlist import validate


def command(args, cwd=None):
    try:
        proc = subprocess.run(list(map(str,args)), cwd=cwd, stdin=subprocess.DEVNULL,
                              capture_output=True, encoding='utf-8', errors='replace',timeout=600)
    except (subprocess.TimeoutExpired,OSError) as exc:
        raise RuntimeError('FFMPEG_FAILED: '+str(exc)) from exc
    if proc.returncode:
        detail = proc.stderr[-1500:].strip()
        raise RuntimeError(f'FFMPEG_FAILED: rc={proc.returncode} {detail}'.rstrip())
    return proc.stdout


def capabilities():
    if not all(map(find_tool,('ffmpeg','ffprobe'))):
        raise RuntimeError('FFMPEG_MISSING')
    filters = command([require_tool('ffmpeg'),'-nostdin','-hide_banner','-filters'])
    return {name:name in filters.split() for name in ('drawtext','drawbox','color','overlay','sine')}


def stamp(sec):
    minutes,ms = divmod(round(sec*1000),60000)
    seconds,ms = divmod(ms,1000)
    return f'{minutes//60:02}:{minutes%60:02}:{seconds:02},{ms:03}'


def timing(shots,fps):
    t = 0
    frames = [0]
    for shot in shots:
        t += shot['duration_s']
        if not math.isfinite(t) or t > 600:
            raise ValueError('DURATION_LIMIT_EXCEEDED')
        frames.append(round(t*fps))
        if frames[-1] <= frames[-2]:
            raise ValueError('BAD_PARAMS: shot shorter than one frame')
    if frames[-1] > 18000:
        raise ValueError('DURATION_LIMIT_EXCEEDED')
    return frames


def captions(shots,frames,fps):
    import html
    def clean(s):
        return html.escape(' '.join(s.split()),quote=False)
    blocks = []
    for i,s in enumerate(shots):
        line = ' / '.join(clean(s[k]) for k in ('shot_id','shot_type','camera_move'))
        speech = clean(s.get('dialogue',''))
        blocks.append(f'{i+1}\n{stamp(frames[i]/fps)} --> {stamp(frames[i+1]/fps)}\n{line}\n{speech}'.rstrip())
    return '\n\n'.join(blocks)+'\n'


def graph(work,shots,frames,w,h,fps,osd,audio,font):
    # One local filter script, with cumulative frame boundaries to avoid drift.
    total = frames[-1]/fps
    lines = [f'color=c=0x17212b:s={w}x{h}:r={fps}:d={total:.9f}[base0]']
    tones = []
    for i,s in enumerate(shots):
        start,end = frames[i]/fps,frames[i+1]/fps
        dur = end-start
        gate = f"enable='between(n,{frames[i]},{frames[i+1]-1})'"
        filters = []
        def box(x,y,a,b,c):
            filters.append(f'drawbox=x={int(w*x)}:y={int(h*y)}:w={max(2,int(w*a))}:h={max(2,int(h*b))}:c=0x{c}:t=fill:{gate}')
        bg = ['202b39','23383c','342e3a','3a2b29','242c3a'][i%5]
        box(0,0,1,1,bg)
        box(.04,.065,.1,.009,'ffab74')
        box(.06,.30,.88,.39,'111a23')
        for j in range(7):
            box(.09+j*.12,.33,.095,.28,'304352' if j%2 else '273747')
        space = s.get('space','')
        if space == 'elevator_hall':
            for x in (.29,.502):
                box(x,.352,.207,.328,'566679')
            box(.46,.32,.08,.015,'ffab74')
        elif space in ('corridor','restaurant_entrance'):
            for x in (.12,.32,.62,.82):
                box(x,.395,.056,.036,'fabe7a')
                box(x+.022,.432,.012,.16,'91694b')
            if space=='restaurant_entrance':
                box(.66,.54,.22,.14,'974e37')
                box(.64,.53,.26,.02,'efbc80')
        elif space in ('dining_room','window_table'):
            for x in ([.12,.68] if space=='dining_room' else [.4]):
                box(x,.575,.21,.028,'d7a276')
                box(x+.09,.603,.03,.075,'a27561')
                box(x+.095,.49,.02,.085,'fae1c6')
                box(x+.092,.47,.026,.02,'ff914a')
                box(x-.048,.532,.032,.146,'845455')
                box(x+.225,.532,.032,.146,'845455')
        box(.06,.68,.88,.009,'ffab74')
        box(.06,.85,.88,.005,'40515b')
        box(.06,.85,.88*(i+1)/len(shots),.005,'87dec7')
        for j in range(min(len(shots),30)):
            box(.06+j*.029,.89,.018,.012,'ffab74' if j==i else '435563')
        direction = {'right_to_left':-1,'static':0,'left_to_right':1}[s['screen_direction']]
        if direction:
            box(.32,.756,.36,.006,'90dfcd')
            for j in range(6):
                box(.5+direction*(.18-j*.009),.756-.004*j,.01,.006+.008*j,'90dfcd')
        if osd:
            fields = [s['shot_id'],s['shot_type'],s['camera_move']]
            safe = [''.join(c if 32<=ord(c)<127 else '?' for c in val) for val in fields]
            top = f'{i+1:02} / {len(shots):02}    {stamp(start)[:10]}'
            for n,(label,y,size) in enumerate([(top,.1,.042),(safe[0]+'  '+safe[1],.16,.045),(safe[2],.215,.035)]):
                filename = f't{i}_{n}.txt'
                (work/filename).write_text(label[:32], encoding='utf-8')
                filters.append(f'drawtext=textfile={filename}:expansion=none:fontcolor=white:fontsize={max(7,int(w*size))}:x=w*0.06:y=h*{y}:{gate}'+(':fontfile=face.ttf' if font else ''))
        else:
            filters.append(f"drawbox=c=white@0.25:t=fill:enable='eq(n,{frames[i]})'")
        empty = s['shot_type']=='insert' and not s.get('identity_blocks')
        target = f'[base{i+1}]' if empty else f'[set{i}]'
        lines.append(f'[base{i}]'+','.join(filters)+target)
        # Stylized head and torso on a transparent strip. The marker follows travel direction.
        unit = max(4,int(min(w,h)*.05)//2*2)
        if not empty:
            lines.append(f'color=black@0:s={unit*2}x{unit*4}:r={fps}:d={dur:.9f},format=yuva420p,drawbox=x={unit//2}:y=0:w={unit}:h={unit}:color=0xffc18a:t=fill:replace=1,drawbox=x=0:y={unit+2}:w={unit*2}:h={3*unit-2}:color=0x87dec7:t=fill:replace=1,setpts=PTS+{frames[i]}/({fps}*TB)[actor{i}]')
        xpos = 'W*0.2' if not direction and space=='window_table' else f'(W-w)*(0.5+{direction}*0.55*((t-{start:.9f})/{dur:.9f}-0.5))'
        if not empty:
            lines.append(f"[set{i}][actor{i}]overlay=x='{xpos}':y=H*0.68-h:eof_action=pass:repeatlast=0:{gate}[base{i+1}]")
        if audio=='beep':
            delay=round(start*48000)
            lines.append(f'sine=frequency={660 if i else 880}:sample_rate=48000:duration=0.08,afade=t=out:st=0.03:d=0.05,adelay={delay}S:all=1[tone{i}]')
            tones.append(f'[tone{i}]')
    lines.append(f'[base{len(shots)}]format=yuv420p[v]')
    sound = ''.join(tones)+f'amix=inputs={len(tones)}:normalize=0,apad' if tones else 'anullsrc=r=48000:cl=stereo'
    lines.append(sound+f',atrim=duration={total:.9f}[a]')
    (work/'graph.txt').write_text(';\n'.join(lines),encoding='ascii')


def render(shots,root,*,bundle=False,width=640,height=360,fps=12,audio='beep',
           overwrite=False,dry=False,font=None,sidecar=None):
    start = time.monotonic()
    if (not shots or not 1<=fps<=30 or audio not in ('beep','silent') or
            not all(128<=x<=1920 and x%2==0 for x in (width,height)) or width*height>2073600):
        raise ValueError('BAD_PARAMS')
    frames = timing(shots,fps)
    parent = root if bundle else root.parent
    target = safe_rel_path(root,'manifest.json') if bundle else root

    def check_sidecar(path):
        if path.parent != parent or bundle:
            raise ValueError('BAD_PARAMS: SRT must be adjacent to MP4')
        if path.exists():
            if overwrite:
                raise ValueError('BAD_PARAMS: use --out-dir for replacing paired files')
            raise FileExistsError(path)

    if sidecar is not None:
        check_sidecar(sidecar)
    if target.exists() and not overwrite:
        raise FileExistsError(target)
    caps = capabilities()
    if not all(caps.get(x) for x in ('drawbox','color','overlay')) or (audio=='beep' and not caps.get('sine')):
        raise RuntimeError('FFMPEG_FAILED: missing geometric or audio filters')
    text = captions(shots,frames,fps)
    if not bundle and sidecar is None and (not caps['drawtext'] or not text.isascii()):
        sidecar = safe_rel_path(parent,root.stem+'.srt')
        check_sidecar(sidecar)
    info = dict(shots=len(shots),duration_s=frames[-1]/fps,resolution=f'{width}x{height}',
                fps=fps,capabilities=caps,audio_mode=audio)
    if dry:
        info['render_level']='L2_ASCII_OSD' if caps['drawtext'] else 'L1_NO_DRAWTEXT'
        return dict(info,dry_run=True)
    with staging_dir(parent) as work:
        movie = work/'animatic.mp4'
        srt = work/'animatic.srt'
        osd = caps['drawtext']
        reason = None if osd else 'drawtext unavailable'
        if font:
            shutil.copyfile(font,work/'face.ttf')
        version=command([require_tool('ffmpeg'),'-version']).split()[2].lstrip('n').split('.')[0]
        graph_flag='-/filter_complex' if version.isdigit() and int(version)>=8 else '-filter_complex_script'
        while True:
            graph(work,shots,frames,width,height,fps,osd,audio,font)
            try:
                command(assemble.ff()+[graph_flag,'graph.txt','-map','[v]','-map','[a]',
                         '-c:v','libx264','-preset','ultrafast','-threads','2','-pix_fmt','yuv420p',
                         '-c:a','aac','-ar','48000','-ac','2','-movflags','+faststart',movie.name],work)
                break
            except RuntimeError as exc:
                if not osd or not any(k in str(exc).lower() for k in ('font','drawtext','freetype')):
                    raise
                osd,reason=False,'text renderer unavailable'
        v,a,_ = assemble.probe(movie)
        if (not v or not a or (v['width'],v['height'])!=(width,height) or
                any(abs(float(track.get('duration',-1))-info['duration_s'])>.25 for track in (v,a))):
            raise RuntimeError('VERIFY_FAILED')
        need = bundle or sidecar is not None or not osd or not text.isascii()
        if need:
            srt.write_bytes(text.encode())
        info.update(render_level=('L2_ASCII_OSD_UTF8_SRT' if need else 'L2_ASCII_OSD') if osd else 'L1_NO_DRAWTEXT',
                    degraded=not osd,degrade_reason=reason,subtitle_offloaded=need,elapsed_s=round(time.monotonic()-start,4))
        if bundle:
            return commit_bundle_dir(work,root,[movie,srt],info,overwrite=overwrite)
        if need:
            sidecar = sidecar or safe_rel_path(parent,root.stem+'.srt')
            check_sidecar(sidecar)
            atomic_commit_file(srt,sidecar)
            info['srt_output']=sidecar.name
        try:
            atomic_commit_file(movie,root,overwrite=overwrite)
        except Exception:
            if need and sidecar.exists() and sidecar.samefile(srt):
                sidecar.unlink()
            raise
        return info


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--shotlist',required=True)
    dest=p.add_mutually_exclusive_group(required=True)
    for name in ('output','out-dir'):
        dest.add_argument('--'+name)
    for key in ('width','height','fps'):
        p.add_argument('--'+key,type=int)
    for key in ('srt','fontfile','base-dir'):
        p.add_argument('--'+key)
    for key in ('overwrite','dry-run','json','strict'):
        p.add_argument('--'+key,action='store_true')
    p.add_argument('--audio-mode',choices=['beep','silent'],default='beep')
    a=p.parse_args()
    base,src=primary(a)
    plan=check(read_json(src),'shotlist')
    if a.fps is not None and not 1<=a.fps<=30:
        raise ValueError('BAD_PARAMS')
    if (a.width is None)!=(a.height is None) or (a.srt and a.out_dir):
        raise ValueError('BAD_PARAMS')
    timing(plan['shots'],12 if a.fps is None else a.fps)
    errors,warnings=validate(plan)
    if errors or (a.strict and warnings):
        return dict(errors=errors,warnings=warnings),1
    w,h=(360,640) if plan.get('project',{}).get('aspect_ratio')=='9:16' else (640,360)
    root=safe_rel_path(base,a.out_dir or a.output,allow_exts=None if a.out_dir else ('.mp4',))
    if root==src or (a.out_dir and root/'manifest.json'==src):
        raise ValueError('PATH_ESCAPE')
    info=render(plan['shots'],root,bundle=bool(a.out_dir),width=w if a.width is None else a.width,
                height=h if a.height is None else a.height,fps=12 if a.fps is None else a.fps,
                audio=a.audio_mode,overwrite=a.overwrite,dry=a.dry_run,
                font=safe_rel_path(base,a.fontfile,allow_exts=('.ttf','.otf')) if a.fontfile else None,
                sidecar=safe_rel_path(base,a.srt,allow_exts=('.srt',)) if a.srt else None)
    return dict(info,output=to_posix_rel(base,root)),0


if __name__=='__main__':
    sys.exit(cli(main))
