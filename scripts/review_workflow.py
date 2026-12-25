"""Source-, task-, genre- and ruleset-bound editor review records.

The checkpoint does not certify semantics or authenticate the reviewer. Its
purpose is to prevent a review for one context/version from silently approving
another and to preserve risk severity across all delivery commands.
"""
from __future__ import annotations
import hashlib
try:
    from .delivery_integrity import inspect_delivery
    from .diagnostic_issues import collect_issues, digest
    from .checker_identity import checker_identity
except ImportError:
    from delivery_integrity import inspect_delivery
    from diagnostic_issues import collect_issues, digest
    from checker_identity import checker_identity


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def _reading_context(audience='', medium='written', purpose='', task_type='', genre='general'):
    return {'audience':audience, 'medium':medium, 'purpose':purpose, 'task_type':task_type, 'genre':genre}


def create_checkpoint(source: str, draft: str, *, source_role: str = 'ORIGINAL',
                      task_context: dict | None = None, audience: str = '',
                      medium: str = 'written', purpose: str = '', task_type: str = '',
                      evidence_manifest: dict | None = None, genre: str = 'general') -> dict:
    diagnostic=inspect_delivery(source,draft,source_role=source_role,task_context=task_context,
                                audience=audience,medium=medium,purpose=purpose,task_type=task_type,
                                evidence_manifest=evidence_manifest)
    issues=collect_issues(diagnostic)
    return {'schema_version':2,'status':'BLOCKED_SCOPE' if diagnostic['status']=='BLOCKED_SCOPE' else 'REVIEW_PENDING',
            'source_sha256':_sha(source),'draft_sha256':_sha(draft),
            'source_role':diagnostic['source_role'],
            'task_context_sha256':digest(task_context),
            'evidence_manifest_sha256':diagnostic.get('evidence_manifest_sha256'),
            'review_context':_reading_context(audience,medium,purpose,task_type,task_context.get('genre',genre) if task_context else genre),
            'checker_version':checker_identity(),
            'issue_digest':digest(issues),'issue_count':len(issues),'issues':issues,
            'diagnostic_status':diagnostic['risk_status'], 'risk_status':diagnostic['risk_status'],
            'release_state':'NOT_REVIEWED',
            'next_action':'对照来源完成内容复核，按读者场景完成阅读复核，处理每个候选；稿件或任务改变后重新检查。',
            'notice':'程序候选不是事实核定，也不是独立专业审核。'}


def complete_checkpoint(checkpoint: dict, source: str, draft: str, review_record: dict) -> dict:
    if (not isinstance(checkpoint,dict) or checkpoint.get('schema_version')!=2
        or checkpoint.get('source_sha256')!=_sha(source) or checkpoint.get('draft_sha256')!=_sha(draft)):
        raise ValueError('Source/draft differs or checkpoint format is obsolete; rerun review-check')
    if checkpoint.get('checker_version')!=checker_identity():
        raise ValueError('Checker rules changed; rerun review-check')
    if checkpoint['status']=='BLOCKED_SCOPE':
        raise ValueError('Scope violation must be fixed; review notes cannot override it')
    if not isinstance(review_record,dict):
        raise ValueError('Review decision file must be a JSON object')
    content=review_record.get('content_review');reading=review_record.get('reading_review')
    if not isinstance(content,dict) or content.get('completed') is not True or len(str(content.get('note','')).strip())<8:
        raise ValueError('Complete a specific content/source review')
    if not isinstance(reading,dict) or reading.get('completed') is not True or len(str(reading.get('note','')).strip())<8:
        raise ValueError('Complete a specific reader/genre review')
    decision_list=review_record.get('issue_decisions',[])
    if not isinstance(decision_list,list):raise ValueError('issue_decisions must be a list')
    ids={i['issue_id'] for i in checkpoint['issues']}
    decisions={}
    for item in decision_list:
        if not isinstance(item,dict) or item.get('issue_id') not in ids:raise ValueError('Unknown review issue ID')
        if item['issue_id'] in decisions:raise ValueError('Duplicate review issue ID')
        if item.get('resolution') not in {'ACCEPTED_WITH_CONTEXT','FALSE_POSITIVE'} or len(str(item.get('note','')).strip())<8:
            raise ValueError('Each issue requires explicit resolution and explanatory note')
        decisions[item['issue_id']]=item
    if missing:=ids-set(decisions):
        raise ValueError(f'Unresolved review candidates: {len(missing)}')
    if checkpoint['source_role']=='MATERIALS' and draft.strip():
        traces=review_record.get('source_traces')
        if not isinstance(traces,list) or not traces:raise ValueError('WRITE requires source_traces')
        for trace in traces:
            if not isinstance(trace,dict) or not trace.get('source_excerpt') or not trace.get('draft_excerpt'):
                raise ValueError('Each source trace requires source_excerpt and draft_excerpt')
            if trace['source_excerpt'] not in source or trace['draft_excerpt'] not in draft:
                raise ValueError('A source trace is not present in the exact texts')
        # Numeric source traces are assertions too. Require recognized numeric
        # facts to agree where both excerpts contain structured claims;
        # unrelated or reversed matches may not be silently documented as
        # supporting evidence. Narrative-only traces still need human review.
        try:
            from .material_provenance import inspect_material_claims, extract_claims
        except ImportError:
            from material_provenance import inspect_material_claims, extract_claims
        for trace in traces:
            src_claims=[x for x in extract_claims(trace['source_excerpt']) if x['metric']]
            out_claims=[x for x in extract_claims(trace['draft_excerpt']) if x['metric']]
            if src_claims and out_claims:
                aligned=inspect_material_claims(trace['source_excerpt'],trace['draft_excerpt'])
                if aligned['candidates'] or aligned['covered_output_claims'] < len(out_claims):
                    raise ValueError('Source trace misattributes a structured numeric claim; revise source mapping')
        # Every recognized numeric claim in the full draft must be represented
        # in at least one source trace. This is coverage, NOT certified truth.
        full_claims=[x for x in extract_claims(draft) if x['metric']]
        for claim in full_claims:
            if not any(claim['source_excerpt'] in t['draft_excerpt'] for t in traces):
                raise ValueError('Untraced structured output claim: '+claim['source_excerpt'][:90])
    else:traces=[]
    high=[i['issue_id'] for i in checkpoint['issues'] if i['severity']=='HIGH']
    status='HIGH_RISK_REVIEW_DOCUMENTED' if high else 'REVIEW_RECORDED'
    result = {'schema_version':2,'status':status, 'release_state':status,
            'source_sha256':_sha(source),'draft_sha256':_sha(draft),
            'source_role':checkpoint['source_role'],
            'task_context_sha256':checkpoint['task_context_sha256'],
            'evidence_manifest_sha256':checkpoint['evidence_manifest_sha256'],
            'review_context':checkpoint['review_context'],
            'checker_version':checkpoint['checker_version'],
            'issue_digest':checkpoint['issue_digest'],'risk_status':checkpoint['risk_status'],
            'content_review':content,'reading_review':reading,
            'issue_decisions':decision_list,'source_traces':traces,
            'remaining_high_risk_candidates':high,
            'notice':('HIGH warning recorded, but professional release decision has not been made.' if high
                      else 'Editor-attested completion; software has not proved truth or naturalness.')}
    # This detects accidental/post-processing changes to a local record. It is
    # NOT an authenticated reviewer signature; an actor who can rewrite the
    # record and checksum can still forge it. Real approvals belong upstream.
    result['record_digest'] = digest(result)
    return result


