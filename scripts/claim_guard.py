"""Narrow, auditable cross-claim warnings; not a general factual verifier.

Never overwrites claims or invents attribution. The warnings below focus on
previously observed failure modes, and MUST NOT be treated as proof of harm.
"""
from __future__ import annotations
import re
try:
    from .document_spans import mask_text
except ImportError:
    from document_spans import mask_text

_CASH_FLOW = re.compile(r'(?:经营活动(?:产生的)?现金流量净额|经营活动现金流(?:量净额)?|经营现金流(?:量净额)?)')
_CASH_COLLECTION = re.compile(r'(?:客户)?(?:现金回收|回款(?:金额|效率|能力|表现|情况)?|货款回收)(?:[^。！？；\n]{0,12})?'
                               r'(?:弱于|下降|变差|恶化|降低|回落|不及|趋弱)')
_DIRECT_COLLECTION = re.compile(r'(?:客户)?(?:现金回收|回款(?:金额|效率|能力|表现|情况)?|货款回收)')
_GAP_SENTENCE = re.compile(r'(?:材料|资料|报告|附件|台账|所给信息|原文)[^。！？；\n]{0,18}'
                           r'(?:未|尚未|没有|缺少|缺乏|不含)(?:提供|披露|说明|记载|列明|包含|记录)?'
                           r'(?P<topic>[^。！？；\n]{2,70})')
_WRONG_ACTOR = re.compile(r'(?P<actor>管理层|董事会|公司|企业|财务部|供应商|银行|项目方|机构)'
                          r'[^。！？；\n]{0,34}?(?:尚未|并未|没有|未)'
                          r'(?:提供|披露|说明|交代|列明|报告)(?P<topic>[^。！？；\n]{2,55})')
_ELLIPSIS_ACTOR = re.compile(r'(?P<actor>管理层|董事会|公司|企业|财务部|供应商|银行|项目方|机构)'
                             r'[^。！？；\n]{0,50}?[,，](?:但|却|不过)[^。！？；\n]{0,8}?'
                             r'(?:尚未|并未|没有|未)(?:提供|披露|说明|交代|列明)'
                             r'(?P<topic>[^。！？；\n]{2,55})')


def _topic_related(x: str, y: str) -> bool:
    a = set(re.findall(r'[\u4e00-\u9fff]{2,}', x))
    b = set(re.findall(r'[\u4e00-\u9fff]{2,}', y))
    common_terms = ('账龄', '回款', '订单', '预算', '审批', '止盈', '费用', '合同', '付款', '成本', '发票', '验收', '现金流', '员工')
    if any(term in x and term in y for term in common_terms):
        return True
    return any(p in q or q in p for p in a for q in b if len(p) >= 3 and len(q) >= 3)


def inspect_claim_scope(source: str, output: str, *, materials: bool = False) -> dict:
    """Flag evidence scope or reported-source changes observable in two texts."""
    before, _, w1 = mask_text(source)
    after, _, w2 = mask_text(output)
    findings = []
    # A change in operating cash flow net cannot, on its own, establish
    # deterioration in cash collected from customers.
    a_cash = _CASH_FLOW.search(before)
    output_collection = _CASH_COLLECTION.search(after)
    if a_cash and output_collection:
        direct = _DIRECT_COLLECTION.search(before)
        # A directly described collection improvement creates a more specific
        # disagreement than a net-cash-flow-to-customer-collections leap.
        direct_clause = ''
        if direct:
            boundary_l = max(before.rfind('。', 0, direct.start()), before.rfind('；', 0, direct.start()), before.rfind('\n', 0, direct.start()))
            boundary_r_candidates = [i for i in (before.find('。', direct.end()), before.find('；', direct.end()), before.find('\n', direct.end())) if i >= 0]
            boundary_r = min(boundary_r_candidates) if boundary_r_candidates else len(before)
            direct_clause = before[boundary_l+1:boundary_r]
        contradicts_collection = bool(re.search(r'(?:提高|增长|增加|改善|持平|不变|未下降|未减少)', direct_clause))
        if not direct or contradicts_collection:
            code = 'FINANCIAL_COLLECTION_DIRECTION_CONFLICT' if contradicts_collection else 'FINANCIAL_METRIC_SCOPE_SHIFT'
            findings.append({
                'code': code, 'severity': 'HIGH' if contradicts_collection else 'MEDIUM',
                'source_excerpt': (direct_clause if contradicts_collection else
                    before[max(0, a_cash.start()-24):min(len(before), a_cash.end()+55)]).strip(),
                'output_excerpt': after[max(0, output_collection.start()-20):min(len(after), output_collection.end()+20)].strip(),
                'output_offset': output_collection.start(),
                'reason': ('材料直接表示客户回款改善/未下降，改稿却说恶化，需核查期间与指标。' if contradicts_collection
                           else '经营活动现金流净额受经营收款和经营付款共同影响；其变化不能单独推定客户回款恶化。')
            })
    gaps = list(_GAP_SENTENCE.finditer(before))
    for m in list(_WRONG_ACTOR.finditer(after)) + list(_ELLIPSIS_ACTOR.finditer(after)):
        # If the source explicitly attributes this precise omission to the
        # same actor, do not suggest that it arose from editorial compression.
        actor, topic = m.group('actor'), m.group('topic')
        if any(_topic_related(g.group('topic'), topic) for g in gaps):
            if re.search(re.escape(actor) + r'[^。！？；\n]{0,32}(?:未|没有|尚未)(?:提供|披露|说明)', before):
                continue
            if not any(x['code'] == 'SOURCE_ACTOR_SHIFT' and x['output_offset'] == m.start() for x in findings):
                related = next(g for g in gaps if _topic_related(g.group('topic'), topic))
                findings.append({
                    'code': 'SOURCE_ACTOR_SHIFT', 'severity': 'MEDIUM',
                    'source_excerpt': related.group(0), 'output_excerpt': m.group(0),
                    'output_offset': m.start(),
                    'reason': '来源资料缺项与某个具体主体未披露/未提供是不同断言。请核对主语和资料范围。'
                })
    return {
        'status': 'REVIEW_REQUIRED' if findings or w1 or w2 else 'NO_CANDIDATE_FOUND',
        'candidates': sorted(findings, key=lambda x: x['output_offset']),
        'candidate_count': len(findings),
        'parsing_warnings': list(dict.fromkeys(w1 + w2)),
        'coverage': 'FINANCIAL_CASH_FLOW_VS_COLLECTION_AND_SOURCE_ACTOR_GAP_ONLY',
        'warning': 'Advisory scope/attribution matching, not a semantic-equivalence or source-truth verdict.'
    }
