#!/usr/bin/env python3
"""Conservative, offline *candidate* checks for high-risk semantic drift.

Not a semantic equivalence oracle. It links comparison operators to nearby
subjects, thresholds and (when present) conditional action. It errs on the side
of review: undetected changes remain possible, and warnings can be false positives.
"""
from __future__ import annotations
from collections import Counter
import re

try:
    from .document_spans import mask_text
except ImportError:
    from document_spans import mask_text

# Ordered longest to shortest. Do not merge exclusive and inclusive comparisons.
OPERATORS = (
    ('不高于', '<='), ('不大于', '<='), ('不超过', '<='), ('小于等于', '<='),
    ('不低于', '>='), ('不少于', '>='), ('大于等于', '>='), ('未达到', '<'),
    ('不及', '<'), ('低于', '<'), ('少于', '<'), ('小于', '<'), ('不足', '<'),
    ('未达', '<'), ('高于', '>'), ('超过', '>'), ('大于', '>'), ('多于', '>'),
    ('至少', '>='), ('至多', '<='), ('达到', '>='), ('以上', '>='), ('以下', '<='),
    ('≤', '<='), ('≥', '>='), ('＜', '<'), ('＞', '>'), ('<', '<'), ('>', '>'),
)
OP_RE = '|'.join(re.escape(s) for s, _ in OPERATORS)
OP_MAP = dict(OPERATORS)
VALUE = r'(?P<value>\d{1,12}(?:[.,]\d+)?\s*(?:%|％|亿元|万元|元|个工作日|工作日|分钟|小时|秒|个|人|年|天|倍|bps|BP|bp)?)'
THRESHOLD = re.compile(rf'(?P<operator>{OP_RE})\s*{VALUE}')
POSTFIX_THRESHOLD = re.compile(r'(?P<subject>[\u4e00-\u9fffA-Za-z]{2,22})\s*(?P<value>\d+(?:[.]\d+)?\s*(?:%|％|亿元|万元|元|倍))\s*(?P<operator>以上|以下)')
SCOPED_SEP = re.compile(r'[\n。！？；;，,：:（）()]')
DEONTIC = re.compile(r'(?P<modality>不允许|不可以|不能|无需|不需要|不得|禁止|严禁|应当|必须|应该|须|可以|允许)\s*(?P<action>[^。！？；；\n，,]{2,45})')
DEONTIC_MAP = {'不允许':'FORBID','不可以':'FORBID','不能':'FORBID','无需':'NOT_REQUIRED','不需要':'NOT_REQUIRED','应该':'REQUIRE','不得':'FORBID','禁止':'FORBID','严禁':'FORBID',
               '应当':'REQUIRE','必须':'REQUIRE','须':'REQUIRE',
               '可以':'ALLOW','允许':'ALLOW'}
CONDITION_START = re.compile(r'^(?:若|如果|当|倘若|在|对于|且|则|以及|或|并|因|其)')
NEGATIVE = re.compile(r'(不允许|不可以|不得|未获|无需|不需要|不应|无权|不得以|不能)')
DIRECTION = re.compile(r'(增长|上升|提高|增加|下降|下滑|降低|减少)')
DIRECTION_MAP = {'增长':'UP','上升':'UP','提高':'UP','增加':'UP',
                 '下降':'DOWN','下滑':'DOWN','降低':'DOWN','减少':'DOWN'}
PUNCT = re.compile(r'[\s\u3000，,。；;、（）()]')


def _visible(text: str) -> tuple[str, list[str]]:
    return_mask, _, warnings = mask_text(text)
    return return_mask, warnings


def _subject(prefix: str) -> str:
    # Anchor to immediate local comparison context; avoid inventing distant subjects.
    tail = SCOPED_SEP.split(prefix)[-1].strip()
    tail = CONDITION_START.sub('', tail).strip()
    # Remove common conditional introductory words without consuming the actual metric.
    tail = re.sub(r'^(?:满足|累计|实际|预计|期末|测算|公司的|公司|项目|本项目)', '', tail)
    tail = re.sub(r'[的 ]+$', '', tail)
    return tail[-22:]


def _normalize_metric_subject(subject: str, value: str) -> str:
    # A time-measure qualifier can be omitted without changing the measured
    # wait/duration concept; only apply to an explicit time unit.
    if re.search(r'(?:分钟|小时|秒|天|工作日)$', value):
        return re.sub(r'(?:用时|耗时)$', '', subject)
    return subject


def _canon_value(v: str) -> str:
    v = re.sub(r'\s+', '', v).replace('％','%').replace(',','')
    return v


