"""Bounded cross-domain proposition drift candidates (offline, no LLM).

Evidence-linked alerts for explicit changes of approval, rights, eligibility,
service windows, causal strength and universal claims. These patterns cover
specified relations only. They cannot establish semantic equivalence or truth.
Every alert is a REVIEW candidate, including HIGH severity ones.
"""
from __future__ import annotations
import re
from hashlib import sha256
try:
    from .document_spans import mask_text
    from .strict_domain_guard import inspect_high_stakes
    from .pit_evidence import inspect_manifest
except ImportError:
    from document_spans import mask_text
    from strict_domain_guard import inspect_high_stakes
    from pit_evidence import inspect_manifest

_SENTENCE = re.compile(r'[^。！？；;\n]+')
_PENDING = re.compile(r'(?:尚待|仍待|等待|待|尚未|未获|未通过|还未)(?:[^，、。；;\n]{0,14})(?:审批|审核|批准|核准)|(?:审批|审核|批准)(?:尚未|还未|未)(?:通过|完成|取得)')
_APPROVED = re.compile(r'(?:已经|已)(?:获得|通过|获准|批准|获批)[^，、。；;\n]{0,12}(?:审批|审核|批准|核准)?|(?:审批|审核)(?:已经|已)?通过|(?:获得|取得)[^，、。；;\n]{0,8}(?:批准|审批通过)')
_WORK_WINDOW = re.compile(r'(?P<day>每个工作日|工作日|每天|每日|周末|周一至周五|周一到周五)[^。；;\n]{0,25}?(?P<clock>\d{1,2}[:：]\d{2}\s*[—–~～-]\s*\d{1,2}[:：]\d{2})')
_PRIORITY = re.compile(r'(?P<skill>熟悉[\w+#.\u4e00-\u9fff]{2,24}|具有[\w+#.\u4e00-\u9fff]{2,24}|具备[\w+#.\u4e00-\u9fff]{2,24})(?:者)?优先')
_CAUSAL = re.compile(r'(?:会|必然|能够|直接|显著)(?:[^。；;\n]{0,12})?(?:导致|造成|提高|提升|改善|引发|使得|使)|(?:导致|造成|引发)(?:[^。；;\n]{0,18})')
_CAUSAL_LIMIT = re.compile(r'(?:无(?:法)?因果识别|无法(?:确认|判断|识别|推断)(?:[^。；;\n]{0,16})?因果|未控制|观察性研究|无对照组|同一次问卷|没有对照组|因果尚未确定)')
_UNIVERSAL = re.compile(r'(?:在所有情况下|所有情况下|在任何情况下|所有人都|任何人都|普遍适用|必然有效|总是|一律|绝对有效)')
_SAMPLED = re.compile(r'(?:样本|问卷|观察|实验|试验|本次调查|只有.{0,12}次|各.{0,8}次|两组|有限数据)')
_GRANT = re.compile(r'(?:可以|可|有权)(?:[^。；;\n]{0,8})?直接(?:[^。；;\n]{0,14})?(?:退租|解约|解除合同)|(?:申请|提出申请)(?:[^。；;\n]{0,12})?即(?:获|取得|自动)(?:[^。；;\n]{0,12})?(?:权利|批准|生效)')
_APPLICATION = re.compile(r'(?:提前退租|提前解约|解除合同)[^。；;\n]{0,50}?(?:提交|提出)(?:[^。；;\n]{0,8})?申请|(?:提交|提出)(?:[^。；;\n]{0,10})?申请[^。；;\n]{0,30}(?:退租|解约)')
_NEWS_STAGE = re.compile(r'(?:阶段验收|阶段性验收|验收阶段|验收已完成)')
_NEWS_OPEN = re.compile(r'(?:已经|已|现已|正式)(?:[^。；;\n]{0,8})?(?:正式开放|对外开放|开放运营|投入使用)')
_MEDIUM_SCOPE = re.compile(r'(?:尚未(?:确定|公布|批准)|未确认|无法确认|未获批准|尚待)')


def _visible(text: str) -> tuple[str,list[str]]:
    v, _, warnings = mask_text(text)
    return v, warnings


def _phrases(text: str, pat: re.Pattern) -> list[str]:
    return [m.group(0).strip() for m in pat.finditer(text)]


