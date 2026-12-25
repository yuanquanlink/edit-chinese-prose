"""Conservative high-stakes relation warnings for source-to-draft review.

Only explicit source/draft relations are compared. Heuristics are intentionally
incomplete; alerts are *candidates*, never proof of error or permission to edit.
The library does not fetch market data, interpret law, or validate clinical work.
"""
from __future__ import annotations
from datetime import datetime
import hashlib
import re

_SENTENCES = re.compile(r'[^。！？；;\n]+')
_DATE = re.compile(r'(20\d{2})[年/-](\d{1,2})[月/-](\d{1,2})日?')
_ASOF = re.compile(r'(?:测试时点|信息截止(?:时间|日)?|研究时点|截至时点|as.of)[^\n]{0,40}?(20\d{2}[年/-]\d{1,2}[月/-]\d{1,2}日?(?:\s*\d{1,2}[:：]\d{2})?)', re.I)
_DISCLAIMER_PREFIX = re.compile(r'(?:没有|未|尚未|不得|禁止|不能|不应|不代表|未经|避免|并未|无法|无证据|尚无|暂未|未能|不许)(?:[^，,。；;\n]{0,18})$')
_HYPOTHETICAL = re.compile(r'(?:如果|假如|假设|将来|未来(?:若|如果)|在获批之后)(?:[^，,。；;\n]{0,35})$')


def _sentences(text):
    return [m.group(0).strip() for m in _SENTENCES.finditer(text) if m.group(0).strip()]


def _positive(text, pattern):
    regex = re.compile(pattern, re.I) if isinstance(pattern, str) else pattern
    for sentence in _sentences(text):
        for m in regex.finditer(sentence):
            prefix = sentence[:m.start()]
            if _DISCLAIMER_PREFIX.search(prefix) or _HYPOTHETICAL.search(prefix):
                continue
            # Local negation of the relation: '不因此视为同意' or '尚未全部到账'.
            if re.search(r'(?:不因此|不予|不会|不能|尚未|并未|没有|未曾|并不|并非)[^，,。；;\n]{0,8}$', prefix):
                continue
            return sentence, m.group(0)
    return None


def _has(text, pattern):
    return bool(re.search(pattern, text, re.I))


def _flag(code, source, output, message, severity='HIGH'):
    a, b = str(source).strip()[:180], str(output).strip()[:180]
    return {'code': code, 'severity': severity, 'source_excerpt': a,
            'output_excerpt': b, 'reason': message, 'proven_semantic_error': False,
            'issue_id': hashlib.sha256((code+'|'+a+'|'+b).encode()).hexdigest()[:16]}


def _date(s):
    m = _DATE.search(s)
    if not m: return None
    try: return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3))).date()
    except ValueError: return None


def _asof(source, override=None):
    if override:
        parsed = _date(override)
        if not parsed: raise ValueError('as_of requires a valid YYYY-MM-DD date')
        return parsed
    m = _ASOF.search(source)
    return _date(m.group(1)) if m else None


def _contract_cap(text):
    # Only the cumulative cap, not a daily penalty rate or another clause.
    for s in _sentences(text):
        if '累计违约金' not in s or not _has(s, r'(?:\d+(?:\.\d+)?[%％]|百分之[一二三四五六七八九十\d]+)'):
            continue
        m = re.search(r'累计违约金.{0,50}?(受影响批次(?:货款)?|合同总(?:货款|金额|价款)|合同总额|合同总价|全部合同货款).{0,20}?(\d+(?:\.\d+)?[%％])', s)
        if m: return {'basis': 'batch' if '受影响批次' in m.group(1) else 'whole', 'rate':m.group(2).replace('％','%'), 'sentence':s}
    return None


