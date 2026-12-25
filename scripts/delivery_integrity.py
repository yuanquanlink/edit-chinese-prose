"""Conservative editorial residue detection; never deletes user content automatically."""
from __future__ import annotations
import re
import json
import hashlib
from pathlib import Path
try:
    from .document_spans import mask_text, location
    from .integrity_diff import inspect, NUMBER
    from .numeric_provenance import compare_material_numbers
    from .material_provenance import inspect_material_claims as inspect_structured_materials
    from .semantic_gate import inspect as inspect_semantics, inspect_material_claims
    from .claim_guard import inspect_claim_scope
    from .cross_domain_guard import inspect_critical_relations
    from .rhetorical_audit import inspect_segmented_reading
    from .personal_rule_gate import inspect_personal_patterns
    from .diagnostic_issues import digest
except ImportError:
    from document_spans import mask_text, location
    from integrity_diff import inspect, NUMBER
    from numeric_provenance import compare_material_numbers
    from material_provenance import inspect_material_claims as inspect_structured_materials
    from semantic_gate import inspect as inspect_semantics, inspect_material_claims
    from claim_guard import inspect_claim_scope
    from cross_domain_guard import inspect_critical_relations
    from rhetorical_audit import inspect_segmented_reading
    from personal_rule_gate import inspect_personal_patterns
    from diagnostic_issues import digest

# Anchored markers, intentionally narrow to avoid flagging legitimate research prose.
LEAK_PATTERNS = [
    ('EDITORIAL_SECTION', re.compile(r'^\s{0,3}(?:#{1,6}\s*)?(?:审校意见|编辑说明|修改记录|Editorial Findings|内部备注)\s*[：:]?', re.I | re.M)),
    ('ASSISTANT_PREFACE', re.compile(r'^\s*(?:以下是修改后的|以下为润色后的|我已经为你润色)[^\n。]{0,45}', re.M)),
    ('DEMO_RESIDUE', re.compile(r'^\s*(?:说明[：:]\s*)?本案例为合成演示[^\n]{0,120}', re.M)),
    ('TOOL_NARRATION', re.compile(r'^\s*(?:工具输出|模型自评|本轮评分|系统提示)[：:][^\n]*', re.M)),
    ('EDITORIAL_POSITION_NARRATION', re.compile(r'(?:^|[。！？]\s*)(?:原稿|原文)对[^。！？\n]{1,45}?(?:保持|持有|表达|给出)[^。！？\n]{0,20}?(?:判断|态度|观点)', re.M)),
]

_TEXT_ANALYSIS_CONTEXT = re.compile(r'(?:本文|本节|本研究|本段)(?:分析|研究|比较|讨论)(?:原稿|原文|两稿|两篇|措辞|语气|文本|修辞)|(?:语言|修辞|文体|措辞|语气)分析')


def find_residue(final_text: str) -> list[dict]:
    visible, _, _ = mask_text(final_text)
    findings = []
    for rule_id, pattern in LEAK_PATTERNS:
        for m in pattern.finditer(visible):
            if rule_id == 'EDITORIAL_POSITION_NARRATION':
                boundary = visible.rfind('\n\n', 0, m.start())
                paragraph_start = 0 if boundary < 0 else boundary + 2
                paragraph_end = visible.find('\n\n', m.end())
                paragraph = visible[paragraph_start:paragraph_end if paragraph_end >= 0 else len(visible)]
                if _TEXT_ANALYSIS_CONTEXT.search(paragraph):
                    continue
            line, col = location(final_text, m.start())
            findings.append({'rule_id': rule_id, 'line': line, 'column': col,
                             'preview': final_text[m.start():m.end()][:100]})
    return sorted(findings, key=lambda x: (x['line'], x['column']))