def thresholds(text: str) -> list[dict]:
    visible, _ = _visible(text)
    found = []
    for m in THRESHOLD.finditer(visible):
        start = m.start()
        # Avoid treating numeric ranges, URLs and code strings as comparators.
        prior = visible[max(0, start - 70):start]
        subj = _normalize_metric_subject(_subject(prior), _canon_value(m.group('value')))
        if not subj:
            continue
        found.append({
            'subject': subj,
            'operator': OP_MAP[m.group('operator')],
            'value': _canon_value(m.group('value')),
            'surface': m.group(0),
            'offset': start,
        })
    # Postfix inclusive comparisons, e.g. 回款率80%以上 or 流失率5%以下.
    for m in POSTFIX_THRESHOLD.finditer(visible):
        subj=_subject(m.group('subject'))
        if not subj:continue
        found.append({'subject':subj,'operator':OP_MAP[m.group('operator')],
                      'value':_canon_value(m.group('value')),'surface':m.group(0),'offset':m.start()})
    return sorted(found,key=lambda x:x['offset'])


def deontics(text: str) -> list[dict]:
    visible, _ = _visible(text)
    found=[]
    for m in DEONTIC.finditer(visible):
        # This narrow idiom expresses an evaluation, not permission to act.
        # Keep genuine permissions such as “可以说明原因” in the review path.
        if m.group('modality') == '可以' and m.group('action').startswith('说是'):
            continue
        action = PUNCT.sub('', m.group('action'))
        # '必须满足...' and '可以满足...' have same lexical action for comparisons.
        found.append({'modality': DEONTIC_MAP[m.group('modality')],
                      'action': action[:45], 'surface':m.group(0), 'offset':m.start()})
    return found


def directions(text: str) -> list[dict]:
    visible, _ = _visible(text)
    found=[]
    for m in DIRECTION.finditer(visible):
        prefix = _subject(visible[max(0, m.start()-65):m.start()])
        if prefix:
            found.append({'subject':prefix,'direction':DIRECTION_MAP[m.group(0)],
                          'surface':m.group(0),'offset':m.start()})
    return found



# Stronger anchors than free-form nearest-word prefixes. We compare rate-bearing
# trends for the same named metric even when the sentence is reordered.
_TREND_METRICS = (
    '经营活动产生的现金流量净额', '经营活动现金流量净额', '经营现金流量净额',
    '经营现金流', '归母净利润', '扣非净利润', '营业收入', '订单金额',
    '应收账款', '净利润', '毛利率', '存货', '收入', '利润', '订单',
)
_TREND_METRIC_PATTERN = re.compile('|'.join(re.escape(x) for x in sorted(_TREND_METRICS, key=len, reverse=True)))
_TREND_RATE = re.compile(r'(?:同比|环比|较(?:上年|去年|年初|同期)[^，。；]{0,8})?\s*(?P<dir>增长|上升|提高|增加|下降|下滑|降低|减少)\s*(?P<rate>\d+(?:\.\d+)?\s*[%％])')
_TREND_CLAUSE = re.compile(r'[^。！？；;\n]+')
_TREND_ALIAS = {'经营活动产生的现金流量净额':'经营现金流',
                '经营活动现金流量净额':'经营现金流',
                '经营现金流量净额':'经营现金流',
                '经营现金流':'经营现金流'}


def trend_facts(text: str) -> list[dict]:
    """Recognize metric+numeric-rate+polarity assertions, ignoring repeated prose mentions.

    Returns a limited factual candidate set. A missing assertion is NOT proof
    that the meaning was preserved and a perfect match is NOT semantic equivalence.
    """
    visible,_ = _visible(text)
    found={}
    for clause in _TREND_CLAUSE.finditer(visible):
        item=clause.group(0)
        metrics=list(_TREND_METRIC_PATTERN.finditer(item))
        if not metrics: continue
        for m in _TREND_RATE.finditer(item):
            eligible=[x for x in metrics if x.end()<=m.start()]
            if not eligible: continue
            last=eligible[-1]
            if m.start()-last.end()>65: continue
            metric=_TREND_ALIAS.get(last.group(),last.group())
            rate=_canon_value(m.group('rate'))
            direction=DIRECTION_MAP[m.group('dir')]
            # Repeated facts across narrative paragraphs count once; keeping both
            # polarity assertions in same source remains visible as a conflict.
            found[(metric,rate,direction)]={'metric':metric,'rate':rate,'direction':direction,
                                            'offset':clause.start()+m.start()}
    return list(found.values())


