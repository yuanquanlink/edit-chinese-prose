"""Offline point-in-time checks of a *supplied* evidence manifest.

A manifest is a caller assertion, not an authenticated exchange timestamp.
The checker can reject inconsistent dates, invalid excerpts and duplicate IDs;
real disclosure times/versions still require external source validation.
"""
from __future__ import annotations
from datetime import datetime
import hashlib
import re


def _when(x):
    if not isinstance(x,str): raise ValueError('Evidence timestamps must be ISO 8601 strings')
    try: dt=datetime.fromisoformat(x.replace('Z','+00:00'))
    except ValueError as exc: raise ValueError('Bad ISO evidence timestamp') from exc
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError('PIT timestamps must include a time zone offset')
    return dt


def _warning(code, key='', detail=''):
    return {'code':code,'item_id':key,'detail':detail}


def _candidate(code,key,excerpt,marker,reason,severity='HIGH',**extra):
    return {'code':code,'severity':severity,'source_excerpt':excerpt[:180],
        'output_excerpt':marker[:180], 'reason':reason,
        'proven_semantic_error':False,
        'issue_id':hashlib.sha256(f'{code}|{key}|{marker}'.encode()).hexdigest()[:16],**extra}


def inspect_manifest(source: str, draft: str, manifest: dict, *, task_as_of: str | None = None) -> dict:
    if not isinstance(manifest,dict) or not isinstance(manifest.get('items'),list):
        raise ValueError('PIT evidence manifest requires an items array')
    manifest_time=_when(manifest.get('as_of'))
    findings=[];warnings=[];seen=set()
    if task_as_of:
        if re.fullmatch(r'20\d{2}-\d{2}-\d{2}',task_as_of):
            try: requested_day=datetime.strptime(task_as_of,'%Y-%m-%d').date()
            except ValueError as exc: raise ValueError('Invalid task research date') from exc
            if requested_day != manifest_time.date():
                findings.append(_candidate('PIT_TASK_MANIFEST_CUTOFF_CONFLICT','task',str(task_as_of),
                    manifest['as_of'],'任务研究日期与证据清单的截止日期不同。'))
            task_time=None
        else:
            task_time=_when(task_as_of)
            if task_time != manifest_time:
                findings.append(_candidate('PIT_TASK_MANIFEST_CUTOFF_CONFLICT','task',task_as_of,
                    manifest['as_of'],'任务研究时刻与证据清单截止时刻不一致；统一时区后仍须完全一致。'))
    else: task_time=None
    for item in manifest['items']:
        if not isinstance(item,dict):raise ValueError('Each evidence item must be an object')
        key=str(item.get('id') or '').strip()
        available=_when(item.get('available_at'))
        excerpt=str(item.get('source_excerpt') or '')
        markers=item.get('claim_markers') or []
        if not key or not excerpt or not isinstance(markers,list) or not all(isinstance(x,str) and len(x)>=5 for x in markers):
            raise ValueError('Evidence item requires id, source_excerpt and markers of at least 5 characters')
        if key in seen:
            warnings.append(_warning('PIT_DUPLICATE_EVIDENCE_ID',key))
            findings.append(_candidate('PIT_DUPLICATE_EVIDENCE_ID',key,excerpt,key,
                '证据清单重复使用同一ID，来源版本可能被覆盖。'))
        seen.add(key)
        if excerpt not in source:
            warnings.append(_warning('EVIDENCE_EXCERPT_NOT_IN_SOURCE',key))
            findings.append(_candidate('PIT_INVALID_EVIDENCE_EXCERPT',key,excerpt,markers[0],
                '证据摘录在所提供来源文本中不存在，禁止把它当成已核实事实。'))
            continue
        # Enforce manifest cutoff and, independently, the actual requested
        # task cutoff. On date-only requests, a same-day item is ambiguous.
        later_than_manifest=available>manifest_time
        later_than_task=(available>task_time if task_time else
                         bool(task_as_of and available.date()>datetime.strptime(task_as_of,'%Y-%m-%d').date()))
        if task_as_of and task_time is None and available.date()==datetime.strptime(task_as_of,'%Y-%m-%d').date():
            warnings.append(_warning('PIT_SAME_DAY_PRECISION_REQUIRED',key,
                       'Date-only task cannot distinguish same-day pre/post publication'))
        if later_than_manifest or later_than_task:
            for marker in markers:
                if marker in draft:
                    code='PIT_MANIFEST_POST_CUTOFF_CLAIM'
                    findings.append(_candidate(code,key,excerpt,marker,
                        '这项证据晚于研究信息截止时点，必须核对是否发生未来信息泄漏。',
                        available_at=item['available_at'],as_of=task_as_of or manifest['as_of']))
                    break
    return {'status':'REVIEW_REQUIRED' if findings or warnings else 'NO_CANDIDATE_FOUND',
            'candidate_count':len(findings),
            'high_risk_count':sum(x['severity']=='HIGH' for x in findings),
            'candidates':findings,'manifest_warnings':warnings,
            'task_as_of':task_as_of,'manifest_as_of':manifest['as_of'],
            'notice':'Evidence manifest remains a reviewer assertion; only supplied time/marker relations are checked.'}
