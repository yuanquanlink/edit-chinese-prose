"""Conservative source-to-draft structured-claim diagnostics for MATERIALS mode.

This is a small, bounded offline parser, not semantic validation.  It only
binds recognized company/period/metric/value/unit phrases and simple additive
period totals.  Unrecognized claims remain subject to explicit source review.
"""
from __future__ import annotations
from decimal import Decimal
import re

_FACT = re.compile(r'(?P<amount>-?\d[\d,]*(?:\.\d+)?)\s*(?P<unit>亿美元|万美元|亿元|万元|百分点|%|％|元|人|笔|台|套|吨|GWh)')
_SUBJECT = re.compile(r'(?P<name>[甲乙丙丁戊己庚辛壬癸]公司|[\u4e00-\u9fff]{2,12}(?:集团|股份|公司|银行))')
_METRIC = re.compile(r'经营活动现金流量净额|经营现金流净额|经营现金流|归母净利润|营业收入|净利润|毛利率|应收账款|营业成本|订单金额|合同金额|收入|成本|利润|订单')
_PERIOD = re.compile(r'(?:(?P<year>20\d{2})年)?(?P<quarter>第?[一二三四1234]季度|[一二三四1234]季度|[一二三四1234]季|上半年|下半年|全年|年度)?')
_YEAR = re.compile(r'20\d{2}年')
_Q = re.compile(r'(?:第)?([一二三四1234])(?:季|季度)')
_EXACT_PERIOD = re.compile(r'(?:20\d{2}年)?(?:第?[一二三四1234]季度|[一二三四1234]季|上半年|下半年|全年|年度)|20\d{2}年')
_SEGMENT = re.compile(r'(?:[^，,；;。！？\n]|(?<=\d),(?=\d{3}(?!\d)))+')
_PREDICT = re.compile(r'预计|预测|预期|目标|计划|有望|拟(?:于|定|实现)')
_REALIZED = re.compile(r'已经|已实现|实现了|实际完成|已完成|实际达到|已达到')
_MONEY={'元':Decimal(1),'万元':Decimal(10000),'亿元':Decimal(100000000),
        '万美元':None,'亿美元':None}
_DIGITS={'一':'1','二':'2','三':'3','四':'4'}


def canon_metric(value: str) -> str:
    v = value.replace('经营活动现金流量净额','经营现金流净额').replace('经营现金流净额','经营现金流')
    return v


def canon_period(text: str, inherited_year: str = '') -> str:
    m = _EXACT_PERIOD.search(text)
    if not m: return ''
    value=m.group(); year=re.search(r'20\d{2}',value)
    y=year.group() if year else inherited_year
    q=_Q.search(value)
    if q:
        v=_DIGITS.get(q.group(1),q.group(1))
        return y+':Q'+v
    if '上半年' in value: return y+':H1'
    if '下半年' in value: return y+':H2'
    return y+':FY'


def standard(amount, unit):
    unit=unit.replace('％','%')
    d=Decimal(amount.replace(',',''))
    if unit in _MONEY and _MONEY[unit] is not None:
        return ('CNY', d*_MONEY[unit])
    if unit == '亿美元': return ('USD',d*Decimal(100000000))
    if unit == '万美元': return ('USD',d*Decimal(10000))
    return (unit,d)


def extract_claims(text: str, max_claims=2000) -> list[dict]:
    result=[]; subject=''; year=''; metric=''
    for match in _SEGMENT.finditer(text):
        segment=match.group(); subjects=list(_SUBJECT.finditer(segment))
        if subjects: subject=subjects[-1].group('name')
        years=list(_YEAR.finditer(segment))
        if years: year=years[-1].group()[:4]
        # Numeric facts often follow the metric in the same clause.  A bare
        # figure without a metric is not automatically treated as verified.
        for amt in _FACT.finditer(segment):
            prefix=segment[:amt.start()]
            candidates=list(_METRIC.finditer(prefix))
            chosen=candidates[-1].group() if candidates else ''
            if chosen: metric=chosen
            period=canon_period(prefix,year)
            # Prefer the closest subject before this value (two companies may
            # appear in the same paragraph).
            local_subject=[s.group('name') for s in _SUBJECT.finditer(prefix)]
            if local_subject: subject=local_subject[-1]
            claim={'subject':subject,'metric':canon_metric(chosen or metric),
                   'period':period,'number':amt.group('amount').replace(',',''),
                   'unit':amt.group('unit').replace('％','%'),
                   'source_excerpt':segment.strip()[:240],
                   'raw_number':amt.group('amount').replace(',',''),
                   'prediction':bool(_PREDICT.search(segment)),
                   'realized':bool(_REALIZED.search(segment))}
            claim['normalized']=standard(claim['number'],claim['unit'])
            result.append(claim)
            if len(result)>=max_claims:return result
    return result


def _same_binding(a,b):
    return bool(a['metric'] and b['metric'] and a['metric']==b['metric']
                and a['subject']==b['subject'])