# Bounded V1.8 checks: explicit named companies, locally written financial
# amounts, a small set of attribution phrases and metric-to-metric comparisons.
# No inference of a missing company, a source's authority or a pronoun referent.
_SENTENCE = re.compile(r'[^。！？；;\n]+')
_LOCAL_CLAUSE = re.compile(r'[^。！？；;，,\n]+')
_FACT_PERIOD = re.compile(r'20\d{2}年(?:第?[一二三四1234]季度|[Hh][12]|上半年|下半年)?')
_FACT_VALUE = re.compile(r'(?P<value>[-+]?\d[\d,]*(?:\.\d+)?)(?P<unit>亿元人民币|亿元|万元|万台|万件|万吨|美元|%|％|元|吨|台|件|股|倍)')
_ENTITY = re.compile(r'[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9·&]{0,18}?(?:公司|集团)')
_SOURCE_RULES = (
    ('AUDITED', r'经(?:过)?审计确认|审计(?:报告)?(?:确认|显示|指出)|经审计(?:的)?(?:财务报表|财报)(?:显示|确认)?'),
    ('MANAGEMENT', r'管理层(?:表示|称|预计|预测|认为|指引|目标)|(?:公司|企业)(?:表示|称)'),
    ('ISSUER_DISCLOSURE', r'(?:公司|企业)披露|(?:公司公告|年报|季报|财报|公告)(?:显示|披露|记载)'),
    ('THIRD_PARTY', r'(?:第三方(?:调查|报告)|机构(?:预测|报告)|券商(?:预测|报告))(?:显示|预计|认为|称)?'),
    ('ASSUMPTION', r'(?:研究|模型)(?:假设|测算)|(?:研究模型|模型|本研究|研究)(?=以[^。！？；;\n]{1,80}(?:作为假设|为假设))|情景测算(?:显示)?'),
    ('MARKET_IMPLIED', r'(?:市场|当前股价|当前估值)隐含'),
)
_SOURCE_RE = re.compile('|'.join(f'(?P<S{i}>{p})' for i, (_, p) in enumerate(_SOURCE_RULES)))
_REL_TERM = r'(?:营业收入|收入|归母净利润|扣非净利润|净利润|利润|经营现金流)(?:增长速度|增长率|增速)'
_RELATIVE = re.compile(rf'(?P<left>{_REL_TERM})\s*(?:明显|显著|略微|略)?\s*(?P<op>不高于|不低于|快于|慢于|高于|低于|超过|不及|大于|小于|等于)\s*(?P<right>{_REL_TERM})')
_REL_OPS = {'不高于':'<=', '不低于':'>=', '快于':'>', '慢于':'<', '高于':'>',
            '低于':'<', '超过':'>', '不及':'<', '大于':'>', '小于':'<', '等于':'='}
_REL_REVERSE = {'>':'<', '<':'>', '>=':'<=', '<=':'>=', '=':'='}


def _named_entity(prefix: str) -> str | None:
    prefix = _SOURCE_RE.sub('', _FACT_PERIOD.sub('', prefix))
    prefix = re.sub(r'^(?:(?:据|根据|其中|同期|此外|同时|预计|预测|但是|然而|由于|所以|尽管|虽然|以及|如果|与|及|而|若)\s*)+', '', prefix.strip())
    matches = list(_ENTITY.finditer(prefix))
    if len(matches) != 1:
        return None
    name = matches[-1].group()
    return None if name in {'该公司', '本公司', '这家公司', '一家企业公司'} else name


def entity_metric_facts(text: str) -> list[dict]:
    """Read only explicitly written company/metric/value bindings in one clause."""
    visible, _ = _visible(text)
    result = []
    for clause in _LOCAL_CLAUSE.finditer(visible):
        content = clause.group()
        for metric in _TREND_METRIC_PATTERN.finditer(content):
            prefix = content[:metric.start()]
            entity = _named_entity(prefix)
            if entity is None:
                continue
            tail = content[metric.end():]
            value = _FACT_VALUE.search(tail[:35])
            if value is None:
                continue
            inter = tail[:value.start()]
            if len(inter) > 18 or _FACT_PERIOD.search(inter) or _TREND_METRIC_PATTERN.search(inter):
                continue
            periods = _FACT_PERIOD.findall(prefix)
            result.append({'entity':entity, 'metric':metric.group(),
                           'period':periods[-1] if periods else None,
                           'value':_canon_value(value.group('value')),
                           'unit':value.group('unit').replace('％','%'),
                           'offset':clause.start()+metric.start()})
    return result


