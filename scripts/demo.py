#!/usr/bin/env python3
"""Use bundled fixtures regardless of current working directory or output base."""
import argparse
import webbrowser
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time
from core.atomic import staging_dir, commit_bundle_dir
from core.errors import cli, ErrorCode
from core.paths import safe_rel_path

ROOT = Path(__file__).resolve().parents[1]


def invoke(script, *args):
    proc = subprocess.run([sys.executable, ROOT/'scripts'/script, *args],
                          stdin=subprocess.DEVNULL, capture_output=True)
    if proc.returncode:
        try:
            error = json.loads(proc.stderr)
        except (ValueError, UnicodeError):
            error = {}
        code = error.get('error') if isinstance(error, dict) else None
        if code not in ErrorCode.__members__:
            code = 'GENERATION_FAILED'
        detail = str(error.get('detail',''))[:300] if isinstance(error,dict) else ''
        raise RuntimeError(f'{code}: {script} rc={proc.returncode} {detail}'.strip())
    return json.loads(proc.stdout)


def commit_demo(tmp, preview, info, overwrite, **extra):
    """Validate both private outputs before touching the public board."""
    staged = tmp/'preview'
    record = json.loads((staged/'manifest.json').read_bytes())
    if record != {k:v for k,v in info.items() if k!='output'}:
        raise RuntimeError('VERIFY_FAILED: inconsistent preview metadata')
    files = []
    for entry in record['artifacts']:
        path = safe_rel_path(staged, entry['path'])
        if hashlib.sha256(path.read_bytes()).hexdigest() != entry['sha256']:
            raise RuntimeError('VERIFY_FAILED: bad preview digest')
        files.append(path)
    if [p.name for p in files] != ['animatic.mp4','animatic.srt']:
        raise RuntimeError('VERIFY_FAILED: missing media')
    board = tmp/'board.html'
    if not board.is_file() or not board.stat().st_size:
        raise RuntimeError('VERIFY_FAILED: missing board')
    metadata = {k:v for k,v in record.items() if k not in ('schema_version','build_id','artifacts')}
    metadata.update(extra)
    with staging_dir(preview) as work:
        return commit_bundle_dir(work, preview, files + [board], metadata, overwrite=overwrite)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--overwrite',action='store_true')
    p.add_argument('--out-dir',default='demo')
    p.add_argument('--base-dir',default=str(ROOT))
    p.add_argument('--json',action='store_true')
    p.add_argument('--open', action='store_true', help='Open this build in a local browser')
    args = p.parse_args()
    base = Path(args.base_dir).resolve(strict=True)
    out = safe_rel_path(base,args.out_dir)
    start = time.monotonic()
    with staging_dir(out) as tmp:
        legacy = safe_rel_path(out,'board.html')
        preview_dir = safe_rel_path(out,'preview')
        manifest = safe_rel_path(preview_dir,'manifest.json')
        if not args.overwrite and (legacy.exists() or manifest.exists()):
            raise FileExistsError('OUTPUT_EXISTS')
        prefix = tmp.relative_to(base).as_posix()
        def fixture(name):
            src = ROOT/'assets/templates'/(name+'.example.json')
            local = tmp/src.name
            shutil.copyfile(src,local)
            return local.relative_to(base).as_posix()

        common = ['--base-dir',base,'--shotlist',fixture('shotlist'),'--json']
        invoke('render_board.py',*common,'--output',prefix+'/board.html',
                       '--title','A table for two','--geography',fixture('geography'),
                       '--ledger',fixture('continuity-ledger'),'--before-shotlist',fixture('before'))
        info = invoke('animatic.py',*common,'--out-dir',prefix+'/preview')
        preview = commit_demo(tmp,preview_dir,info,args.overwrite)
        preview['output'] = preview_dir.relative_to(base).as_posix()
    # Return this writer's immutable paths even if a newer writer wins later.
    paths = {Path(a['path']).name: (preview_dir/a['path']).relative_to(base).as_posix()
             for a in preview['artifacts']}
    result = dict(board=paths['board.html'], movie=paths['animatic.mp4'],
                  subtitles=paths['animatic.srt'], manifest=manifest.relative_to(base).as_posix(),
                  preview=preview, elapsed_s=round(time.monotonic()-start,4))
    if args.open:
        try:
            result['opened'] = webbrowser.open((base/result['board']).as_uri())
        except (webbrowser.Error, OSError):
            result['opened'] = False
    return result, 0


if __name__=='__main__':
    sys.exit(cli(main))
