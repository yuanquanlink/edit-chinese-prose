"""Context-aware *candidates* for abstract/empty prose, without authorship inference.

Lexical overlap is not an instruction to delete or rewrite a claim. The scanner
marks local spans for review and never invents facts to make prose more specific.
"""
from __future__ import annotations
import re
from typing import Iterable

# Detection categories are designed independently; no code copied from upstream.
_GENERIC_FRAME = re.compile(r'(?:随着[^。！？\n]{0,32}(?:发展|推进|普及)|展望未来|在当今[^。！？\n]{0,15}(?:背景下|时代)|前所未有的[^。！？\n]{0,15}(?:机遇|挑战))')
_HYPE = re.compile(r'(?:充分彰显|充分体现|高度认可|突出优势|发展前景(?:更加)?广阔|前所未有|引领(?:行业|时代)|必将(?:实现|推动|迎来)|里程碑意义)')
_SLOGAN = re.compile(r'(?:持续推动高质量发展|不断提高核心竞争力|实现长期稳健增长|开启(?:发展)?新篇章|赋能[^。！？；\n]{0,22}高质量发展)')
_GENERIC_EFFECT = re.compile(r'(?:有力推动|全面促进|有效赋能|深度赋能|显著提升(?:企业|公司)?(?:竞争力|发展水平)|持续赋能|持续打造)')
_SUSPICIOUS_CAUSAL = re.compile(r'(?:充分(?:体现|彰显)|这充分(?:体现|说明)|这也意味着|也意味着|由此可见|必将(?:转化|兑现|释放))')
_DATA = re.compile(r'\d+(?:\.\d+)?\s*(?:%|％|亿元|万元|元|万台|亿|万|倍)')
_ATTRIBUTION = re.compile(r'(?:根据|管理层|研究模型|披露|预计|假设|预测|经测算|统计|公告|指出|报告称)')
_FINANCE_LINKS = {
    '订单': ('交付','验收','确认收入','现金回款','实际收入','出货','回款','订单兑现'),
    '利润': ('现金流','回款','应收','库存','存货','资本开支','盈利质量'),
    '产能': ('利用率','良率','折旧','出货','订单','回报'),
}


def _spans(text: str) -> Iterable[tuple[int,int,str]]:
    # Split sentences, keeping original offsets for reports. Avoid spans crossing protected nodes.
    for m in re.finditer(r'[^。！？\n]+[。！？]?|[^。！？\n]+$',text):
        s=m.group().strip()
        if s: yield m.start(),m.end(),s


def inspect_visible(visible_text: str, genre: str='general') -> list[dict]:
    """Return cautious content-quality signals with coordinates, never a quality score."""
    findings=[]
    for start,end,s in _spans(visible_text):
        signals=[]
        def add(code: str, m, why: str, confidence: str='CANDIDATE'):
            signals.append({'code':code,'span':[start+m.start(),start+m.end()],
                            'matched':m.group(0),'reason':why,'confidence':confidence})
        for m in _GENERIC_FRAME.finditer(s):
            add('GENERIC_PREFACE',m,'Generic time or opportunity frame; check whether it adds research context.')
        for m in _HYPE.finditer(s):
            add('PROMOTIONAL_OVERSTATEMENT',m,'Claim strength may exceed the evidence shown in this sentence.')
        for m in _SLOGAN.finditer(s):
            add('SLOGAN_ENDING',m,'Stock corporate slogan; preserve any underlying author position.')
        for m in _GENERIC_EFFECT.finditer(s):
            add('VAGUE_EFFECT',m,'Unspecified mechanism or result; look for actor, action and observable outcome.')
        for m in _SUSPICIOUS_CAUSAL.finditer(s):
            if not _DATA.search(s) or '充分' in m.group() or '意味着' in m.group():
                add('CAUSAL_BRIDGE_REVIEW',m,'Check whether a factual observation supports the claimed conclusion.')
        # Context candidates, rather than a made-up analysis of actual financial causality.
        if genre == 'finance' and ('订单' in s and re.search(r'(?:业绩|收入|增长|兑现|高度认可)',s)):
            if not any(t in s for t in _FINANCE_LINKS['订单']):
                # Point to the relevant clause, not arbitrary fabricated mechanism.
                signals.append({'code':'ORDER_TO_RESULT_GAP','span':[start,end],
                                'matched':s[:80], 'reason':'Check order-to-delivery/revenue/cash transmission; no facts are assumed.',
                                'confidence':'CANDIDATE'})
        if signals:
            findings.append({'span':[start,end], 'text_preview':s[:160], 'signals':signals,
                             'source_has_numeric_evidence':bool(_DATA.search(s)),
                             'source_has_attribution':bool(_ATTRIBUTION.search(s))})
    return findings