def attribution_facts(text: str) -> list[dict]:
    """Bind recognized source roles to explicit sentence-level claim anchors.

    Multiple distinct sources in one sentence are left to manual review. Numeric
    anchors tolerate local reordering; nonnumeric anchors require the same words.
    """
    visible, _ = _visible(text)
    result = []
    for sentence in _SENTENCE.finditer(visible):
        content = sentence.group()
        roles = {_SOURCE_RULES[int(m.lastgroup[1:])][0] for m in _SOURCE_RE.finditer(content)}
        if len(roles) > 1:
            continue
        claim = _SOURCE_RE.sub('', content)
        claim = re.sub(r'^\s*(?:据|根据|按照)\s*', '', claim)
        numeric = []
        for metric in _TREND_METRIC_PATTERN.finditer(claim):
            tail = claim[metric.end():]
            value = _FACT_VALUE.search(tail[:35])
            if value and not _TREND_METRIC_PATTERN.search(tail[:value.start()]) and not _FACT_PERIOD.search(tail[:value.start()]):
                numeric.append((metric.group(), _canon_value(value.group('value')), value.group('unit').replace('％','%')))
        if numeric:
            companies = tuple(sorted({x['entity'] for x in entity_metric_facts(claim)}))
            key = ('numeric', tuple(sorted(numeric)), tuple(sorted(set(_FACT_PERIOD.findall(claim)))), companies)
        else:
            literal = PUNCT.sub('', claim)
            if len(literal) < 2:
                continue
            key = ('literal', literal)
        result.append({'claim_key':key, 'roles':tuple(sorted(roles)), 'offset':sentence.start()})
    return result


def relative_comparisons(text: str) -> list[dict]:
    """Canonicalize a limited comparison so an equivalent inverse remains equal."""
    visible, _ = _visible(text)
    result = []
    for sentence in _SENTENCE.finditer(visible):
        for m in _RELATIVE.finditer(sentence.group()):
            left = m.group('left').replace('增长速度', '增速')
            right = m.group('right').replace('增长速度', '增速')
            op = _REL_OPS[m.group('op')]
            if left > right:
                left, right, op = right, left, _REL_REVERSE[op]
            entity = _named_entity(sentence.group()[:m.start()])
            result.append({'left':left, 'right':right, 'operator':op,
                           'entity':entity, 'offset':sentence.start()+m.start()})
    return result


def _group(items, key_fields, value_fields):
    grouped = {}
    for item in items:
        key = tuple(item[f] for f in key_fields)
        grouped.setdefault(key, Counter())[tuple(item[f] for f in value_fields)] += 1
    return grouped


def _explicit_relation_changes(source: str, edited: str) -> list[dict]:
    issues = []
    for code, extractor, keys, values, reason in (
        ('ENTITY_METRIC_BINDING_CHANGE', entity_metric_facts,
         ('entity','metric','period','unit'), ('value',),
         'Amounts attached to the same explicit company/metric/period differ; verify each attribution.'),
        ('SOURCE_ATTRIBUTION_CHANGE', attribution_facts,
         ('claim_key',), ('roles',),
         'A matching claim has a different source role, or its attribution was removed; verify evidence status.'),
        ('RELATIVE_COMPARISON_CHANGE', relative_comparisons,
         ('entity','left','right'), ('operator',),
         'The relationship between the same explicit metrics changed; verify comparison direction.'),
    ):
        before, after = extractor(source), extractor(edited)
        a, b = _group(before, keys, values), _group(after, keys, values)
        changed = [k for k in a.keys() & b.keys() if a[k] != b[k]]
        for key in sorted(changed, key=repr):
            issues.append(_signal(code, 'HIGH',
                {'key':key,'values':list(a[key].elements())},
                {'key':key,'values':list(b[key].elements())}, reason))
        # New, dropped or structurally altered bindings are unresolved candidates,
        # never assigned an inferred entity/source simply to obtain a match.
        if code != 'SOURCE_ATTRIBUTION_CHANGE':
            removed, added = a.keys()-b.keys(), b.keys()-a.keys()
            if removed or added:
                issues.append(_signal(code.replace('_CHANGE','_UNMATCHED'), 'MEDIUM',
                    [repr(k) for k in sorted(removed,key=repr)],
                    [repr(k) for k in sorted(added,key=repr)],
                    'An explicit relation could not be aligned; wording changes may be equivalent.'))
    # If the claim was also rewritten, source-role changes still need review,
    # although the rule cannot reliably tie the new wording to the old claim.
    roles = lambda t: Counter(_SOURCE_RULES[int(m.lastgroup[1:])][0] for m in _SOURCE_RE.finditer(_visible(t)[0]))
    a, b = roles(source), roles(edited)
    if a != b and not any(x['code']=='SOURCE_ATTRIBUTION_CHANGE' for x in issues):
        issues.append(_signal('SOURCE_ATTRIBUTION_UNMATCHED', 'MEDIUM',dict(a),dict(b),
            'Recognized attribution phrases changed without a reliable claim match; review the source context.'))
    return issues


