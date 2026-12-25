#!/usr/bin/env python3
"""Fidelity diagnostics for source/revision pairs.

This module reports candidate semantic changes and never claims equivalence.
The metric binding extractor is a heuristic requiring financial review.
"""
from __future__ import annotations
import argparse
import collections
import json
import re
from pathlib import Path
try:
    from .document_spans import exact_literals
except ImportError:
    from document_spans import exact_literals

NUMBER = re.compile(r'(?<![A-Za-z0-9])[-+]?\d+(?:,\d{3})*(?:\.\d+)?%?')
FENCE = re.compile(r'(?ms)^\s*(`{3,}|~{3,}).*?^\s*\1\s*$')
METRICS = (
    '经营活动产生的现金流量净额', '经营活动现金流量净额', '经营现金流',
    '归母净利润', '扣非净利润', '营业收入', '营业成本', '净利润',
    '客户流失率', '毛利率', '净利率', '资本开支', '研发费用',
    '订单金额', '合同金额', '产能利用率', '出货量', '产能',
    '营业利润', '利润', '收入', '回收率', 'WACC', 'CAGR',
)
METRIC = re.compile('|'.join(re.escape(x) for x in sorted(METRICS, key=len, reverse=True)))
VALUE = re.compile(r'(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)(?P<unit>亿元|万元|万台|万件|万吨|亿元人民币|%|元|美元|吨|台|件|股|倍)?')
PERIOD = re.compile(r'(20\d{2})年(?:第?[一二三四1234]季度|[Hh][12]|上半年|下半年)?')
DIRECTION = re.compile(r'同比|环比|增长|下降|提高|降低|上升|减少|约|预计|预测')
CLAUSE = re.compile(r'[^。！？；，\n]+')
QUOTE = re.compile(r'“([^”\n]+)”|「([^」\n]+)」')
LINK = re.compile(r'!?\[[^\]\n]*\]\((https?://[^)\s]+)\)')
MODAL = ('预计', '预测', '可能', '约', '将', '尚未', '已经', '截至', '拟', '计划', '承诺')


def _normal_number(s: str) -> str:
    return s.replace(',', '')


def _bindings(text: str) -> list[dict]:
    result=[]
    # Clause scope keeps the nearest accounting label attached to each amount.
    for clause in CLAUSE.finditer(text):
        content=clause.group()
        year_match=list(PERIOD.finditer(content))
        for metric_match in METRIC.finditer(content):
            tail=content[metric_match.end():]
            value_match=VALUE.search(tail[:28])
            if value_match is None:
                continue
            inter=tail[:value_match.start()]
            if len(inter) > 18:
                continue
            # A second metric or an unrelated period before the amount invalidates this binding.
            if METRIC.search(inter) or PERIOD.search(inter):
                continue
            prior_year=[m for m in year_match if m.start() < metric_match.start()]
            period=prior_year[-1].group() if prior_year else None
            # Avoid matching bare quantities without any relevant unit or explicit comparison.
            unit=value_match.group('unit') or ''
            if not unit and not DIRECTION.search(inter):
                continue
            qualifier=''.join(DIRECTION.findall(inter))
            result.append({'metric': metric_match.group(), 'period': period,
                           'value': _normal_number(value_match.group('value')),
                           'unit': unit, 'qualifier': qualifier,
                           'offset': clause.start()+metric_match.start()})
    return result


def _bind_key(b: dict) -> tuple:
    return (b['period'], b['metric'], b['unit'], b['qualifier'], b['value'])


def _binding_diff(source: str, edited: str) -> dict:
    before, after = _bindings(source), _bindings(edited)
    left = collections.Counter(_bind_key(b) for b in before)
    right = collections.Counter(_bind_key(b) for b in after)
    removed=list((left-right).elements())
    added=list((right-left).elements())
    soft=[]
    # Contextual period clarification: same metric, unit, qualifier and value;
    # one version omits a direct year while the other explicitly adds a year
    # already mentioned in the source. It is NOT a certified semantic match.
    for a in list(removed):
        if a[0] is not None:
            continue
        for b in list(added):
            if (a[1],a[2],a[3],a[4])==(b[1],b[2],b[3],b[4]) and b[0] is not None and b[0] in source:
                soft.append({'before':list(a),'after':list(b),
                             'reason':'Metric period specified explicitly; source contains this year elsewhere. Context still needs verification.'})
                removed.remove(a);added.remove(b);break
    return {
        'before': before,
        'after': after,
        'removed_bindings': [list(k) for k in removed],
        'added_bindings': [list(k) for k in added],
        'contextual_period_candidates': soft,
        'warning': 'Heuristic financial bindings: review subjects, periods, units, accounting bases and source attributes manually.'
    }


