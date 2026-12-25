#!/usr/bin/env python3
"""Validate the benchmark inventory and summarize independently supplied score records.

This program does not call a model and does not fabricate model outputs or ratings.
"""
from __future__ import annotations
import argparse, json, collections, statistics, sys
from pathlib import Path

SCORES = ("factual_integrity","semantic_integrity","edit_precision","expression_quality","voice_preservation","domain_accuracy","structure_completeness")


def load_jsonl(path: Path):
    rows=[]
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(),1):
        if line.strip():
            try: rows.append(json.loads(line))
            except json.JSONDecodeError as e: raise ValueError(f"{path}:{line_no}: {e}") from e
    return rows


def validate_inventory(root: Path):
    sources=[("DEV",root/"dev-40.jsonl",40),("GOLDEN",root/"golden-20.jsonl",20),("HOLDOUT",root/"holdout/inputs-20.jsonl",20)]
    ids=set(); summaries={}; all_rows=[]
    for split,path,count in sources:
        rows=load_jsonl(path)
        if len(rows)!=count: raise ValueError(f"{split}: expected {count} cases, got {len(rows)}")
        for row in rows:
            if row["case_id"] in ids: raise ValueError(f"duplicate ID {row['case_id']}")
            if row.get("split")!=split: raise ValueError(f"wrong split: {row['case_id']}")
            if split=="HOLDOUT" and any(key in row for key in ("expected_actions","expected_findings","protected_content","forbidden_actions")):
                raise ValueError("holdout input contains answer material")
            ids.add(row["case_id"])
        summaries[split]=len(rows); all_rows.extend(rows)
    if len(ids)!=80:raise ValueError("inventory must have 80 unique IDs")
    return {"status":"PASS","total":len(ids),"split_counts":summaries,"categories":dict(collections.Counter(x['category'] for x in all_rows)),"holdout_status":"EXPOSED_REQUIRES_REPLACEMENT"}


def summarize_reviews(path: Path):
    rows=load_jsonl(path)
    if not rows:raise ValueError("no review records supplied")
    scored=[]; arms=collections.defaultdict(list); failures=collections.Counter(); seen=set()
    for r in rows:
        for key in ("case_id","model_arm","model_version","run_id","reviewer_id","scores","critical_failures"):
            if key not in r:raise ValueError(f"missing {key}")
        identity=(r['case_id'],r['model_arm'],r['run_id'],r['reviewer_id'])
        if identity in seen:raise ValueError(f"duplicate review record {identity}")
        seen.add(identity)
        for dim,value in r['scores'].items():
            if dim not in SCORES: raise ValueError(f"unknown score {dim}")
            if value!="N/A" and (isinstance(value,bool) or not isinstance(value,(int,float)) or value<0 or value>4):
                raise ValueError(f"invalid score {dim}: {value}")
        if set(r['scores'])!=set(SCORES):raise ValueError("all seven dimensions required")
        vals=[v for v in r['scores'].values() if v!="N/A"]
        if not vals:raise ValueError("record contains no scored dimensions")
        mean=statistics.mean(vals)
        arms[r['model_arm']].append(mean)
        failures[r['model_arm']]+=len(r['critical_failures'])
    return {"status":"USER_SUPPLIED_REVIEWS","records":len(rows),"by_arm":{arm:{"n":len(v),"mean_0_to_4":round(statistics.mean(v),3),"critical_failures":failures[arm]} for arm,v in arms.items()},"warning":"No blind-review status is implied by this calculation."}


def main():
    p=argparse.ArgumentParser()
    sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("validate");q.add_argument("--benchmark",type=Path,default=Path(__file__).resolve().parents[1]/"benchmark")
    q=sub.add_parser("score");q.add_argument("reviews",type=Path)
    a=p.parse_args()
    try: result=validate_inventory(a.benchmark) if a.command=="validate" else summarize_reviews(a.reviews)
    except Exception as e: print(json.dumps({"status":"FAIL","error":str(e)},ensure_ascii=False));return 2
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0

if __name__=="__main__":raise SystemExit(main())