# V1.9.2: a deliberately small information/actual-state check. Only align a
# literal object and an explicit local scope; do not resolve pronouns, infer
# missing actors, or treat every reporting verb as an evidential operator.
_INFO_GAP = re.compile(r'(?P<scope>.*?)(?:没有|并未|尚未|未曾|未)(?:明确)?(?P<verb>提供|说明|披露|记载|列明|记录|交代|提及)(?P<topic>.+)')
_ACTUAL_STATE = re.compile(r'(?P<scope>.*?)(?P<state>尚未|并未|还未|仍未|未曾|没有|未|已经|已)(?P<verb>设定|制定|批准|执行|实施|落实)(?P<topic>.+)')
_STATE_NOUN = re.compile(r'[\u4e00-\u9fffA-Za-z0-9（）()、\s]{2,70}(?:安排|计划|方案|流程|措施|规则|标准|条件|预算|制度|决议|政策|合同|订单|任务|项目|操作|工作)$')
_STATE_SCOPE = re.compile(r'(?:原|该|本|这份)?(?P<scope>计划|方案|项目|公司|企业|团队|部门)$')
_NAMED_STATE_SCOPE = re.compile(r'(?P<scope>[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9·&]{0,16}(?:公司|集团|项目|团队|部门))(?:(?:的)?(?:原|该|本)?(?:报告|材料|公告|文件|计划|方案))?$')
_NON_ASSERTED_STATE = re.compile(r'如果|假如|假设|假定|倘若|若|一旦|是否|能否|可能|或许|预计|预测|据称|传闻|不清楚|无法(?:确认|判断)|(?:未能|不能)确认|未(?:确认|查明)|有待(?:确认|核实)|请问|例如|比如')


def _information_scope(prefix: str, *, material: bool) -> str | None:
    prefix = re.sub(r'\s+', '', prefix)
    if material:
        prefix = re.sub(r'(?:之中|中)$', '', prefix)
    generic = _STATE_SCOPE.fullmatch(prefix)
    if generic:
        return generic.group('scope')
    named = _NAMED_STATE_SCOPE.fullmatch(prefix)
    if named and len(re.findall(r'公司|集团|项目|团队|部门', named.group('scope'))) == 1:
        return named.group('scope')
    # A bare report cannot establish which company/project the edited sentence
    # concerns. Unknown or implicit scope is left to contextual review.
    return None


def _information_state_facts(text: str) -> tuple[list[dict], list[dict]]:
    visible, _ = _visible(text)
    gaps, actual = [], []
    for sentence in _SENTENCE.finditer(visible):
        content = sentence.group()
        # A following question mark or a recognized conditional/uncertainty
        # phrase makes this small parser abstain for the whole sentence.
        if (sentence.end() < len(visible) and visible[sentence.end()] in '？?') or '?' in content or _NON_ASSERTED_STATE.search(content):
            continue
        for clause in _LOCAL_CLAUSE.finditer(content):
            start = sentence.start() + clause.start()
            end = sentence.start() + clause.end()
            # Do not concatenate words across a masked quotation/code span.
            if text[start:end] != visible[start:end]:
                continue
            leading = len(clause.group()) - len(clause.group().lstrip())
            item = clause.group().strip()
            match = _INFO_GAP.fullmatch(item)
            information = match is not None
            if match is None:
                match = _ACTUAL_STATE.fullmatch(item)
            if match is None:
                continue
            scope = _information_scope(match.group('scope'), material=information)
            topic = re.sub(r'\s+', '', match.group('topic'))
            if scope is None or not _STATE_NOUN.fullmatch(topic):
                continue
            start += leading
            fact = {'scope': scope, 'topic': topic, 'verb': match.group('verb'),
                    'state': 'INFORMATION_MISSING' if information else
                             'DONE' if match.group('state') in {'已经', '已'} else 'NOT_DONE',
                    'surface': text[start:start + len(item)], 'offset': start, 'end': start + len(item)}
            (gaps if information else actual).append(fact)
    return gaps, actual


def _information_state_changes(source: str, edited: str) -> list[dict]:
    gaps, prior_actual = _information_state_facts(source)
    _, new_actual = _information_state_facts(edited)
    prior_keys = {(x['scope'], x['topic'], x['verb'], x['state']) for x in prior_actual}
    gaps_by_topic = {}
    for gap in gaps:
        gaps_by_topic.setdefault((gap['scope'], gap['topic']), gap)
    issues, seen = [], set()
    for after in new_actual:
        key = (after['scope'], after['topic'], after['verb'], after['state'])
        before = gaps_by_topic.get(key[:2])
        if before is None or key in prior_keys or key in seen:
            continue
        seen.add(key)
        issues.append(_signal('INFORMATION_TO_ACTUAL_STATE', 'HIGH', before, after,
            'An information gap became an asserted actual state for the same literal scope/object; '
            'verify whether the material or authorized additional evidence establishes that state.'))
    return issues


