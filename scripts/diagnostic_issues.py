"""One canonical issue list for compare, deliver, checkpoints and sessions.

Issues are conservative candidates, not a semantic proof. All pipelines use
this mapping so that a HIGH critical relation cannot turn into MEDIUM merely
because a different command consumed the diagnostic.
"""
from __future__ import annotations
import hashlib
import json


def canonical_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def digest(obj) -> str:
    return hashlib.sha256(canonical_json(obj).encode('utf-8')).hexdigest()


def collect_issues(diagnostic: dict) -> list[dict]:
    issues=[]

    def add(group, code, severity, excerpt, reason, *, detail=None):
        severity = severity if severity in {'HIGH','MEDIUM','SUGGESTION'} else 'MEDIUM'
        occurrence=sum(1 for item in issues if item['group']==group and item['code']==code)
        issues.append({'issue_id': digest({'group':group, 'code':code,'excerpt':str(excerpt),'occurrence':occurrence})[:20],
                       'group':group,'code':code,'severity':severity,
                       'excerpt':str(excerpt)[:260],'reason':str(reason),
                       'detail': detail or {}})

    integrity=diagnostic.get('integrity',{})
    if integrity.get('status') == 'REVIEW_REQUIRED':
        protected=any(v.get('removed') or v.get('added') for v in integrity.get('protected_literals',{}).values())
        add('CONTENT','INTEGRITY_DIFFERENCE_REVIEW','HIGH' if protected else 'MEDIUM',
            {'removed_numbers':integrity.get('removed_numeric_tokens',[]),
             'added_numbers':integrity.get('added_numeric_tokens',[]),
             'modality':integrity.get('modality_changes',{}),
             'protected_changes':protected},
            '核对数字、情态、期间及受保护内容变化；这只是差异候选。',detail={'protected_changes':protected})
    for candidate in diagnostic.get('semantic_gate',{}).get('candidates',[]):
        add('CONTENT',candidate.get('code','SEMANTIC_DELTA'),candidate.get('severity','MEDIUM'),
            candidate.get('after',candidate.get('output_excerpt','')),
            candidate.get('reason','核对原文语义变化。'),detail=candidate)
    for field in ('claim_scope_review','critical_relation_review'):
        for candidate in diagnostic.get(field,{}).get('candidates',[]):
            add('CONTENT',candidate.get('code','RELATION_CHANGE'),candidate.get('severity','MEDIUM'),
                candidate.get('output_excerpt',candidate.get('after','')),
                candidate.get('reason','核对事实来源或关系变化。'),detail=candidate)
    for candidate in (diagnostic.get('material_claim_review') or {}).get('candidates',[]):
        add('CONTENT',candidate.get('code','MATERIAL_CLAIM_REVIEW'),candidate.get('severity','MEDIUM'),
            candidate.get('output_excerpt',''),candidate.get('reason','核对主体、指标、报告期、单位和来源绑定。'),
            detail=candidate)
    for candidate in diagnostic.get('material_review_candidates',[]):
        add('CONTENT',candidate.get('code','MATERIALS_REVIEW'),
            'HIGH' if candidate.get('blocking') else 'MEDIUM',candidate.get('values',[]),
            candidate.get('reason','核对材料来源。'),detail=candidate)
    for candidate in diagnostic.get('editorial_residue_candidates',[]):
        add('READING',candidate.get('rule_id','EDITORIAL_RESIDUE'),'MEDIUM',candidate.get('preview',''),
            '编辑过程或内部备注可能进入正文。',detail=candidate)
    for candidate in diagnostic.get('reading_review_hints',{}).get('candidates',[]):
        add('READING',candidate.get('code','READING_HINT'),'SUGGESTION',candidate.get('excerpt',''),
            candidate.get('reason','按实际读者与场景检查表达。'),detail=candidate)
    for candidate in diagnostic.get('personal_rule_candidates',[]):
        add('READING',candidate['rule_id'],candidate.get('severity','MEDIUM'),
            candidate.get('excerpt',''),candidate.get('reason','核对明确个人写作约束；保留引文和受保护文本。'),
            detail=candidate)
    for warning in diagnostic.get('semantic_gate',{}).get('parsing_warnings',[]):
        add('CONTENT','SEMANTIC_PARSE_WARNING','MEDIUM',str(warning),'解析警告需要人工核对。')
    for warning in diagnostic.get('reading_review_hints',{}).get('parsing_warnings',[]):
        add('READING','READING_PARSE_WARNING','MEDIUM',str(warning),'阅读解析警告需要人工核对。')
    if diagnostic.get('task_scope',{}).get('status') not in (None,'WITHIN_SCOPE'):
        add('SCOPE','OUTSIDE_AUTHORIZED_SCOPE','HIGH',diagnostic['task_scope'].get('violations',[]),
            '范围外修改不可通过复核意见放行。')
    if diagnostic.get('status') == 'BLOCK_UNTIL_REVIEW' and not any(i['severity']=='HIGH' for i in issues):
        add('CONTENT','UNCLASSIFIED_HIGH_RISK','HIGH',diagnostic.get('status'),
            '诊断报告高风险但未归类；必须保守复核。')
    return issues
