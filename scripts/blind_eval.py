#!/usr/bin/env python3
"""Blind review packager for genuine externally supplied model outputs.

Generation and scoring happen outside this script. The private mapping must be
stored in a separate directory with evaluator access restricted.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import random
from pathlib import Path


def prepare(rows: list[dict], seed: int = 20261112) -> tuple[list[dict], list[dict]]:
    unique=set()
    public=[]
    key=[]
    rng=random.Random(seed)
    positions=list(range(len(rows)))
    rng.shuffle(positions)
    for i in positions:
        r=rows[i]
        for required in ('case_id','arm','text','run_id'):
            if required not in r: raise ValueError(f'missing {required} at row {i+1}')
        identity=(r['case_id'],r['arm'],r['run_id'])
        if identity in unique: raise ValueError(f'duplicate model output {identity}')
        unique.add(identity)
        token=hashlib.sha256((str(seed)+'|'+str(i)+'|'+r['case_id']+'|'+r['arm']+'|'+r['run_id']).encode('utf-8')).hexdigest()[:12]
        variant='V-'+token
        public.append({'case_id':r['case_id'],'variant_id':variant,'text':r['text']})
        key.append({'case_id':r['case_id'],'variant_id':variant,'arm':r['arm'],
                    'run_id':r['run_id'],'model_version':r.get('model_version')})
    return public,key


def _read_jsonl(path: Path):
    rows=[]
    for line in path.read_text(encoding='utf-8').splitlines():
        if line.strip(): rows.append(json.loads(line))
    return rows


def _write_jsonl(path: Path, records: list[dict]):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in records),encoding='utf-8')


def main():
    p=argparse.ArgumentParser()
    p.add_argument('outputs',type=Path)
    p.add_argument('--public',type=Path,required=True)
    p.add_argument('--private-key',type=Path,required=True)
    p.add_argument('--seed',type=int,default=20261112)
    a=p.parse_args()
    if a.public.resolve().parent == a.private_key.resolve().parent:
        p.error('public and private key files must be in separate directories')
    rows=_read_jsonl(a.outputs)
    public,key=prepare(rows,a.seed)
    _write_jsonl(a.public,public)
    _write_jsonl(a.private_key,key)
    print(json.dumps({'status':'PASS','records':len(public),'public':str(a.public),
                      'private_key':str(a.private_key),
                      'warning':'The private mapping must never be provided to blinded reviewers or generation models.'},ensure_ascii=False))

if __name__=='__main__':main()