# V1.9.3: compare possible directions, not only the presence of a negative word.
# These are narrow literal financial/operational metrics, not a word blacklist.
_RANGE_METRICS = ('工资支出', '人工成本', '人员数量', '员工人数', '订单数量',
                  '营业收入', '经营现金流', '毛利率', '收入', '利润', '存货', '产量', '销量')
_RANGE_METRIC = '|'.join(re.escape(x) for x in sorted(_RANGE_METRICS, key=len, reverse=True))
_RANGE_TERMS = {
    **{p + v: (0, 1) for p in ('未', '没有', '并未', '尚未') for v in ('减少', '下降', '降低')},
    **{p + v: (-1, 0) for p in ('未', '没有', '并未', '尚未') for v in ('增加', '上升', '提高')},
    '保持不变': (0,), '维持不变': (0,), '没有变化': (0,), '未发生变化': (0,),
    '增加': (1,), '上升': (1,), '提高': (1,), '减少': (-1,), '下降': (-1,), '降低': (-1,),
}
_RANGE_TERM = '|'.join(re.escape(x) for x in sorted(_RANGE_TERMS, key=len, reverse=True))
_RANGE_SUBJECT_FIRST = re.compile(rf'(?P<prefix>.*?)(?P<metric>{_RANGE_METRIC})(?:也|均|都)?(?P<term>{_RANGE_TERM})')
_RANGE_VERB_FIRST = re.compile(rf'(?P<prefix>.*?)(?P<term>{_RANGE_TERM})(?P<metric>{_RANGE_METRIC})')
_RANGE_PERIOD = re.compile(r'20\d{2}年(?:第?[一二三四1234]季度|[Hh][12]|上半年|下半年)?|(?:本|上|下)(?:月|季度|半年|期)|今年|去年|同比|环比|较(?:上月|上年|上期|去年|年初|同期)')
_RANGE_ACTOR = re.compile(r'[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9·&]{0,16}?(?:公司|集团)')
_RANGE_GENERIC_ACTORS = {'该公司', '本公司', '这家公司', '该部门', '该团队'}
_RANGE_NON_ASSERTED = re.compile(r'计划|目标|要求|建议|承诺|必须|不得|应当|应该|拟|将|不会|基本|大致|差不多|未明显|没有明显')
_RANGE_PREFIX = re.compile(r'(?:(?:也|并|且|同时|其中|此外|目前|当前|同期|本期|公司|企业|的))*')


def _range_actors(text: str) -> set[str]:
    names = set()
    for match in _RANGE_ACTOR.finditer(_RANGE_PERIOD.sub('', text)):
        name = re.sub(r'^(?:据|根据|按|按照|由|向|为|对|与|及|和|或|我们)+', '', match.group())
        if name not in _RANGE_GENERIC_ACTORS and name not in {'公司', '集团'}:
            names.add(name)
    return names


def direction_ranges(text: str) -> list[dict]:
    """Read a small set of locally stated metric/direction assertions.

    Named actors may precede the clause within the same sentence. Periods and
    comparison qualifiers must occur in the clause itself; no distant subject,
    time, source role or implicit comparison baseline is reconstructed.
    """
    visible, _ = _visible(text)
    facts = []
    for sentence in _SENTENCE.finditer(visible):
        content = sentence.group()
        if ((sentence.end() < len(visible) and visible[sentence.end()] in '？?')
                or '?' in content or _NON_ASSERTED_STATE.search(content)
                or _RANGE_NON_ASSERTED.search(content) or _SOURCE_RE.search(content)):
            continue
        for clause in _LOCAL_CLAUSE.finditer(content):
            start, end = sentence.start() + clause.start(), sentence.start() + clause.end()
            if text[start:end] != visible[start:end]:
                continue
            item = clause.group().strip()
            compact = re.sub(r'\s+', '', item)
            match = _RANGE_SUBJECT_FIRST.fullmatch(compact) or _RANGE_VERB_FIRST.fullmatch(compact)
            if not match:
                continue
            prefix = match.group('prefix')
            periods = tuple(sorted(_RANGE_PERIOD.findall(prefix)))
            remainder = _RANGE_ACTOR.sub('', _RANGE_PERIOD.sub('', prefix))
            if not _RANGE_PREFIX.fullmatch(remainder):
                continue
            actors = _range_actors(content[:clause.start()] + prefix)
            if len(actors) > 1:
                continue
            start += len(clause.group()) - len(clause.group().lstrip())
            facts.append({'entity': next(iter(actors)) if actors else None,
                          'metric': match.group('metric'), 'periods': periods,
                          'allowed_directions': list(_RANGE_TERMS[match.group('term')]),
                          'surface': text[start:start + len(item)], 'offset': start,
                          'end': start + len(item)})
    return facts


