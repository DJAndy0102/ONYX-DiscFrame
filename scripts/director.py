#!/usr/bin/env python3
"""Agent entry point (V1). Plan by shot, probe hardware & local engines,
orchestrate real local video rendering (--render), or publish an offline preview (--preview).
Never contacts external internet providers, installs software, or authorizes spending.
"""
import argparse
from decimal import Decimal
import os
from pathlib import Path
import platform
import sys

import assemble
import demo
from core.atomic import commit_bundle_dir, staging_dir
from core.errors import cli
from core import orchestrator
from core.paths import primary, safe_rel_path
from core.policy import money
from core.shot_binding import resolve_intent
from core.tools import find_tool
from core.validation import canonical_json_dumps, read_json
import probe_env
from render_board import report


def resources():
    # Physical RAM is only a hint. It is not free memory or available VRAM.
    ram = None
    try:
        if sys.platform == 'win32':
            import ctypes
            status = (ctypes.c_ulonglong * 8)()
            status[0] = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                ram = status[1]
        elif hasattr(os,'sysconf'):
            ram = os.sysconf('SC_PHYS_PAGES') * os.sysconf('SC_PAGE_SIZE')
        if ram and ram <= 0:
            ram = None
    except (OSError, ValueError, AttributeError):
        pass
    tools = {name: bool(find_tool(name)) for name in ('ffmpeg','ffprobe','blender','node')}
    try:
        cpus = len(os.sched_getaffinity(0))
    except (AttributeError, OSError):
        cpus = os.cpu_count()
    return dict(system=platform.system(), cpus=cpus,
                physical_mib=ram//1048576 if ram else None, tools=tools,
                local_preview=tools['ffmpeg'] and tools['ffprobe'])


def route(plan, host, seconds, funds, selected, machine):
    shots = plan['shots']
    ids = [s['shot_id'] for s in shots]
    targets = set(selected or ids)
    if targets - set(ids):
        raise ValueError('Unknown retake ID')
    ceiling = plan.get('project',{}).get('budget_ceiling')
    if ceiling is not None:
        funds = min(funds,money(ceiling))
    rows, review = [], set()
    for i, s in enumerate(shots):
        sid = ids[i]
        intent = resolve_intent(s)
        strategy = 'preserve'
        reason = 'outside retake'
        if sid in targets:
            if i:
                review.add(ids[i-1])
            if i+1 < len(ids):
                review.add(ids[i+1])
            strategy, reason = 'plan_only','no verified production tool'
            if intent == 'graphic' and 'graphics' in host:
                strategy,reason = 'graphics','host renderer'
            elif intent == 'detail' and 'image' in host:
                strategy,reason = 'key_art','still insert'
            elif 'local-video' in host:
                strategy,reason = 'local_video','local workflow confirmed by host'
            elif 'image' in host:
                strategy,reason = 'storyboard','motion unresolved'
            elif 'graphics' in host:
                strategy,reason = 'graphic_study','motion unresolved'
        rows.append(dict(shot_id=sid,intent=intent,route=strategy,reason=reason,
                         seconds=s['duration_s']))
    # Performance first. A quote is a host estimate, never permission to spend.
    priority = {'performance':0,'motion':1,'detail':2,'graphic':3}
    for i in sorted(range(len(rows)),key=lambda i:priority[rows[i]['intent']]):
        row, shot = rows[i], shots[i]
        if ('quoted-video' not in host or row['route'] not in
                ('plan_only','storyboard','graphic_study')):
            continue
        cost = shot.get('estimated_cost')
        if cost is None:
            row['blocked'] = 'COST_UNKNOWN'
        elif money(cost) > funds:
            row['blocked'] = 'BUDGET_GATE_BLOCKED'
        elif seconds is not None and money(row['seconds']) > seconds:
            row['blocked'] = 'VIDEO_SECONDS_LIMIT'
        else:
            row.update(route='request_video_approval',reason='quoted, not authorized')
            funds -= money(cost)
            if seconds is not None:
                seconds -= money(row['seconds'])
    small = (machine['cpus'] or 1) <= 4 or (machine['physical_mib'] or 0) <= 8192
    has_video_route = any(r['route'] in ('local_video', 'request_video_approval') for r in rows)
    return dict(shots=rows, review_neighbors=sorted(review-targets),
                preview_fps=12 if small else 15, remaining_estimate=str(funds),
                spend_authorized=False, host_capabilities=sorted(host), machine=machine,
                motion_gate_status='READY_FOR_FILM' if has_video_route else 'BLOCKED_NO_VIDEO_BACKEND')