def _exact_literals(text: str) -> dict:
    return exact_literals(text)


def _counter_delta(a, b):
    x,y=collections.Counter(a),collections.Counter(b)
    return {'removed': list((x-y).elements()), 'added': list((y-x).elements())}


def inspect(source: str, edited: str) -> dict:
    a,b=collections.Counter(NUMBER.findall(source)),collections.Counter(NUMBER.findall(edited))
    literals_before=_exact_literals(source)
    literals_after=_exact_literals(edited)
    protected={k: _counter_delta(literals_before[k],literals_after[k]) for k in literals_before}
    modality={k: {'before': source.count(k), 'after': edited.count(k)} for k in MODAL if source.count(k)!=edited.count(k)}
    # Generic promotional promises with 将 are kept as audit notes, not
    # automatically flagged as changes in forecasting certainty. Never relax
    # 将 for ordinary business promises, projected operations or obligations.
    soft_modality={}
    if '约' in modality:
        # Common compounds where 约 does not express numerical approximation.
        nonnumeric=re.compile(r'(?:签约|解约|违约|履约|如约|预约|相约|合约|约好|约定|约会|约束|公约|契约|制约|约谈)')
        if nonnumeric.sub('',source).count('约')==nonnumeric.sub('',edited).count('约'):
            soft_modality['约']={**modality.pop('约'),'reason':'差异来自约定、预约等词，另查承诺和状态。'}
    if '将' in modality:
        promo=re.compile(r'将\s*(?:持续推动|不断提高|努力实现|全面提升|继续强化)')
        source_soft=len(promo.findall(source));edited_soft=len(promo.findall(edited))
        total_difference=modality['将']['before']-modality['将']['after']
        if total_difference==source_soft-edited_soft:
            soft_modality['将']={'before':source_soft,'after':edited_soft,
                'reason':'Change appears confined to promotional boilerplate; check author position before deletion.'}
            del modality['将']
    bindings=_binding_diff(source, edited)
    # Repeated year references are often moved or expanded by structural edits.
    # Distinct years, actual dates and changed metric-period bindings remain review items.
    before_years={x for x in NUMBER.findall(source) if re.fullmatch(r'20\d{2}',x)}
    after_years={x for x in NUMBER.findall(edited) if re.fullmatch(r'20\d{2}',x)}
    common_years=before_years & after_years
    rm=list((a-b).elements());ad=list((b-a).elements())
    contextual_years={'removed': [x for x in rm if x in common_years],
                      'added': [x for x in ad if x in common_years]}
    important_rm=[x for x in rm if x not in common_years]
    important_ad=[x for x in ad if x not in common_years]
    critical_candidates=bool(important_rm or important_ad or modality or
                             bindings['removed_bindings'] or bindings['added_bindings'] or
                             any(v['removed'] or v['added'] for v in protected.values()))
    # A newly explicit period can still change attribution even if the same
    # year appears elsewhere. Require review; only lower its diagnostic priority.
    period_review=bool(bindings['contextual_period_candidates'])
    return {
        'removed_numeric_tokens':important_rm,
        'added_numeric_tokens':important_ad,
        'contextual_year_repetition_changes':contextual_years,
        'contextual_period_binding_candidates':bindings['contextual_period_candidates'],
        'low_priority_modality_notes':soft_modality,
        'fence_marker_count_before':len(literals_before['fenced_code']),
        'fence_marker_count_after':len(literals_after['fenced_code']),
        'metric_bindings':bindings,
        'protected_literals':protected,
        'modality_changes':modality,
        'status':'REVIEW_REQUIRED' if (critical_candidates or period_review) else 'LEXICAL_CHECK_ONLY',
        'review_priority':'HIGH' if critical_candidates else 'MEDIUM' if period_review else 'LOW',
        'warning':'Candidate differences only; verify units, contexts, citations and semantics manually. A clean result is not proof of semantic equivalence.'
    }


def main():
    p=argparse.ArgumentParser(description='Source/revision fidelity diagnostics')
    p.add_argument('original',type=Path);p.add_argument('edited',type=Path)
    args=p.parse_args()
    print(json.dumps(inspect(args.original.read_text(encoding='utf-8'),
                             args.edited.read_text(encoding='utf-8')),ensure_ascii=False,indent=2))
    return 0

if __name__=='__main__':raise SystemExit(main())
