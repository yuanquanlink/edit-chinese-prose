"""Minimal-necessary-change planning, with conservative paragraph recommendations.

It does not score authorship, rewrite text, or automatically delete content.
"""
from __future__ import annotations
import re
try:
    from .paragraph_value import analyze
    from .task_context import build_context, source_blocks, validate_context
except ImportError:
    from paragraph_value import analyze
    from task_context import build_context, source_blocks, validate_context


def plan(text: str, scope: str='DOCUMENT', genre: str='general', context: dict | None=None) -> dict:
    if context is None:
        if scope == 'DOCUMENT':
            allowed = None
        elif isinstance(scope, str) and re.fullmatch(r'P-\d+(?:\s*,\s*P-\d+)*', scope):
            allowed = [part.strip() for part in scope.split(',')]
        else:
            raise ValueError('Use DOCUMENT or explicit P-ids; an unresolved local scope cannot become a document-wide plan')
        context = build_context(text, genre=genre, allowed_blocks=allowed)
    else:
        validate_context(context, text)
        if scope != 'DOCUMENT':
            raise ValueError('Pass scope through the task context, not two competing scope definitions')
        genre = context['genre']
    if context['basis_kind'] == 'materials':
        return {'scope': context['scope'], 'status': 'MATERIALS_REQUIRE_ARGUMENT_PLAN',
                'decisions': [], 'task_context': context, 'revisit_after_edit': True,
                'automatically_modified': False,
                'notice': 'WRITE: organize supported findings, sources, gaps and the report question before drafting. Source paragraphs are not paragraphs to rewrite.'}
    source = {item['paragraph_id']: item for item in source_blocks(text)}
    review=analyze(text, genre=genre)
    decisions=[]
    for p in review['paragraphs']:
        tags={x['code'] for x in p['candidate_signals']}
        block = source[p['paragraph_id']]
        editable = context['policy']['may_rewrite_language'] and any(
            span['start'] <= block['start'] and block['end'] <= span['end']
            for span in context['allowed_ranges'])
        explicit_protection = any(span['start'] <= block['start'] and block['end'] <= span['end']
                                  for span in context['protected_ranges'])
        structural = p['kind'] in {'table','list','heading'}
        if not editable:
            label='PRESERVE_OUTSIDE_SCOPE'
        elif explicit_protection or p['protected'] or p['kind'] in {'protected_code','blockquote'}:
            label='PROTECT_OR_PRESERVE'
        elif 'EDITORIAL_RESIDUE' in tags:
            label='REVIEW_CHANNEL_SEPARATION'
        elif 'EXACT_REPETITION' in tags:
            label='POTENTIAL_MERGE_REQUIRES_REVIEW'
        elif tags & {'ABSTRACT_PHRASES','EMPTY_PREFACE','GENERIC_PREFACE','PROMOTIONAL_OVERSTATEMENT','SLOGAN_ENDING','VAGUE_EFFECT','CAUSAL_BRIDGE_REVIEW','ORDER_TO_RESULT_GAP'}:
            label='LOCAL_EDIT_CANDIDATE'
        elif structural:
            label='PROTECT_OR_PRESERVE'
        else:
            label='PRESERVE_BY_DEFAULT'
        decisions.append({'paragraph_id':p['paragraph_id'], 'action':label,
                          'line_start':p['line_start'],'line_end':p['line_end'],
                          'candidate_signals':sorted(tags),'auto_edit':False,
                          'scope_editable':bool(editable and not explicit_protection),
                          'preserve_structure':structural,
                          'fingerprint':p['fingerprint']})
    return {'scope':context['scope'],'status':'HEURISTIC_PLAN_ONLY', 'decisions':decisions,
            'task_context':context,
            'revisit_after_edit':True,'automatically_modified':False,
            'notice':'Deep is an available capability, not an instruction to rewrite every paragraph. Core claims cannot be removed under LANGUAGE_EDIT.'}
