"""Local, opt-in feedback capture. No rule changes are applied automatically.

Confirmation flags are caller attestations, not cryptographic proof of user consent.
"""
from __future__ import annotations
import json
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
try:
    from .revision_session import _verify
except ImportError:
    from revision_session import _verify

CATEGORIES={'OVER_EDIT','VOICE_DRIFT','FACT_CHANGE','CONDITION_DRIFT','STRUCTURE_DAMAGE','PREFERRED_EXPRESSION','OTHER'}


def record(directory:Path, category:str,note:str,block:int|None=None,user_confirmed:bool=False)->dict:
    directory=Path(directory)
    manifest,_,_=_verify(directory)
    if category not in CATEGORIES:raise ValueError('Unknown feedback category')
    if not note or len(note)>1000:raise ValueError('Feedback note must contain 1-1000 characters')
    if block is not None and block<=0:raise ValueError('Block must be positive')
    entry={'feedback_id':uuid4().hex[:12], 'revision':manifest['revision'],'category':category,
           'block':block,'note':note,'user_confirmed':user_confirmed,
           'collected_at_utc':datetime.now(timezone.utc).isoformat(),
           'status':'REGRESSION_CANDIDATE' if user_confirmed else 'UNCONFIRMED',
           'applied_as_global_rule':False}
    with (directory/'feedback.jsonl').open('a',encoding='utf-8') as f:
        f.write(json.dumps(entry,ensure_ascii=False)+'\n')
    return entry