def _direction_range_changes(source: str, edited: str, *, materials: bool = False) -> list[dict]:
    before, after = direction_ranges(source), direction_ranges(edited)
    visible = _visible(source)[0] + '\n' + _visible(edited)[0]
    # Unnamed local assertions are not aligned through named third parties.
    # Multiple time frames also make an unqualified clause ambiguous.
    has_named_actors = bool(_range_actors(visible))
    multiple_periods = len(set(_RANGE_PERIOD.findall(visible))) > 1
    def group(facts):
        result = {}
        for fact in facts:
            key = (fact['entity'], fact['metric'], fact['periods'])
            result.setdefault(key, []).append(fact)
        return result

    groups = group(before)
    # An edit compares the whole aligned assertion set on both sides. Otherwise
    # redundant/weaker sentences retained beside a precise one falsely appear
    # to broaden the source. New writing still checks each asserted claim.
    targets = ([(key, [fact]) for key, facts in group(after).items() for fact in facts]
               if materials else list(group(after).items()))
    issues, seen = [], set()
    for key, target_assertions in targets:
        if (key not in groups or (key[0] is None and has_named_actors)
                or (not key[2] and multiple_periods)):
            continue
        assertions = groups[key]
        possible = set.intersection(*(set(f['allowed_directions']) for f in assertions))
        claimed = set.intersection(*(set(f['allowed_directions']) for f in target_assertions))
        signature = (key, tuple(sorted(claimed)))
        if signature in seen:
            continue
        seen.add(signature)
        if possible and (possible == claimed or (materials and possible <= claimed)):
            continue
        basis = dict(assertions[0], combined_allowed_directions=sorted(possible),
                     supporting_statements=assertions)
        target = dict(target_assertions[0], combined_allowed_directions=sorted(claimed),
                      supporting_statements=target_assertions)
        if not possible:
            issues.append(_signal('DIRECTION_RANGE_SOURCE_CONFLICT', 'MEDIUM', basis, target,
                'Locally aligned source statements have conflicting direction ranges; review their scopes and sources.'))
        else:
            issues.append(_signal('DIRECTION_RANGE_CHANGE', 'HIGH', basis, target,
                'A matching metric has a different possible direction range; unchanged is narrower than not decreased/increased. '
                'Verify the actor, comparison basis and any additional evidence.'))
    return issues


def inspect_material_claims(source: str, drafted: str) -> dict:
    """Only inspect aligned range assertions; selection and derivation stay legal."""
    issues = _direction_range_changes(source, drafted, materials=True)
    _, w1 = _visible(source)
    _, w2 = _visible(drafted)
    warnings = list(dict.fromkeys(w1 + w2))
    high = sum(x['severity'] == 'HIGH' for x in issues)
    return {'status': 'BLOCK_UNTIL_REVIEW' if high else 'REVIEW_REQUIRED' if issues or warnings else 'NO_CANDIDATE_FOUND',
            'candidates': issues, 'candidate_count': len(issues), 'high_risk_count': high,
            'parsing_warnings': warnings, 'coverage': 'ALIGNED_DIRECTION_RANGES_ONLY',
            'semantic_equivalence_proven': False,
            'warning': 'Only a limited set of explicitly aligned range claims is checked. This does not validate all material-to-report reasoning.'}


def _signal(code: str, severity: str, before, after, explanation: str):
    return {'code':code,'severity':severity,'before':before,'after':after,'reason':explanation,
            'proven_semantic_error':False}