def limit(raw):
    try:
        value = Decimal(raw)
        if not value.is_finite() or abs(value.as_tuple().exponent) > 12 or len(raw)>32:
            raise ValueError('BAD_PARAMS')
        return money(value)
    except ArithmeticError as e:
        raise ValueError('BAD_PARAMS') from e


def recut(base, plan, edit, replacements, output):
    """Write a new edit without modifying an approved clip or prior master."""
    ids = [shot['shot_id'] for shot in plan['shots']]
    manifest = read_json(safe_rel_path(base,edit,allow_exts=('.json',)))
    if not isinstance(manifest,dict) or manifest.get('shot_ids') != ids:
        raise ValueError('The edit must list shot_ids in shotlist order')
    original, master, _, _ = assemble.parse_manifest(manifest,base)
    if len(original) != len(ids) or len(dict(replacements)) != len(replacements):
        raise ValueError('Require one clip per shot and unique replacements')
    for sid, path in replacements:
        if sid not in ids:
            raise ValueError('Unknown retake ID')
        manifest['clips'][ids.index(sid)] = path
    manifest['output'] = output
    clips, dst, tracks, gain = assemble.parse_manifest(manifest,base)
    if dst in original or dst == master or dst.exists():
        raise FileExistsError('OUTPUT_EXISTS')
    for clip,shot in zip(clips,plan['shots']):
        v,_,fmt = assemble.probe(clip)
        if not v or abs(assemble.duration(v,fmt)-shot['duration_s']) > 0.25:
            raise ValueError('Duration mismatch for '+shot['shot_id'])
    assemble.assemble(clips,dst,tracks,gain)
    return manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base-dir')
    p.add_argument('--shotlist',required=True)
    p.add_argument('--preview',metavar='DIR')
    p.add_argument('--render',metavar='DIR',
                   help='Execute real local video engines (ComfyUI M3 / Blender M2), verify pixel motion, and assemble film master.')
    p.add_argument('--overwrite',action='store_true')
    p.add_argument('--retake',action='append',default=[])
    p.add_argument('--available',action='append',default=[],
                   choices=['graphics','image','local-video','quoted-video'])
    p.add_argument('--auto-detect',action='store_true',
                   help='Probe local ComfyUI loopback server and Blender CLI to auto-register local-video.')
    p.add_argument('--auto-start-comfyui',action='store_true',
                   help='Explicit opt-in: start an installed but stopped local ComfyUI server during --render.')
    p.add_argument('--comfy-url',default='http://127.0.0.1:8188',
                   help='Loopback ComfyUI URL used with --auto-detect or --render.')
    p.add_argument('--comfy-dir',default=None,
                   help='Optional local ComfyUI installation directory.')
    p.add_argument('--comfy-timeout',type=float,default=None,
                   help='Per-shot ComfyUI execution timeout in seconds (defaults to workflow default_timeout_s, fallback 600s).')
    p.add_argument('--blender-script',default=None,
                   help='Optional custom Blender Python (.py) shot script for M2 fallback/render.')
    p.add_argument('--no-blender-fallback',action='store_true',
                   help='Disable automatic M3 -> M2 Blender fallback during --render.')
    p.add_argument('--remaining',default='0')
    p.add_argument('--video-seconds')
    p.add_argument('--from-edit')
    p.add_argument('--replace',action='append',nargs=2,metavar=('ID','CLIP'))
    p.add_argument('--output')
    args = p.parse_args()
    if args.preview and args.render:
        raise ValueError('BAD_PARAMS')
    if args.comfy_timeout is not None:
        import math
        if not math.isfinite(args.comfy_timeout) or args.comfy_timeout <= 0:
            raise ValueError('BAD_PARAMS')
    if any((args.from_edit,args.replace,args.output)):
        if (not all((args.from_edit,args.replace,args.output)) or args.preview or
                args.render or args.overwrite or args.retake):
            raise ValueError('BAD_PARAMS')
        args.retake = [sid for sid,_ in args.replace]
    base, source = primary(args)
    plan = read_json(source)
    validation = report(plan)
    if validation['errors']:
        return validation,1
    host_caps = set(args.available)
    probe_report = None
    if args.auto_detect or args.render:
        probe_report = probe_env.probe_environment(comfy_url=args.comfy_url, comfy_dir=args.comfy_dir)
        if probe_report['film_ready']:
            host_caps.add('local-video')
    result = route(plan,host_caps,
                   limit(args.video_seconds) if args.video_seconds is not None else None,
                   limit(args.remaining),args.retake,resources())
    if probe_report is not None:
        result['environment_probe'] = probe_report
    result.update(shotlist_sha256=validation['shotlist_sha256'], warnings=validation['warnings'])
    if args.replace:
        if not result['machine']['local_preview']:
            raise RuntimeError('FFMPEG_MISSING')
        result['edit'] = recut(base,plan,args.from_edit,args.replace,args.output)
        return result,0
    if args.render:
        out = safe_rel_path(base, args.render)
        manifest = safe_rel_path(out, 'manifest.json')
        if out == source or manifest == source or (out.exists() and not out.is_dir()):
            raise ValueError('BAD_PARAMS')
        if manifest.exists() and args.overwrite:
            old = read_json(manifest)
            if not isinstance(old, dict) or old.get('producer') != 'director':
                raise ValueError('Refusing to replace a foreign manifest')
        if not args.overwrite and manifest.exists():
            raise FileExistsError('OUTPUT_EXISTS')
        b_script = safe_rel_path(base, args.blender_script, allow_exts=('.py',)) if args.blender_script else None
        prod = orchestrator.execute_production(
            plan=plan,
            base_dir=base,
            out_dir=out,
            comfy_url=args.comfy_url,
            comfy_dir=args.comfy_dir,
            auto_start_comfyui=args.auto_start_comfyui,
            blender_script=b_script,
            allow_blender_fallback=not args.no_blender_fallback,
            selected_shots=args.retake or None,
            overwrite=args.overwrite,
            comfy_timeout_s=args.comfy_timeout,
        )
        result['production'] = prod
        if not prod.get('ok'):
            result['motion_gate_status'] = prod.get('status', 'PRODUCTION_FAILED')
            return result, 1
        result['files'] = prod.get('files', {})
        return result, 0
    if not args.preview:
        return result,0
    out = safe_rel_path(base,args.preview)
    manifest = safe_rel_path(out,'manifest.json')
    if out == source or manifest == source or (out.exists() and not out.is_dir()):
        raise ValueError('BAD_PARAMS')
    if manifest.exists() and args.overwrite:
        old = read_json(manifest)
        if not isinstance(old,dict) or old.get('producer') != 'director':
            raise ValueError('Refusing to replace a foreign manifest')
    if not args.overwrite and manifest.exists():
        raise FileExistsError('OUTPUT_EXISTS')
    with staging_dir(out) as work:
        prefix = work.relative_to(base).as_posix()
        (work/'snapshot.json').write_bytes(canonical_json_dumps(plan).encode())
        common = ['--base-dir',base,'--shotlist',prefix+'/snapshot.json','--json']
        demo.invoke('render_board.py',*common,'--output',prefix+'/board.html')
        if result['machine']['local_preview']:
            info = demo.invoke('animatic.py',*common,'--fps',str(result['preview_fps']),
                               '--out-dir',prefix+'/preview')
            record = demo.commit_demo(work,out,info,args.overwrite,
                                      producer='director',shotlist_sha256=result['shotlist_sha256'])
        else:
            record = commit_bundle_dir(work,out,[work/'board.html'],
                        dict(producer='director',shotlist_sha256=result['shotlist_sha256'],
                             render_level='BOARD_ONLY',degraded=True,elapsed_s=0,
                             degrade_reason='ffmpeg or ffprobe missing'),overwrite=args.overwrite)
        result['preview'] = record
        result['files'] = {Path(a['path']).name:(out/a['path']).relative_to(base).as_posix()
                           for a in record['artifacts']}
    return result,0


if __name__ == '__main__':
    sys.exit(cli(main))
