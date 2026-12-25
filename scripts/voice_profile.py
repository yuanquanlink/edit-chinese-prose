"""Validate provenance of author samples without inferring or inventing a voice."""
from __future__ import annotations
from collections import Counter
from pathlib import Path
import json
import re
import unicodedata
from collections import defaultdict

GENRES = {'finance', 'academic', 'public', 'general', 'business', 'technical'}


def validate_profile(data: dict) -> dict:
    """Legacy metadata inventory only. Count submitted records, not distinct works.
    Use scoped_profile for readiness, selection and every user-facing result.
    """
    if not isinstance(data, dict) or not isinstance(data.get('samples'), list):
        raise ValueError('profile requires a samples array')
    eligible = []
    rejected = []
    genres = Counter()
    for i, sample in enumerate(data['samples']):
        if not isinstance(sample, dict):
            raise ValueError(f'sample at index {i} must be an object')
        sid = str(sample.get('sample_id') or f'row-{i}')
        reasons = []
        genre = sample.get('genre')
        if not isinstance(genre,str) or genre not in GENRES:
            reasons.append('genre_unrecognized')
        if sample.get('authorship') != 'user_original':
            reasons.append('authorship_unverified')
        if sample.get('user_confirmed') is not True:
            reasons.append('user_confirmation_missing')
        if sample.get('edited_by_model') is not False:
            reasons.append('model_edit_history_unknown_or_present')
        if not isinstance(sample.get('text'), str) or not sample['text'].strip():
            reasons.append('empty_sample')
        if reasons:
            rejected.append({'sample_id': sid, 'reasons': reasons})
        else:
            eligible.append({'sample_id': sid, 'genre': genre, 'chars': len(sample['text'])})
            genres[genre] += 1
    total = sum(x['chars'] for x in eligible)
    # Readiness to *start* calibration does not imply an approved voice model.
    readiness = 'SAMPLES_READY_FOR_HUMAN_CALIBRATION' if len(eligible) >= 3 and total >= 1200 else 'UNCALIBRATED'
    return {
        'profile_id': data.get('profile_id', 'unknown'),
        'status': readiness,
        'eligible_count': len(eligible),
        'rejected_count': len(rejected),
        'verified_text_characters': total,
        'eligible_by_genre': dict(genres),
        'rejected_samples': rejected,
        'voice_quality_validated': False,
        'inventory_only': True,
        'notice': 'Legacy raw intake count. Use scoped_profile for distinct samples in one context. No voice match verified.'
    }



def _key(value):
    if not isinstance(value,str):
        return ''
    return unicodedata.normalize('NFKC',value).strip().casefold()


def _normalized(text):
    return re.sub(r'[\W_\u200b-\u200d\ufeff]+','', _key(text))


def scoped_profile(data, *, genre=None, medium=None, audience=None, author=None):
    """Compare only distinct, attested samples fitting the requested context.
    No snippets or per-author style scores are returned.
    """
    if genre is not None and genre not in GENRES:
        raise ValueError('Unrecognized target genre')
    wanted=tuple(_key(x) for x in [genre,medium,audience,author])
    if any(value is not None and not norm for value,norm in zip((genre,medium,audience,author),wanted)):
        raise ValueError('Target fields cannot be empty')
    inventory=validate_profile(data)
    rows=data['samples']
    ids=[_key(str(x.get('sample_id') or '')) for x in rows]
    counts=Counter(ids)
    out,styles,others=[],[],[]
    groups=defaultdict(list)
    # Link versions before filtering. A label change must not silently
    # legitimize the same text when the user requests only one context.
    roots={}
    def root(tag):
        roots.setdefault(tag,tag)
        while roots[tag]!=tag:
            roots[tag]=roots[roots[tag]]
            tag=roots[tag]
        return tag
    conflicts=defaultdict(set)
    candidates=[]
    default_author=_key(data.get('author_id')) or 'user'
    def skip(i,sid,reasons):
        out.append(dict(row=i+1,sample_id=sid,reasons=reasons))
    for i,row in enumerate(rows):
        sid=str(row.get('sample_id') or '').strip()
        body=row.get('text')
        if not ids[i] or counts[ids[i]]>1:
            skip(i,sid,['missing_or_ambiguous_id'])
            continue
        if not isinstance(body,str) or not _normalized(body):
            skip(i,sid,['empty_sample'])
            continue
        if any(row.get(k) is not None and not isinstance(row.get(k),str)
               for k in ('genre','medium','audience','author_id','role','use','source_type')):
            skip(i,sid,['invalid_metadata'])
            continue
        style=any(_key(row.get(k)) in ('style_reference','style_only','reference') for k in ('role','use','source_type','authorship'))
        group=(_key(row.get('genre')),_key(row.get('medium')),_key(row.get('audience')),_key(row.get('author_id')) or default_author)
        mismatch=[k for k,val,req in zip(('genre','medium','audience','author'),group,wanted) if req and req!=val]
        if style:
            if row.get('user_confirmed') is not True:
                skip(i,sid,['reference_not_confirmed'])
            elif mismatch:
                others.append(dict(sample_id=sid,fields=mismatch))
            else:
                styles.append(sid)
            continue
        bad=validate_profile({'samples':[row]})['rejected_samples']
        if bad:
            skip(i,sid,bad[0]['reasons'])
            continue
        work=_key(str(row.get('work_id') or ''))
        clean=_normalized(body)
        tag=('text',clean)
        root(tag)
        if work:
            roots[root(('work',work))]=root(tag)
        candidates.append((i,sid,tag,group,mismatch))
    for _,_,tag,group,_ in candidates:
        conflicts[root(tag)].add(group)
    seen=set()
    for i,sid,tag,group,mismatch in candidates:
        identity=root(tag)
        if len(conflicts[identity])>1:
            skip(i,sid,['conflicting_context'])
        elif mismatch:
            others.append(dict(sample_id=sid,fields=mismatch))
        elif identity in seen:
            skip(i,sid,['duplicate_text_or_work'])
        else:
            seen.add(identity)
            groups[group].append((sid,len(tag[1])))
    keep=[]
    for group,chosen in groups.items():
        if not chosen:continue
        nchars=sum(n for _,n in chosen)
        keep.append(dict(genre=group[0],medium=group[1] or None,audience=group[2] or None,
                         author_id=group[3],sample_ids=[i for i,_ in chosen],
                         distinct_samples=len(chosen),content_chars=nchars,
                         ready_for_manual_review=len(chosen)>=3 and nchars>=1200))
    ready=[x for x in keep if x['ready_for_manual_review']]
    return dict(profile_id=inventory['profile_id'],
                status='SAMPLES_READY_FOR_HUMAN_CALIBRATION' if len(keep)==len(ready)==1 else 'UNCALIBRATED',
                eligible_count=sum(x['distinct_samples'] for x in keep),
                eligible_by_genre=dict(Counter(x['genre'] for x in keep for _ in x['sample_ids'])),
                verified_text_characters=sum(x['content_chars'] for x in keep),
                groups=keep,select_context=len(keep)>1,style_reference_ids=styles,
                rejected_count=len(out),rejected_samples=out,other_context=others,
                voice_quality_validated=False,
                notice='只核对填报的来源、去重和场合。候选组需逐篇阅读，不能自动确认亲笔身份或文风。认可的参考稿只供本次借鉴。')


def load_and_validate(path: Path, **filters) -> dict:
    return scoped_profile(json.loads(path.read_text(encoding='utf-8')),**filters)