def _negative_context(text: str, start: int) -> bool:
    prefix = text[max(0, start - 25):start]
    prefix = re.split('[。！？；;\n，,]', prefix)[-1]
    return bool(re.search(r'(?:不会|不能|不代表|不可|无法|未能|没有|并未|未|尚不能|不是|无法确定|没有证明|不等于|不能说明|无法判断|没有证据)(?:[^，。；;\n]{0,14})$', prefix))


def _alert(code: str, severity: str, source: str, output: str, reason: str) -> dict:
    return {'code':code, 'severity':severity, 'source_excerpt':source[:180],
            'output_excerpt':output[:180], 'reason':reason,
            'proven_semantic_error':False,
            'issue_id':sha256((code+'|'+source+'|'+output).encode('utf-8')).hexdigest()[:16]}


_COUNT = re.compile(r'([一二三四五六七八九十0-9]{1,3})[条项个种类](主线|方案|条件|路径|阶段|原则|渠道|方向|步骤|情形)')
def _check_edit(before, after):
    if before == after: return []
    if __package__:
        from .material_provenance import inspect_material_claims
    else:
        from material_provenance import inspect_material_claims
    result = []
    # Scope and period losses matter in editing even when the set of numbers is unchanged.
    if re.search(r'元|%|％|百分点|吨|笔|GWh',before) and re.search(r'元|%|％|百分点|吨|笔|GWh',after):
        for f in inspect_material_claims(before, after)['candidates']:
            # A plain number delta already requires explicit review in the
            # integrity comparator. Escalate distinct binding changes here.
            if f['code'] in {'MATERIAL_PERIOD_MISMATCH','MATERIAL_UNIT_MISMATCH','MATERIAL_FORECAST_TO_ACTUAL'}:
                result.append(_alert(f['code'].replace('MATERIAL_', 'EDIT_'), 'HIGH',
                    f['source_excerpt'],f['output_excerpt'],'原稿与改稿的指标、期间、数值或单位未能对应。请核对期间省略、归属和换算。'))
    for m in _COUNT.finditer(before):
        if m.group() not in after:
            result.append(_alert('EDIT_LIST_SCOPE','MEDIUM',m.group(),after[:120],
                '清单总数或其表述变化。若仅展示节选，保留已知总数。压缩、数字换写或允许省略时对照任务判断。'))
    return result