def _period_compatible(a,b):
    return a['period']==b['period']


def _derived_total(target, source_claims):
    if not target['metric'] or not target['period'].endswith(':H1'):
        return None
    # Never sum stocks, ratios, percentage changes or mixed forecast/actuals.
    if target['normalized'][0] not in {'CNY','USD'} or target['metric'] not in {
        '营业收入','收入','营业成本','归母净利润','净利润','经营现金流','利润'}:
        return None
    if target['prediction'] or re.search(r'同比|环比|累计|增量|变动|增加|减少|上升|下降|增长', target['source_excerpt']):
        return None
    y=target['period'].split(':')[0]
    matching=[s for s in source_claims if _same_binding(s,target)
              and s['period'] in (y+':Q1', y+':Q2')
              and s['normalized'][0] == target['normalized'][0]
              and not s['prediction']
              and not re.search(r'同比|环比|累计|增量|变动|增加|减少|上升|下降|增长',s['source_excerpt'])]
    q1=[s for s in matching if s['period']==y+':Q1']
    q2=[s for s in matching if s['period']==y+':Q2']
    if len(q1)!=1 or len(q2)!=1: return None
    a, b = q1[0], q2[0]
    if a['normalized'][1] + b['normalized'][1] == target['normalized'][1]:
        return [a,b]
    return None


def inspect_material_claims(source: str, output: str) -> dict:
    sources=extract_claims(source)
    outputs=extract_claims(output)
    findings=[]; matched=[]; derived=[]
    for target in outputs:
        if not target['metric']:
            continue
        same=[s for s in sources if _same_binding(s,target)]
        exact=[s for s in same if _period_compatible(s,target) and s['normalized']==target['normalized']]
        if exact:
            matched.append({'draft':target,'source':exact[0]})
            source_pred=all(s['prediction'] for s in exact)
            if source_pred and target['realized'] and not target['prediction']:
                findings.append({'code':'MATERIAL_FORECAST_TO_ACTUAL','severity':'HIGH',
                     'source_excerpt':exact[0]['source_excerpt'],'output_excerpt':target['source_excerpt'],
                     'reason':'预测或计划被写成已经实现的事实；核对披露时点和来源属性。'})
            continue
        calculation=_derived_total(target,sources)
        if calculation:
            derived.append({'draft':target,'sources':calculation,
                            'formula':f"{calculation[0]['number']} {calculation[0]['unit']} + {calculation[1]['number']} {calculation[1]['unit']} = {target['number']} {target['unit']}"})
            continue
        same_amount=[s for s in same if s['normalized']==target['normalized']]
        same_period=[s for s in same if _period_compatible(s,target)]
        if same_amount and not any(_period_compatible(s,target) for s in same_amount):
            s=same_amount[0]
            code,reason='MATERIAL_PERIOD_MISMATCH','相同主体和指标的数值被归到另一报告期。'
        elif same_period and any(s['number']==target['number'] and s['unit']!=target['unit'] for s in same_period):
            s=next(s for s in same_period if s['number']==target['number'] and s['unit']!=target['unit'])
            code,reason='MATERIAL_UNIT_MISMATCH','相同数值对应的单位发生变化，须核对是否为合法换算。'
        elif same_period:
            s=same_period[0]
            code,reason='MATERIAL_ENTITY_VALUE_MISMATCH','同一主体、期间与指标的数值没有对应来源。'
        elif same and target['period'] and all(x['period'] for x in same):
            s=same[0]
            code,reason='MATERIAL_PERIOD_MISMATCH','该主体与指标在所写报告期没有对应材料。'
        else:
            # No confident match means the report still requires a specific
            # source trace. Never invent an actor from a generic numeric hit.
            s=None
            code,reason='MATERIAL_CLAIM_UNRESOLVED','材料中没有找到该主体、期间和指标的可靠对应。'
        findings.append({'code':code,'severity':'HIGH' if s is not None else 'MEDIUM',
                         'source_excerpt':s['source_excerpt'] if s else '',
                         'output_excerpt':target['source_excerpt'], 'reason':reason,
                         'fields':{'subject':target['subject'],'metric':target['metric'],
                                   'period':target['period'],'unit':target['unit'],'value':target['number']}})
    def public(value):
        if isinstance(value,Decimal): return format(value,'f')
        if isinstance(value,(list,tuple)): return [public(x) for x in value]
        if isinstance(value,dict): return {k:public(v) for k,v in value.items()}
        return value
    return public({'status':'REVIEW_REQUIRED' if findings else 'NO_CANDIDATE_FOUND',
            'candidates':findings,'candidate_count':len(findings),
            'matched':matched,'derived':derived,
            'covered_output_claims':len(matched)+len(derived),
            'total_output_claims':len(outputs),
            'notice':'Bounded financial/numeric claim extraction; unresolved prose and real publication facts require source review.'})