def inspect(source: str, edited: str) -> dict:
    src, w1 = _visible(source)
    dst, w2 = _visible(edited)
    warnings = list(dict.fromkeys(w1+w2))
    issues=[]
    a,b=thresholds(source),thresholds(edited)
    left = Counter((x['subject'],x['value'],x['operator']) for x in a)
    right= Counter((x['subject'],x['value'],x['operator']) for x in b)
    # For identical subject+threshold, a comparator change is a high-risk candidate.
    left_groups={}
    right_groups={}
    for x in a: left_groups.setdefault((x['subject'],x['value']),[]).append(x['operator'])
    for x in b: right_groups.setdefault((x['subject'],x['value']),[]).append(x['operator'])
    seen=set()
    for key in left_groups.keys() & right_groups.keys():
        if Counter(left_groups[key]) != Counter(right_groups[key]):
            issues.append(_signal('COMPARATOR_DIRECTION_CHANGE','HIGH',
                {'subject':key[0],'threshold':key[1],'ops':left_groups[key]},
                {'subject':key[0],'threshold':key[1],'ops':right_groups[key]},
                'Operator changes for a matching subject and threshold; verify against original.'))
            seen.add(key)
    missing = list((left-right).elements())
    added = list((right-left).elements())
    if missing or added:
        rest_left=[x for x in missing if (x[0],x[1]) not in seen]
        rest_right=[x for x in added if (x[0],x[1]) not in seen]
        if rest_left or rest_right:
            issues.append(_signal('THRESHOLD_BINDING_CHANGE','HIGH',rest_left,rest_right,
                'Condition, subject, threshold, inclusivity or placement changed; compare source context.'))
    # Duties and permissions: heuristic action matches, not legal equivalence.
    da,db=deontics(source),deontics(edited)
    pairs_a={}
    pairs_b={}
    for x in da:pairs_a.setdefault(x['action'],[]).append(x['modality'])
    for x in db:pairs_b.setdefault(x['action'],[]).append(x['modality'])
    for action in pairs_a.keys() & pairs_b.keys():
        if Counter(pairs_a[action])!=Counter(pairs_b[action]):
            issues.append(_signal('DEONTIC_FORCE_CHANGE','HIGH',
                {'action':action,'modes':pairs_a[action]},
                {'action':action,'modes':pairs_b[action]},
                'Obligation/prohibition/permission appears changed.'))
    if Counter((x['action'],x['modality']) for x in da)!=Counter((x['action'],x['modality']) for x in db):
        # When token forms are different or clauses moved, do not declare equivalence.
        issues.append(_signal('DEONTIC_CLAUSE_DELTA','MEDIUM',da,db,
            'Review any changed legal or instruction modality; synonyms may be equivalent.'))
    # Negative markers change: produces only review candidates, not automatic correctness claims.
    na,nb=Counter(NEGATIVE.findall(src)),Counter(NEGATIVE.findall(dst))
    if na!=nb:
        issues.append(_signal('NEGATION_TOKEN_DELTA','MEDIUM',dict(na),dict(nb),
            'Negation or prohibition wording changed; determine whether semantic polarity changed.'))
    # Compare numerically anchored financial trend facts. Unanchored words such as
    # '利润增长支撑判断' are ordinary commentary and no longer trigger structural noise.
    dr_a,dr_b=trend_facts(source),trend_facts(edited)
    map_a={(x['metric'],x['rate']):x['direction'] for x in dr_a}
    map_b={(x['metric'],x['rate']):x['direction'] for x in dr_b}
    shared=map_a.keys() & map_b.keys()
    changed=[k for k in shared if map_a[k]!=map_b[k]]
    if changed:
        issues.append(_signal('TREND_DIRECTION_DELTA','HIGH',
            [{'metric':k[0],'rate':k[1],'direction':map_a[k]} for k in sorted(changed)],
            [{'metric':k[0],'rate':k[1],'direction':map_b[k]} for k in sorted(changed)],
            'Same metric/rate has opposite numeric trend polarity; source review required.'))
    missing=[k for k in map_a.keys()-map_b.keys() if k not in changed]
    added=[k for k in map_b.keys()-map_a.keys() if k not in changed]
    if missing or added:
        issues.append(_signal('TREND_FACT_BINDING_DELTA','MEDIUM',
            [map_a[k]+' '+k[0]+' '+k[1] for k in sorted(missing)],
            [map_b[k]+' '+k[0]+' '+k[1] for k in sorted(added)],
            'A metric-linked quantitative trend was added or omitted; possible rephrasing or loss.'))
    issues.extend(_explicit_relation_changes(source, edited))
    issues.extend(_information_state_changes(source, edited))
    issues.extend(_direction_range_changes(source, edited))
    # This is deliberately NOT a pass/fail on truth: it is a prioritization gate.
    high=any(x['severity']=='HIGH' for x in issues)
    return {
        'status':'BLOCK_UNTIL_REVIEW' if high else 'REVIEW_REQUIRED' if issues or warnings else 'NO_CANDIDATE_FOUND',
        'high_risk_count':sum(x['severity']=='HIGH' for x in issues),
        'candidate_count':len(issues),
        'thresholds_before':a,
        'thresholds_after':b,
        'candidates':issues,
        'parsing_warnings':warnings,
        'warning':'Heuristic diagnostics. NO_CANDIDATE_FOUND is NOT proof of semantic equivalence. All substantive changes require qualified review.'
    }