def validate_completed_record(record: dict, source: str, draft: str,
                              evidence_manifest: dict | None = None, *,
                              task_context: dict | None = None,
                              source_role: str | None = None,
                              audience: str = '', medium: str = 'written',
                              purpose: str = '', task_type: str = '', genre: str = 'general') -> dict:
    if not isinstance(record,dict) or record.get('schema_version')!=2:
        raise ValueError('Legacy review record lacks current context binding; regenerate')
    if record.get('checker_version')!=checker_identity():
        raise ValueError('Review was made using a different checker/ruleset version')
    if record.get('source_sha256')!=_sha(source) or record.get('draft_sha256')!=_sha(draft):
        raise ValueError('Review record is stale for source or draft')
    if record.get('task_context_sha256')!=digest(task_context):
        raise ValueError('Task authorization, scope, source basis or task revision differs')
    resolved_genre=task_context.get('genre',genre) if task_context else genre
    if record.get('review_context')!=_reading_context(audience,medium,purpose,task_type,resolved_genre):
        raise ValueError('Audience, medium, purpose or task type differs from reviewed task')
    if record.get('evidence_manifest_sha256')!=(digest(evidence_manifest) if evidence_manifest else None):
        raise ValueError('Evidence manifest changed or was omitted')
    expected_role = source_role or ('MATERIALS' if task_context and task_context.get('basis_kind')=='materials' else record.get('source_role'))
    if record.get('source_role')!=expected_role:
        raise ValueError('Source role differs from reviewed task')
    fresh=create_checkpoint(source,draft,source_role=expected_role,task_context=task_context,
                            evidence_manifest=evidence_manifest,
                            audience=audience,medium=medium,purpose=purpose,task_type=task_type,genre=resolved_genre)
    if record.get('issue_digest')!=fresh['issue_digest'] or record.get('risk_status')!=fresh['risk_status']:
        raise ValueError('Current checks disagree with the completed record; rerun review-check')
    if record.get('status') not in {'REVIEW_RECORDED','HIGH_RISK_REVIEW_DOCUMENTED'}:
        raise ValueError('Review record is incomplete')
    if record['status']=='REVIEW_RECORDED' and any(x['severity']=='HIGH' for x in fresh['issues']):
        raise ValueError('High-risk issue cannot be downgraded to standard review complete')
    # Revalidate *every* decision, both review completion flags, all source
    # traces and the exact status on use.  Checking only the outer hashes let
    # callers blank the review contents after completion.
    for key in ('content_review','reading_review','issue_decisions','source_traces'):
        if key not in record:
            raise ValueError(f'Completed review record missing {key}')
    verified = complete_checkpoint(fresh, source, draft, {
        'content_review': record['content_review'],
        'reading_review': record['reading_review'],
        'issue_decisions': record['issue_decisions'],
        'source_traces': record['source_traces'],
    })
    if record.get('record_digest') != digest({k:v for k,v in record.items() if k!='record_digest'}):
        raise ValueError('Completed review record checksum mismatch or legacy unsealed record')
    if record != verified:
        raise ValueError('Completed review record fields differ from the validated checkpoint')
    return record
