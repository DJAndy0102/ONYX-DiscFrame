#!/usr/bin/env python3
"""Score structural evidence, not artistic merit or the truth of prose."""
from pathlib import Path
import argparse
import re
import sys
from decimal import Decimal
from core.atomic import publish
from core.paths import safe_rel_path,primary
from core.validation import canonical_json_dumps,read_json,check
from core.errors import cli
from validate_shotlist import validate
from schema_check import shotlist_issues


def score(case,plan,strict=False):
    cid=case['case_id']
    c=case['constraints']
    issues,causal,errors,warnings=set(),set(),[],[]
    def result():
        ok=not (issues or causal or errors)
        return dict(case_id=cid,passed=ok,score=100 if ok else 0,validator_errors=errors,
                    validator_warnings=warnings,anti_gaming_violations=sorted(issues),causal_violations=sorted(causal))
    if not plan or (isinstance(plan,dict) and not plan.get('shots')):
        issues.add('EMPTY_SUBMISSION')
        return result()
    if shotlist_issues(plan):
        issues.add('INVALID_SHOTLIST')
        return result()
    shots=plan['shots']
    errors,warnings=validate(plan)
    if any(strict or w['code'] in c['forbid_warnings'] for w in warnings):
        issues.add('FORBIDDEN_WARNING')
    if len(shots)<c['min_shots']:
        issues.add('TOO_FEW_SHOTS')
    if len(shots)>c['max_shots']:
        issues.add('TOO_MANY_SHOTS')
    lo,hi=c['duration_range_s']
    if not lo<=sum(Decimal(str(s['duration_s'])) for s in shots)<=hi:
        issues.add('DURATION_RANGE')
    if any('estimated_cost' not in s for s in shots):
        issues.add('MISSING_COST')
    if sum(Decimal(str(s.get('estimated_cost',0))) for s in shots)>Decimal(str(c['max_budget'])):
        issues.add('OVER_BUDGET')
    if not set(c['required_spaces'])<={s['space'] for s in shots}:
        issues.add('MISSING_SPACE')
    chars=set()
    state=dict(c['initial_state'])
    vocab=c['vocabulary']
    rules={r['id']:r for r in c['required_events']}
    seen={}
    texts=set()
    for i,s in enumerate(shots):
        present={k for k,v in s.get('identity_blocks',{}).items() if v.strip()}
        chars.update(present)
        if cid.startswith('b01') and (s.get('axis_reset') or s['axis_side']!='south' or
                s.get('entry_side') not in ('left','right') or s.get('exit_side') not in ('left','right')):
            issues.add('AXIS_EVIDENCE_REQUIRED')
        if cid.startswith('b02') and i and s['space']!=shots[i-1]['space'] and s['shot_type'] not in ('threshold','establishing'):
            issues.add('MISSING_TRANSITION')
        if cid.startswith('b03') and (not set(c['required_assets'])<=set(s.get('asset_refs',[])) or not present):
            issues.add('MISSING_BINDING')
        if c['require_sound_design'] and not all(s.get('sound_design',{}).get(k,'').strip() for k in ('speech','music','effects','ambience')):
            issues.add('MISSING_SOUND')
        tags=s.get('event_tags',[])
        if len(tags)>1:
            issues.add('AMBIGUOUS_EVENT')
        delta={}
        for domain,updates in s.get('ledger_delta',{}).items():
            if not isinstance(updates,dict):
                causal.add('INVALID_DELTA')
                continue
            for key,val in updates.items():
                name=domain+'.'+key
                if name not in vocab or val not in vocab[name]:
                    causal.add('UNKNOWN_STATE')
                delta[name]=val
        if not tags and delta:
            causal.add('UNDECLARED_TRANSITION')
        for tag in tags:
            if tag not in rules or tag in seen:
                issues.add('INVALID_EVENT')
                continue
            seen[tag]=i
            rule=rules[tag]
            value=' '.join(s.get(rule['field'],'').casefold().split())
            if not value or value in texts:
                issues.add('EMPTY_OR_REPEATED_EVENT')
            texts.add(value)
            if any(state.get(k)!=v for k,v in rule['pre'].items()) or delta!=rule['post']:
                causal.add('STATE_MISMATCH')
        state.update(delta)
    if not set(c['required_characters'])<=chars:
        issues.add('MISSING_CHARACTER')
    if cid.startswith('b04') and any(s['start_location']!=prev['end_location'] for prev,s in zip(shots,shots[1:])):
        issues.add('DISCONNECTED_TRAVEL')
    if cid.startswith('b04'):
        if shots[0]['start_location']!='shop' or shots[-1]['end_location']!='boat' or not any(
                s['shot_type'] in ('tracking','insert','cutaway') and s['start_location']!=s['end_location'] for s in shots):
            issues.add('MISSING_TRAVEL')
    for tag,r in rules.items():
        if tag not in seen:
            issues.add('MISSING_EVENT')
        other=r.get('must_precede')
        if other in seen and tag in seen and seen[tag]>=seen[other]:
            causal.add('CAUSAL_ORDER_VIOLATION')
    return result()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite')
    p.add_argument('--base-dir')
    p.add_argument('--output')
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument('--self-test',action='store_true')
    group.add_argument('--submissions')
    for name in ('strict','overwrite','json'):
        p.add_argument('--'+name,action='store_true')
    a=p.parse_args()
    if a.suite is None:
        src=Path(__file__).resolve().parents[1]/'benchmarks/v1/suite.json'
        base=Path(a.base_dir).resolve(strict=True) if a.base_dir else src.parent
    else:
        base,src=primary(a,'suite')
    suite=check(read_json(src),'suite')
    cases=sorted(suite['cases'],key=lambda c:c['case_id'])
    if len(cases)!=6 or len({c['case_id'] for c in cases})!=6:
        raise ValueError('invalid suite')
    for index,case in enumerate(cases,1):
        c=case['constraints']
        rules=c['required_events']
        ids={r['id'] for r in rules}
        if (not case['case_id'].startswith(f'b{index:02}_') or len(c['duration_range_s'])!=2
                or c['duration_range_s'][0]>c['duration_range_s'][1] or not rules
                or len(ids)!=len(rules) or c['min_shots']>c['max_shots']
                or any(r.get('must_precede',r['id']) not in ids for r in rules)):
            raise ValueError('invalid suite constraints')
    paths={src}
    def answers(folder):
        if folder.is_file():
            paths.add(folder)
            data=read_json(folder)
            if not isinstance(data,dict):
                raise ValueError('expected case mapping')
            return data
        if not folder.is_dir():
            raise ValueError('missing submission directory')
        data={}
        for case in cases:
            cid=case['case_id']
            f=safe_rel_path(folder,cid+'.json')
            paths.add(f)
            if f.exists():
                data[cid]=read_json(f)
        return data
    submissions=answers(safe_rel_path(src.parent,'reference') if a.self_test else safe_rel_path(base,a.submissions))
    rows=[score(c,submissions.get(c['case_id']),a.strict) for c in cases]
    passed=sum(row['passed'] for row in rows)
    result=dict(suite_version=suite['suite_version'],cases_total=6,cases_passed=passed,
                score_pct=round(100*passed/6,2),scoring_scope='deterministic_structural_and_causal_only',
                artistic_quality_scored=False,semantic_truth_verified=False,results=rows)
    ok=passed==6
    if a.self_test:
        traps=answers(safe_rel_path(src.parent,'traps'))
        checks=[]
        for case in cases:
            cid=case['case_id']
            row=score(case,traps.get(cid),a.strict)
            caught=cid in traps and case['expected_trap'] in row['anti_gaming_violations']+row['causal_violations']
            checks.append(dict(case_id=cid,caught=caught,expected=case['expected_trap']))
            ok=ok and caught
        result.update(self_test_passed=ok,traps=checks)
    if a.output:
        dst=safe_rel_path(base,a.output,allow_exts=('.json',))
        if dst in paths:
            raise ValueError('PATH_ESCAPE')
        publish(dst,canonical_json_dumps(result).encode(),a.overwrite)
    return result,int(not ok)


if __name__=='__main__':
    sys.exit(cli(main))