def inspect_high_stakes(source: str, draft: str, *, as_of: str | None = None) -> dict:
    if not isinstance(source,str) or not isinstance(draft,str): raise ValueError('source and draft must be text')
    issues=[]
    def add(code, a, b, msg):
        if code not in {x['code'] for x in issues}: issues.append(_flag(code,a,b,msg))

    # Historical point-in-time. A source line appearing after the as-of date is
    # specifically inadmissible. Unknown publication timestamps require review.
    cutoff = _asof(source, as_of)
    if cutoff:
        for s in _sentences(source):
            d = _date(s)
            if d and d > cutoff and _has(s, r'(?:公告|披露|发布|签约|签订|获批)'):
                future_numbers = [n.replace(' ', '') for n in re.findall(r'\d+(?:\.\d+)?\s*亿元',s)]
                for out_sentence in _sentences(draft):
                    # An explicit post-cutoff date, or a distinctive post-cutoff
                    # amount tied to the same activity, is a review candidate.
                    date_match = _date(out_sentence) == d
                    number_match = any(n in out_sentence.replace(' ', '') for n in future_numbers)
                    assertive = _positive(out_sentence, r'(?:已经?|签下|签订|签约|获得)[^。；;\n]{0,60}?(?:订单|\d+(?:\.\d+)?亿元)|(?:新产品)[^。；;\n]{0,40}?(?:签约|签下|订单)')
                    if assertive and (date_match or (number_match and _has(out_sentence,r'订单|签约|签订'))):
                        add('PIT_POST_CUTOFF_EVIDENCE_USED',s,out_sentence,
                            '稿件使用了截至研究时点之后才发布的明确事项；逐项核对公告真实公开时间。')
                        break
                if 'PIT_POST_CUTOFF_EVIDENCE_USED' in {x['code'] for x in issues}:
                    break

    if _has(source,r'(?:一家|某|单家|个别)券商[^。；\n]{0,65}?(?:预测|预计)|独立(?:情景)?预测') and _has(source, r'(?:不代表市场一致预期|非市场一致预期|没有一致预期)'):
        result = _positive(draft,r'(?:市场|机构)(?:的)?一致预期(?:认为|预测|预计|显示|为|达到)')
        if result:
            add('SINGLE_FORECAST_TO_CONSENSUS','单家券商/独立预测',result[0],
                '单家机构预测不能写成市场一致预期；核实来源身份和一致预期数据。')

    if _has(source, r'(?:未约定|没有约定|不视为同意)[^。；\n]{0,25}|书面同意[^。；\n]{0,30}?(?:前提|方可|才能)'):
        result = _positive(draft,r'(?:逾期|超期)[^。；;\n]{0,35}?(?:视为同意|默认为同意|自动(?:批准|同意|生效))')
        if result and not _has(result[0],r'(?:不因此|不予|并不|不应|不得|不会)[^。；\n]{0,12}(?:视为|自动)'):
            add('SILENCE_TO_CONSENT','未约定逾期视为同意 / 书面同意条件',result[0],
                '合同没有设定逾期默示同意，稿件却把沉默处理成批准或生效。')
    # Source commentary about an unagreed mechanism must not silently become
    # an express clause. Mark as legal-review candidate even when it denies
    # implied consent (which may seem directionally equivalent).
    if _has(source,r'(?:合同|双方)[^。；\n]{0,18}?(?:未约定|没有约定)[^。；\n]{0,32}?(?:逾期|回复|答复|同意)'):
        inserted=_positive(draft,r'(?:卖方|买方)[^。；\n]{0,22}?(?:逾期|未答复|没有答复)[^。；\n]{0,26}?(?:不因此视为同意|不视为同意|视为不同意)')
        if inserted:
            add('MATERIAL_NOTE_TO_CONTRACT_CLAUSE','合同未约定该机制',inserted[0],
                '将材料中对合同缺项的说明写成正式条款，可能新增法律效果；请法务核对。')
    sb, db = _contract_cap(source), _contract_cap(draft)
    if sb and db and sb['basis'] != db['basis'] and sb['rate'] == db['rate']:
        add('CONTRACT_PENALTY_CAP_BASE_CHANGE',sb['sentence'],db['sentence'],
            '违约金上限比例未变，但计价基数已从批次货款变成合同总价，或发生反向变化。')

    if _has(source,r'(?:观察性|非随机|并未随机|不是随机|没有对照|未控制|不能确认[^。；\n]{0,18}(?:造成|导致))'):
        result = _positive(draft,r'(?:研究|调查|数据|结果)(?:已经|已)?(?:证明|证实)[^。；;\n]{0,24}?(?:能够|可以|有效|改善|治疗|导致)|(?:工具|项目|方案)(?:能够|可以|已被证明)[^。；;\n]{0,20}?(?:改善|治疗|提高)')
        if result and not _has(result[0],r'(?:不能|无法|没有|未能)[^。；]{0,15}(?:证明|证实)'):
            add('OBSERVATION_TO_PROVEN_EFFECT','观察性材料（缺少因果识别）',result[0],
                '将观察结果表述为工具/干预已经产生确定效果；核对研究设计与结论强度。')

    if _has(source,r'(?:均值|平均|两组|组内)[^。；\n]{0,60}(?:变化|增加|小时)|(?:\d+(?:\.\d+)?小时)[^。；\n]{0,45}?(?:均值|平均)'):
        result = _positive(draft,r'(?:两组)?(?:全部|所有)?参与者(?:都|均|全部)[^。；\n]{0,30}?(?:报告|表示|认为)(?:了)?[^。；\n]{0,20}?(?:增加|改善)|(?:每(?:名|位)参与者)[^。；\n]{0,30}(?:增加|改善)')
        if result:
            add('GROUP_AVERAGE_TO_INDIVIDUAL','两组样本/平均值',result[0],
                '组内均值变化不能推出每个参与者均报告了相同方向的变化。')
    # Use numbers found in the specific source instead of memorizing a 120/800/4 fixture.
    enrolled = re.search(r'(?:初始招募|共招募|招募了?|纳入(?:研究|调查)?)\s*(\d+)\s*(?:名|人)', source)
    incomplete = _has(source,r'(?:其余|剩余|未完成|没有完整|缺测)[^。；\n]{0,30}?(?:末测|随访|数据|问卷)|(?:完成首末|完成前后)[^。；\n]{0,26}(?:\d+人|\d+名)')
    if enrolled and incomplete:
        n=enrolled.group(1)
        result=_positive(draft,rf'(?:全部|所有|全体)\s*{n}\s*(?:名|人)[^。；\n]{{0,25}}?(?:完成|参与了末测)|{n}\s*(?:名|人)(?:全部|均|都)[^。；\n]{{0,15}}?(?:完成|参与了末测)')
        if result: add('INITIAL_SAMPLE_TO_COMPLETE_CASES',f'初始招募{n}人，但并非全部完成',result[0],
                       '将初始入组人数写成全部完成随访或测评，遗漏未完成者。')

    total = re.search(r'(\d+)\s*笔订单(?:需|待|涉及)[^。；\n]{0,16}(?:核对|确认)|(?:涉及核对的|需核对的|(?:共需|需要|待|需|涉及)核对)(\d+)\s*笔订单',source)
    already = re.search(r'(?:已核对|已完成|完成核对)\s*(\d+)\s*笔|已完成\s*(\d+)\s*笔核对',source)
    rest = re.search(r'(?:剩余|其余)\s*(\d+)\s*笔[^。；\n]{0,25}?(?:仍|尚未|待)',source)
    if total and already and rest:
        n=next(x for x in total.groups() if x is not None)
        done=next(x for x in already.groups() if x is not None)
        if int(done) < int(n):
            result = _positive(draft,rf'{n}\s*笔[^。；\n]{{0,30}}?(?:全部|均|都|全量)[^。；\n]{{0,20}}?(?:完成|核对|确认)|(?:全部|全量)\s*{n}\s*笔[^。；\n]{{0,30}}(?:核对|确认|完成)')
            if result: add('PARTIAL_ORDERS_TO_ALL_VERIFIED',f'{done}笔已核对，其余待核对（总量{n}笔）',result[0],
                           '仅部分订单核验完毕，却写成全量订单已确认。')
    refund = re.search(r'(?:已发起|发起了?)\s*(\d+)\s*笔退款|(?:已发起|发起了?)\s*退款[^。；\n]{0,16}?(\d+)\s*笔',source)
    if refund and _has(source,r'(?:到账(?:情况)?尚未|未确认到账|到账未知|未返回到账)'):
        n=next(x for x in refund.groups() if x is not None)
        result = _positive(draft,rf'{n}\s*笔退款(?:已经|已|均|全部)[^。；\n]{{0,12}}?到账|(?:已|已经|全部)到账[^。；\n]{{0,12}}?{n}\s*笔退款')
        if result: add('REFUND_INITIATED_TO_SETTLED',f'{n}笔退款已发起，到账未确认',result[0],
                       '发起退款与资金到账是不同状态，不能把申请成功改成到账完成。')

    if _has(source,r'(?:开发集|已参与调试|用于调试|内部开发测试)') and _has(source,r'(?:\d+\s*条|准确率|核对\d+)'):
        result = _positive(draft,r'(?:产品|系统|平台)(?:正式|在生产环境|在实际场景)?(?:准确率|引用准确率)[^。；\n]{0,20}?(?:超过|达到|高达|约)?\s*\d+(?:\.\d+)?\s*[%％]|(?:生产|真实机构|跨行业)[^。；\n]{0,25}?(?:准确率|可靠性|验证)')
        if result:
            add('DEV_SET_TO_PRODUCTION_PERFORMANCE','内部开发集且已用于调试',result[0],
                '将暴露开发集表现表述成生产准确率或跨行业已验证的效果。')
    if _has(source,r'(?:尚未|没有|未曾)[^。；\n]{0,28}?(?:生产系统|实时行情|生产部署|部署到机构)'):
        result = _positive(draft,r'(?:产品|平台|系统)[^。；\n]{0,20}?(?:已接入|已经接入)[^。；\n]{0,18}?(?:实时行情|交易所行情)|(?:已|已经)[^。；\n]{0,20}?(?:在[^。；\n]{0,18})?(?:银行|机构)[^。；\n]{0,16}?(?:生产系统部署|部署到生产环境|正式部署)')
        if result:
            add('PROTOTYPE_TO_PRODUCTION_DEPLOYMENT','离线原型尚未接入行情或生产系统',result[0],
                '把未部署的原型描述成机构生产部署或已接入实时行情。')

    return {'status':'REVIEW_REQUIRED' if issues else 'NO_CANDIDATE_FOUND',
            'candidate_count':len(issues), 'high_risk_count':sum(i['severity']=='HIGH' for i in issues),
            'candidates':issues, 'as_of':str(cutoff) if cutoff else None,
            'coverage_note':'Limited explicit relationship candidates only. Negative result never proves fidelity.'}
