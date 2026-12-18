#!/usr/bin/env python3
"""Render an offline director board. Validation remains local and authoritative."""
import argparse
from pathlib import Path
from collections import Counter
import sys
import qc_score
import validate_shotlist
from core.paths import primary, safe_rel_path, to_posix_rel
from core.validation import check, read_json, canonical_json_dumps, sha256_canonical
from core.atomic import publish
from core.errors import cli


def report(plan, supplied=None):
    check(plan,'shotlist')
    digest = sha256_canonical(plan)
    if supplied is not None:
        check(supplied,'validation')
        if supplied.get('shotlist_sha256') != digest:
            raise ValueError('STALE_VALIDATION')
    errors,warnings = validate_shotlist.validate(plan)
    return dict(shotlist_sha256=digest, errors=errors, warnings=warnings)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for key in ('shotlist','output','geography','ledger','validation','before-validation',
                'before-shotlist','qc-scores','decisions','qc-log','title','base-dir'):
        p.add_argument('--'+key,required=key in ('shotlist','output'))
    for flag in ('overwrite','json','strict'):
        p.add_argument('--'+flag,action='store_true')
    a = p.parse_args()
    base,source = primary(a)
    dst = safe_rel_path(base,a.output,allow_exts=('.html',))
    inputs = {source}

    def load(name, text=False):
        if not name:
            return None
        path = safe_rel_path(base,name)
        inputs.add(path)
        return path.read_text(encoding='utf-8') if text else read_json(path)

    plan = read_json(source)
    now = report(plan,load(a.validation))
    old = load(a.before_validation)
    if a.before_shotlist:
        old = report(load(a.before_shotlist),old)
    elif a.before_validation:
        check(old,'validation')
    geo = load(a.geography)
    ledger = load(a.ledger)
    if a.geography:
        check(geo,'geography')
    if a.ledger:
        check(ledger,'continuity-ledger')
    qc = qc_score.evaluate(load(a.qc_scores),plan)[0] if a.qc_scores else []
    def counts(r):
        return Counter((e.get('shot_id'),e['code']) for e in r['errors']+r['warnings'])
    diff = []
    if old:
        for label,left,right in [('Cleared',old,now),('New',now,old),('Still present',now,None)]:
            delta = counts(left)-counts(right) if right else counts(now)&counts(old)
            diff.extend(f"{label} · {sid or 'project'} · {code} ×{n}" for (sid,code),n in delta.items())
    summary = dict(output=to_posix_rel(base,dst),shots=len(plan['shots']),
                   errors=len(now['errors']),warnings=len(now['warnings']),
                   has_geography=bool(geo),has_replay=bool(old),has_qc=bool(qc),
                   replay_before_verified=bool(a.before_shotlist),shotlist_sha256=now['shotlist_sha256'])
    data = dict(plan=plan,geo=geo,ledger=ledger,qc=qc,report=now,summary=summary,diff=diff,
                decisions=load(a.decisions,True),log=load(a.qc_log,True),
                title=a.title or plan.get('project',{}).get('name') or 'Untitled sequence')
    if dst in inputs:
        raise ValueError('PATH_ESCAPE')
    payload = canonical_json_dumps(data).translate({c:'\\u%04x'%c for c in (60,62,38,8232,8233)})
    template = Path(__file__).with_name('board.html').read_text(encoding='utf-8')
    output = template.replace('@@DATA@@',payload).encode()
    publish(dst,output,a.overwrite)
    return dict(summary,bytes=len(output)),int(bool(now['errors'] or (a.strict and now['warnings'])))


if __name__ == '__main__':
    sys.exit(cli(main))