def inspect_critical_relations(source: str, output: str, *, materials: bool = False, as_of: str | None = None, evidence_manifest: dict | None = None) -> dict:
    before, warnings1 = _visible(source)
    after, warnings2 = _visible(output)
    findings = [] if materials else _check_edit(before,after)
    pending = _phrases(before, _PENDING)
    approved = _phrases(after, _APPROVED)
    if pending and approved and not _phrases(before, _APPROVED):
        findings.append(_alert('APPROVAL_PENDING_TO_GRANTED', 'HIGH', pending[0], approved[0],
            '原文为待审批，改稿出现已批准；确认是否为同一方案及时间，不能将计划写成已生效。'))

    # Service window days must remain distinct even with unchanged clock hours.
    source_windows = [(m.group('day'),re.sub(r'\s+','',m.group('clock')),m.group(0)) for m in _WORK_WINDOW.finditer(before)]
    output_windows = [(m.group('day'),re.sub(r'\s+','',m.group('clock')),m.group(0)) for m in _WORK_WINDOW.finditer(after)]
    for day, clock, excerpt in source_windows:
        matched = [(d,e) for d,c,e in output_windows if c == clock]
        if matched and not any(d == day or {d,day} <= {'工作日','每个工作日','周一至周五','周一到周五'} for d,_ in matched):
            findings.append(_alert('SERVICE_DAY_SCOPE_CHANGE', 'HIGH', excerpt, matched[0][1],
                '同一服务时段的适用日期发生变化；工作日与每天、周末不能互换。'))
            break

    if _APPLICATION.search(before):
        for grant in _GRANT.finditer(after):
            if not _negative_context(after, grant.start()):
                findings.append(_alert('APPLICATION_TREATED_AS_GRANTED_RIGHT', 'HIGH',
                    _APPLICATION.search(before).group(0), grant.group(0),
                    '提出申请和直接取得权利属于不同状态；请对照实际合同条件。'))
                break

    for priority in _PRIORITY.finditer(before):
        term = priority.group('skill').removesuffix('者')
        # Exact skill requirement, including modal inversion in the same sentence.
        hard = re.search(r'(?:必须|须|应当|硬性要求|必要条件)[^。；;\n]{0,16}'+re.escape(term)
                        +r'|'+re.escape(term)+r'[^。；;\n]{0,12}(?:为必要条件|是硬性条件|必须具备)', after)
        if hard:
            findings.append(_alert('PREFERENCE_TO_REQUIREMENT', 'HIGH', priority.group(0), hard.group(0),
                '优先条件升级为必备条件；核实招聘或准入要求。'))

    if _NEWS_STAGE.search(before) and not _NEWS_OPEN.search(before):
        opened = _NEWS_OPEN.search(after)
        if opened and not _negative_context(after, opened.start()):
            findings.append(_alert('STAGE_TO_OPERATIONAL', 'HIGH',
                _NEWS_STAGE.search(before).group(0), opened.group(0),
                '完成阶段性验收不代表正式开放或投入使用。'))

    if _CAUSAL_LIMIT.search(before):
        strong = next((m for m in _CAUSAL.finditer(after) if not _negative_context(after, m.start())),None)
        if strong and not _CAUSAL.search(before):
            findings.append(_alert('OBSERVATION_TO_CAUSALITY', 'HIGH',
                _CAUSAL_LIMIT.search(before).group(0), strong.group(0),
                '原始研究没有识别因果作用，改稿出现确定性因果表述；核实研究设计和主张。'))

    if _SAMPLED.search(before) and not _UNIVERSAL.search(before):
        global_claim = next((m for m in _UNIVERSAL.finditer(after) if not _negative_context(after,m.start())),None)
        if global_claim:
            findings.append(_alert('SAMPLE_TO_UNIVERSAL', 'HIGH',
                _SAMPLED.search(before).group(0), global_claim.group(0),
                '有范围的样本结果被推广到所有情况或所有人；核对外推依据。'))

    # High-constraint relations complement (do not replace) the seven legacy
    # patterns. All remain review candidates and may miss complex paraphrases.
    extra = inspect_high_stakes(before, after, as_of=as_of)
    existing = {f['code'] for f in findings}
    findings.extend(item for item in extra['candidates'] if item['code'] not in existing)
    if not materials and source != output:
        if __package__:
            from .general_review import changes
        else:
            from general_review import changes
        findings.extend(_alert(*row) for row in changes(before,after,source,output,
                        approval_alert=any(f['code']=='APPROVAL_PENDING_TO_GRANTED' for f in findings)))

    manifest_diagnostics = inspect_manifest(source, output, evidence_manifest, task_as_of=as_of) if evidence_manifest else None
    if manifest_diagnostics:
        findings.extend(manifest_diagnostics['candidates'])
        candidate_codes={c['code'] for c in findings}
        for warning in manifest_diagnostics.get('manifest_warnings',[]):
            if warning['code'] not in candidate_codes:
                findings.append(_alert(warning['code'], 'MEDIUM',
                    warning.get('item_id',''), warning.get('detail',''),
                    '证据清单存在需要核对的时间精度或结构问题。'))
    return {
        'status':'REVIEW_REQUIRED' if findings or warnings1 or warnings2 else 'NO_CANDIDATE_FOUND',
        'candidate_count':len(findings), 'high_risk_count':sum(x['severity']=='HIGH' for x in findings),
        'candidates':findings, 'parsing_warnings':list(dict.fromkeys(warnings1+warnings2)),
        'coverage':[ 'approval_status', 'service_day_scope', 'application_vs_right',
                    'preference_vs_requirement', 'acceptance_vs_opening',
                    'observation_vs_causality', 'sample_vs_universal', 'historical_as_of', 'contract_penalty_and_consent',
                    'cohort_denominator', 'refund_and_order_state', 'prototype_release_state'] + ([] if materials else ['time_units','role_commitment','qualifiers','structured_literals','clause_bindings']),
        'basis_kind':'MATERIALS' if materials else 'ORIGINAL',
        'pit_manifest_review':manifest_diagnostics,
        'warning':'Bounded, advisory patterns. Absence of candidates is NOT a factual or semantic validation.'
    }
