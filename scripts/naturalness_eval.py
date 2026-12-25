#!/usr/bin/env python3
"""Prepare anonymous human-readable naturalness cases and summarize external reviews.

No model execution, automatic rewriting, simulated human reviews or external
network access. Private arm mapping is kept outside the review packet.
"""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import random
import secrets
import statistics

try:
    from .blind_eval import prepare as hide_arms
except ImportError:
    from blind_eval import prepare as hide_arms

DIMS=(
    'readability', 'flow', 'register', 'voice', 'information_density',
    'organic_structure', 'editorial_residue'
)
ARMS={'A','B','C'}


def read_jsonl(path: Path) -> list[dict]:
    results=[]
    for line_no,line in enumerate(path.read_text(encoding='utf-8').splitlines(),start=1):
        if not line.strip():
            continue
        try:
            record=json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f'Invalid JSON at {path}:{line_no}: {exc}') from exc
        if not isinstance(record,dict):
            raise ValueError(f'Expected object at {path}:{line_no}')
        results.append(record)
    return results


def write_jsonl(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(''.join(json.dumps(x,ensure_ascii=False)+'\n' for x in rows),encoding='utf-8')


def prepare_pack(cases: list[dict],outputs: list[dict],seed: int | None=None, *, four_arms: bool=False, two_arms: bool=False) -> tuple[list[dict],list[dict]]:
    """Return public blinded samples plus a private arm mapping."""
    if two_arms and four_arms:
        raise ValueError('Choose one design')
    expected = {'A','B'} if two_arms else ARMS | {'D'} if four_arms else ARMS
    by_case={}
    for row in cases:
        cid=row.get('case_id')
        if not isinstance(cid,str) or not cid.strip() or cid in by_case:
            raise ValueError('Cases require unique, nonempty case_id')
        if not isinstance(row.get('source_text'),str):
            raise ValueError(f'Missing source_text for {cid}')
        by_case[cid]=row['source_text']

    by_group=defaultdict(set)
    for row in outputs:
        cid, arm, run = row.get('case_id'), row.get('arm'), row.get('run_id')
        if cid not in by_case:
            raise ValueError(f'Unknown case ID: {cid}')
        if arm not in expected:
            raise ValueError(f'Unexpected arm for {cid}: {arm}')
        if not isinstance(run,str) or not run.strip():
            raise ValueError(f'Missing run_id for {cid}')
        if not isinstance(row.get('text'),str) or not row['text'].strip():
            raise ValueError(f'Invalid text for {cid}')
        by_group[(cid,run)].add(arm)
    if not outputs:
        raise ValueError('No model outputs provided')
    if set(by_case) != {cid for cid,_ in by_group}:
        raise ValueError('At least one source case is missing all outputs')
    for group,observed in by_group.items():
        if observed != expected:
            raise ValueError(f'Incomplete output group for {group}: {sorted(observed)}')

    # Private random seed must not be shared with reviewers.
    actual_seed=secrets.randbits(62) if seed is None else seed
    raw_public,key=hide_arms(outputs,seed=actual_seed)
    public=[]
    for entry in raw_public:
        public.append({
            'case_id':entry['case_id'],
            'variant_id':entry['variant_id'],
            'source_text':by_case[entry['case_id']],
            'edited_text':entry.pop('text'),
        })
    # hide_arms() shuffles the input order; prevent implicit arm order per case.
    rng=random.Random(actual_seed ^ 0xC6A4A793)
    rng.shuffle(public)
    if two_arms or four_arms:
        for row in key:
            row['design'] = 'AB' if two_arms else 'ABCD'
    return public,key


def blank_review_rows(public: list[dict],reviewer_id: str) -> list[dict]:
    return [{
        'variant_id':row['variant_id'],
        'reviewer_id':reviewer_id,
        'reviewer_kind':'human',
        'scores':{dim:None for dim in DIMS},
        'material_harm':None,
        'review_notes':''
    } for row in public]


def score_reviews(reviews:list[dict], key:list[dict], min_reviewers:int=2) -> dict:
    """Describe supplied human reviews; never assert reviewer independence."""
    if min_reviewers<2:
        raise ValueError('At least two reviewers are required')
    lookup={}
    designs = {row.get('design','ABC') for row in key}
    if len(designs) != 1 or not designs <= {'AB','ABC','ABCD'}:
        raise ValueError('Missing or mixed study designs')
    expected = set(next(iter(designs)))
    groups = defaultdict(list)
    for row in key:
        vid=row.get('variant_id')
        if vid in lookup or not vid:
            raise ValueError('Duplicate or invalid variant_id in private mapping')
        if row.get('arm') not in expected:
            raise ValueError('Invalid arm in private mapping')
        lookup[vid]=row
        groups[row.get('case_id'),row.get('run_id')].append(row['arm'])
    if any(sorted(group) != sorted(expected) for group in groups.values()):
        raise ValueError('Private key lacks a complete set of arms')
    if not lookup:
        raise ValueError('Private mapping is empty')

    variants=defaultdict(list)
    identities=set()
    for row in reviews:
        vid=row.get('variant_id')
        if vid not in lookup:
            raise ValueError(f'Unknown variant_id: {vid}')
        rid=row.get('reviewer_id')
        if not isinstance(rid,str) or not rid.strip() or rid.strip()=='REPLACE_WITH_REVIEWER_ID':
            raise ValueError('Missing reviewer_id')
        if row.get('reviewer_kind')!='human':
            raise ValueError('Only declared human reviews can enter the human summary')
        identity=(vid,rid.strip())
        if identity in identities:
            raise ValueError(f'Duplicate review for variant/reviewer: {identity}')
        identities.add(identity)
        scores=row.get('scores')
        if not isinstance(scores,dict) or set(scores)!=set(DIMS):
            raise ValueError(f'Seven naturalness dimensions required: {vid}')
        for dim,val in scores.items():
            if val!='N/A' and (isinstance(val,bool) or not isinstance(val,(int,float)) or not 0<=val<=4):
                raise ValueError(f'Invalid {dim} score for {vid}: {val}')
        if all(x=='N/A' for x in scores.values()):
            raise ValueError(f'All dimensions N/A for {vid}')
        if not isinstance(row.get('material_harm'),bool):
            raise ValueError(f'material_harm must be boolean: {vid}')
        variants[vid].append(row)

    incomplete=[vid for vid in lookup if len(variants.get(vid,[]))<min_reviewers]
    by_arm=defaultdict(list)
    by_dim=defaultdict(lambda:defaultdict(list))
    harm=defaultdict(int)
    damaged=defaultdict(int)
    for vid,rows in variants.items():
        if len(rows)<min_reviewers:
            continue
        arm=lookup[vid]['arm']
        if any(row['material_harm'] for row in rows):
            harm[arm] += sum(row['material_harm'] for row in rows)
            damaged[arm] += 1
            continue
        vals=[]
        for row in rows:
            for dim,val in row['scores'].items():
                if val!='N/A':
                    vals.append(val)
                    by_dim[arm][dim].append(val)

        by_arm[arm].append(statistics.mean(vals))
    summary={}
    for arm in sorted(expected):
        values=by_arm.get(arm,[])
        summary[arm]={
            'complete_variants':len(values)+damaged[arm],
            'undamaged_variants_scored':len(values),
            'damaged_variants_excluded':damaged[arm],
            'mean_0_to_4':round(statistics.mean(values),3) if values else None,
            'material_harm_reports':harm.get(arm,0),
            'dimension_means':{
                dim:round(statistics.mean(by_dim[arm][dim]),3) if by_dim[arm][dim] else None
                for dim in DIMS
            }
        }
    total_harm=sum(harm.values())
    status='INCOMPLETE' if incomplete else ('COMPLETE_WITH_MATERIAL_HARM' if total_harm else 'DESCRIPTIVE_ONLY')
    return {
        'status':status,
        'expected_variants':len(lookup),
        'submitted_reviews':len(reviews),
        'material_harm_reports':total_harm,
        'hard_gate_passed':bool(not incomplete and total_harm == 0),
        'incomplete_variants':incomplete,
        'min_reviewers_per_variant':min_reviewers,
        'by_arm':summary,
        'disclaimer':'Reviewers self-declared human; identity, independence and sample cleanliness require external governance.'
    }


def main() -> int:
    parser=argparse.ArgumentParser(description='Naturalness blind-review preparation and scoring')
    sub=parser.add_subparsers(dest='command',required=True)
    prep=sub.add_parser('prepare')
    prep.add_argument('--cases',type=Path,required=True)
    prep.add_argument('--outputs',type=Path,required=True)
    prep.add_argument('--public',type=Path,required=True)
    prep.add_argument('--private-key',type=Path,required=True)
    prep.add_argument('--seed',type=int)
    designs=prep.add_mutually_exclusive_group()
    designs.add_argument('--two-arms',action='store_true',help='Require paired A/B for every case and run')
    designs.add_argument('--four-arms',action='store_true',help='Require A/B/C/D for every case and run')
    prep.add_argument('--reviewer-template',type=Path)
    score=sub.add_parser('score')
    score.add_argument('--reviews',type=Path,required=True)
    score.add_argument('--private-key',type=Path,required=True)
    score.add_argument('--min-reviewers',type=int,default=2)
    args=parser.parse_args()
    try:
        if args.command=='prepare':
            if args.public.resolve() == args.private_key.resolve() or args.public.resolve().parent == args.private_key.resolve().parent:
                raise ValueError('Public review packet and private mapping must be in separate directories')
            if args.reviewer_template and args.reviewer_template.resolve().parent == args.private_key.resolve().parent:
                raise ValueError('Review template must stay outside the private mapping directory')
            if args.reviewer_template and args.reviewer_template.resolve()==args.public.resolve():
                raise ValueError("Review template path cannot replace the packet")
            public,key=prepare_pack(read_jsonl(args.cases),read_jsonl(args.outputs),args.seed,four_arms=args.four_arms,two_arms=args.two_arms)
            write_jsonl(args.public,public)
            write_jsonl(args.private_key,key)
            if args.reviewer_template:
                write_jsonl(args.reviewer_template,blank_review_rows(public,'REPLACE_WITH_REVIEWER_ID'))
            result={'status':'PREPARED','variants':len(public),'public':str(args.public),'private_key':str(args.private_key),
                    'reviewer_template':str(args.reviewer_template) if args.reviewer_template else None,
                    'warning':'Generation and review are external; the private mapping must remain confidential.'}
        else:
            result=score_reviews(read_jsonl(args.reviews),read_jsonl(args.private_key),min_reviewers=args.min_reviewers)
    except (ValueError,OSError,KeyError) as exc:
        print(json.dumps({'status':'FAIL','error':str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