def inspect_delivery(original: str, final_text: str, findings_text: str | None = None,
                     *, source_role: str | None = None, task_context: dict | None = None,
                     audience: str = '', medium: str = 'written', purpose: str = '', task_type: str = '',
                     evidence_manifest: dict | None = None, check_task_scope: bool = True) -> dict:
    """Diagnose a revision or a newly drafted report against its actual basis.

    Materials can be selected and reorganized. They are not a prior draft whose
    every word/number must occur in the report. Source-to-claim verification
    remains a separate model/editor responsibility and is never certified here.
    """
    expected_role = 'MATERIALS' if task_context and task_context.get('basis_kind') == 'materials' else 'ORIGINAL'
    if source_role is not None and not isinstance(source_role, str):
        raise ValueError('source_role must be ORIGINAL or MATERIALS')
    source_role = source_role.upper() if source_role is not None else expected_role
    if source_role not in {'ORIGINAL', 'MATERIALS'}:
        raise ValueError('source_role must be ORIGINAL or MATERIALS')
    if task_context is not None and source_role != expected_role:
        raise ValueError('Source role conflicts with the task context')
    material_candidates = []
    material_claim_review = None
    if source_role == 'MATERIALS':
        material_claim_review = inspect_structured_materials(original, final_text)
        derived_tokens = [i['draft']['raw_number'] for i in material_claim_review['derived']]
        converted_tokens = [i['draft']['raw_number'] for i in material_claim_review['matched']
                            if i['draft']['raw_number'] != i['source']['raw_number']]
        integrity = compare_material_numbers(original,final_text,
                         derived_tokens=derived_tokens,converted_tokens=converted_tokens)
        unmatched = integrity['unmatched_output_numeric_tokens']
        semantics = inspect_material_claims(original, final_text)
        material_candidates.append({
            'code': 'MATERIAL_SOURCE_REVIEW', 'blocking': False,
            'reason': 'Trace each material claim to its source; verify attribution, evidence strength, definitions, derived values and limitations.',
            'proven_semantic_error': False,
        })
        if unmatched:
            material_candidates.append({
                'code': 'UNMATCHED_MATERIAL_NUMBERS', 'blocking': True,
                'values': unmatched,
                'reason': 'Output numbers were not found literally in materials; verify any conversion, calculation, date or numbering in context.',
                'proven_semantic_error': False,
            })
    else:
        integrity = inspect(original, final_text)
        semantics = inspect_semantics(original, final_text)
    residue = find_residue(final_text)
    claim_scope = inspect_claim_scope(original, final_text, materials=(source_role == 'MATERIALS'))
    cross_domain = inspect_critical_relations(original, final_text, materials=(source_role == 'MATERIALS'),
                                              as_of=task_context.get('as_of') if task_context else None,
                                              evidence_manifest=evidence_manifest)
    reading = inspect_segmented_reading(final_text, audience=audience, medium=medium, purpose=purpose, task_type=task_type)
    # Explicit user-confirmed pattern rules apply to authored text, not code,
    # protected citations or automatically rewritten source passages. A hit is
    # reported for contextual disposition, never auto-deleted.
    personal=inspect_personal_patterns(final_text)
    external_comments = bool(findings_text and findings_text.strip())
    needs_review = integrity['status'] == 'REVIEW_REQUIRED' or bool(residue) or semantics['status'] not in {'NO_CANDIDATE_FOUND', 'NOT_APPLICABLE_MATERIALS'} or bool(material_candidates) or claim_scope['candidate_count'] > 0 or cross_domain['candidate_count'] > 0 or reading['candidate_count'] > 0 or bool(personal)
    result = {
        'status': 'BLOCK_UNTIL_REVIEW' if (semantics['status'] == 'BLOCK_UNTIL_REVIEW'
            or any(x.get('severity') == 'HIGH' for x in claim_scope['candidates'])
            or cross_domain['high_risk_count'] > 0 or any(x['severity']=='HIGH' for x in personal))
            else 'REVIEW_REQUIRED' if needs_review else 'READY_FOR_SEMANTIC_REVIEW',
        'source_role': source_role,
        'evidence_manifest_sha256': digest(evidence_manifest) if evidence_manifest else None,
        'integrity': integrity,
        'semantic_gate': semantics,
        'material_review_candidates': material_candidates,
        'material_claim_review':material_claim_review,
        'editorial_residue_candidates': residue,
        'claim_scope_review': claim_scope,
        'critical_relation_review': cross_domain,
        'reading_review_hints': reading,
        'personal_rule_candidates': personal,
        'review_required_by_readability': bool(reading['candidate_count']),
        'content_review_status': 'NOT_REVIEWED',
        'readability_review_status': 'NOT_REVIEWED',
        'source_fidelity_proven': False,  # reading candidates now require a documented handling decision
        'separate_editorial_findings_supplied': external_comments,
        'semantic_review_completed': False,
        'notice': 'This tool cannot prove unchanged meaning or a human-like writing voice. All warnings are candidates for manual semantic review.'
    }
    if task_context is not None and check_task_scope:
        try:
            from .task_context import check_scope
        except ImportError:
            from task_context import check_scope
        result['task_scope'] = check_scope(task_context, original, final_text)
        if result['task_scope']['status'] != 'WITHIN_SCOPE':
            result['status'] = 'BLOCKED_SCOPE'
    # The issue list is the shared risk source for CLI comparison, delivery,
    # checkpoints and sessions. The pre-aggregation diagnostic status is only
    # a fallback if the plugin itself could not classify a HIGH warning.
    try:
        from .diagnostic_issues import collect_issues
    except ImportError:
        from diagnostic_issues import collect_issues
    issues = collect_issues(result)
    result['status'] = ('BLOCKED_SCOPE' if result.get('task_scope',{}).get('status') not in (None,'WITHIN_SCOPE')
             else 'BLOCK_UNTIL_REVIEW' if any(i['severity']=='HIGH' for i in issues)
             else 'REVIEW_REQUIRED' if issues else 'READY_FOR_SEMANTIC_REVIEW')
    result['risk_status'] = result['status']
    result['release_state'] = 'NOT_REVIEWED'
    return result
