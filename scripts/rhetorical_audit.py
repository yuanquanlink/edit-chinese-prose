"""Advisory document reading cues, not AI-authorship or quality detection.

Signals point to passages for contextual review. A legitimate condition,
standalone summary, disclosure or teaching explanation must never be removed
because it matches a phrase. The module does not rewrite text.
"""
from __future__ import annotations
import re
try:
    from .document_spans import mask_text
    from .chinese_usage import inspect_paragraph
except ImportError:
    from document_spans import mask_text
    from chinese_usage import inspect_paragraph

_UNCERTAIN = re.compile(r'(?:难以判断|无法判断|不足以表明|尚不能判断|仍待确认|有待核实|仍需核对|难以确认|缺少判断依据)')
_VAGUE_END = re.compile(r'(?:值得(?:持续|重点)?关注|后续应(?:进一步)?(?:加强|统筹|持续)(?:[^。！？\n]{0,15})(?:关注|推进|提升)|为后续工作提供(?:有力)?依据|推动[^。！？\n]{1,25}迈上新台阶)[。！]?\s*$')
_PROCESS = re.compile(r'(?:本次|本文|这份报告)(?:只|仅)(?:汇报|介绍|说明)[^。！？\n]{0,45}(?:不提出|不涉及|不展开)[^。！？\n]{0,40}')
_SELF_NARRATION = re.compile(r'(?:这方面没有具体数据[，,]?(?:所以|因此|就)?说说|就说说[^。！？\n]{0,28}(?:情况|体验)|以上仅为[^。！？\n]{0,25}介绍)')
_NARRATE_METHOD = re.compile(r'^(?:理解|分析|判断)[^。！？\n]{0,20}(?:要先|首先需要|主要看|则要看)[^。！？\n]{2,45}')
_VAGUE_FUNCTION = re.compile(r'(?:(?:各项|上述|这些)功能|这一使用场景)[^。！？\n]{0,35}?(?:服务于|提供了|帮助(?:用户|读者|评委)?(?:了解|理解)|提供依据)')
_STATUS_REPEAT = re.compile(r'(?:未完成|尚未完成|未核实|待核实|待核对|尚未核对|未确认)')
_GENERIC_RESEARCH_END = re.compile(r'(?:值得(?:继续|进一步|后续)?研究的?问题|有待(?:未来|后续|进一步)研究|为进一步研究提供方向)')
_SPOKEN_CUES = re.compile(r'(?:各位|大家|您|你|请看|请注意|现在|接下来|眼前|左侧|右侧|前方|身边|这里|这件|这段|展柜|走进|站在|听到)')
_STATUS_REPHRASE = re.compile(r'(?:仍需核对|仍待核实|尚待核对|仍需确认|完整性仍待核实|还需进一步确认)')


def inspect_reading(text: str, *, audience: str = '', medium: str = 'written',
                    purpose: str = '', task_type: str = '') -> dict:
    if medium not in {'written', 'spoken', 'chat', 'screen'}:
        raise ValueError('medium must be written, spoken, chat or screen')
    visible, _, warnings = mask_text(text)
    findings = []
    paragraphs = [p for p in re.split(r'\n\s*\n', visible) if p.strip()]
    for n, p in enumerate(paragraphs, 1):
        def add(code, excerpt, reason):
            findings.append({'code': code, 'paragraph_index': n, 'severity': 'SUGGESTION',
                             'excerpt': excerpt.strip()[:180], 'reason': reason})
        for code, excerpt, reason in inspect_paragraph(p):
            add(code, excerpt, reason)
        uncertain = list(_UNCERTAIN.finditer(p))
        if len(uncertain) >= 2:
            add('DENSE_UNCERTAINTY', p, '相邻限定较密，检查它们是否针对不同判断；有独立作用的保留，无新增含义的合并。')
        for m in _PROCESS.finditer(p):
            add('POSSIBLE_TASK_INSTRUCTION_LEAK', m.group(), '可能把写作范围指令写进正文；真实披露、政策和研究范围仍需保留。')
        for m in _SELF_NARRATION.finditer(p):
            add('WRITING_SELF_NARRATION', m.group(), '成稿可能在解释自己怎样写；如果是面向读者的重要范围声明则保留。')
        for m in _VAGUE_FUNCTION.finditer(p):
            add('VAGUE_FUNCTION_RECAP', m.group(), '功能或使用场景可能被抽象复述；检查是否增加具体步骤、对象或可观察结果。')
        for m in _NARRATE_METHOD.finditer(p.strip()):
            add('METHOD_PREFACE', m.group(), '可能用分析方法预告代替分析；教学或方法说明场合可以保留。')
        if _GENERIC_RESEARCH_END.search(p.strip()):
            add('GENERIC_RESEARCH_ENDING', p[-180:], '检查是否用抽象研究展望替代了具体发现或真实下一步；实际研究问题可以保留。')
        if _VAGUE_END.search(p.strip()):
            add('VAGUE_PARAGRAPH_CLOSING', p[-160:], '这一段可能在已给结论后追加泛化关注；真有独立建议、风险或行动则保留。')
        # A short paragraph can validly state the same status in two roles.
        # The signal is issued only for a cluster of repeated status words.
        if medium == 'spoken' and len(re.findall(r'(?<![A-Za-z])\d+(?:\.\d+)?', p)) >= 6 and len(p) >= 90:
            add('DENSE_SPOKEN_NUMBERS', p, '一次口述包含较多数字；核对听众真正需要听到哪些，其余可放在投屏或备查。')
        if len(_STATUS_REPEAT.findall(p)) >= 2 and _STATUS_REPHRASE.search(p):
            add('REPEATED_STATUS_CLUSTER', p[-220:], '多次交代核对/确认状态，检查有没有新对象或范围；不可自动删掉不同模块的状态。')
    if medium == 'spoken' and (purpose in {'guided_tour','tour','exhibition'} or any(k in task_type for k in ('导览','讲解'))):
        if len(visible.strip()) >= 45 and not _SPOKEN_CUES.search(visible):
            findings.append({'code':'TOUR_SCRIPT_READS_AS_DESCRIPTION','paragraph_index':None,'severity':'SUGGESTION',
                             'excerpt':visible.strip()[:180], 'reason':'现场导览全文缺少对观众的讲述线索；核对能否作为口述而非展览简介。'})
    return {
        'status': 'DIAGNOSTIC_ONLY', 'candidate_count': len(findings),
        'candidates': findings, 'parsing_warnings': warnings,
        'review_context': {'audience':audience, 'medium':medium,'purpose':purpose,'task_type':task_type},
        'warning': 'Reading heuristics; no automatic deletion or proof of natural Chinese.'
    }

# Mixed outputs (slide outline + spoken script + internal notes) must be read
# with the appropriate channel. One `--medium spoken` for the whole file
# incorrectly treats a screen table as a spoken number list.
_DELIVERY_SECTION = re.compile(r'(?m)^\s{0,3}#{1,5}\s*(?P<title>[^\n]{1,80})')

def _section_medium(heading: str, default_medium: str) -> str:
    if re.search(r'(?:投屏|大纲|幻灯片|PPT|页面安排|页级|备查表|数据表)',heading,re.I):
        return 'screen'
    if re.search(r'(?:讲稿|逐字稿|口播|现场讲述|演讲正文|导览词)',heading):
        return 'spoken'
    if re.search(r'(?:内部复核|审校说明|编辑意见|附注|备查材料)',heading):
        return 'written'
    return default_medium


def inspect_segmented_reading(text: str, *, audience: str = '', medium: str = 'written',
                              purpose: str = '', task_type: str = '') -> dict:
    """Apply reading cues per explicitly headed output segment.

    Headings are not inferred from arbitrary keywords inside prose. When no
    meaningful sections exist, keep the legacy whole-text reading behavior.
    """
    headers = list(_DELIVERY_SECTION.finditer(mask_text(text)[0]))
    typed = []
    ancestry=[]
    explicit_seen=False
    for h in headers:
        level=len(re.match(r'^\s*#+',h.group()).group().strip())
        while ancestry and ancestry[-1][0]>=level: ancestry.pop()
        parent=ancestry[-1][1] if ancestry else medium
        selected=_section_medium(h.group('title'),parent)
        if selected!=parent: explicit_seen=True
        # Preserve a higher-level screen/spoken context for generic page
        # headings such as '## 第1页'; only an explicit switch changes it.
        typed.append((h,selected))
        ancestry.append((level,selected))
    if not headers or (not explicit_seen and len({m for _,m in typed})<2):
        return inspect_reading(text,audience=audience,medium=medium,purpose=purpose,task_type=task_type)
    sections = []
    for i,(h,selected) in enumerate(typed):
        limit = headers[i+1].start() if i+1 < len(headers) else len(text)
        segment=text[h.start():limit]
        if not segment.strip(): continue
        diagnostic=inspect_reading(segment,audience=audience,medium=selected,purpose=purpose,task_type=task_type)
        sections.append({'heading':h.group('title').strip(),'medium':selected,
                         'start':h.start(),'end':limit,'text_length':len(segment),
                         'candidate_count':diagnostic['candidate_count'],
                         'diagnostic':diagnostic})
    prelude = text[:headers[0].start()]
    if prelude.strip():
        diagnostic=inspect_reading(prelude,audience=audience,medium='written',purpose=purpose,task_type=task_type)
        sections.insert(0,{'heading':'文档前言','medium':'written','start':0,'end':headers[0].start(),
                           'text_length':len(prelude),'candidate_count':diagnostic['candidate_count'],
                           'diagnostic':diagnostic})
    findings=[]; warnings=[]
    for sec in sections:
        for c in sec['diagnostic']['candidates']:
            findings.append({**c,'section':sec['heading'],'section_medium':sec['medium'],'section_start':sec['start']})
        warnings.extend(sec['diagnostic'].get('parsing_warnings',[]))
    return {'status':'DIAGNOSTIC_ONLY','candidate_count':len(findings), 'candidates':findings,
            'parsing_warnings':list(dict.fromkeys(warnings)),
            'review_context':{'audience':audience,'medium':'mixed','purpose':purpose,'task_type':task_type},
            'segments':[{'heading':s['heading'],'medium':s['medium'],'start':s['start'],'end':s['end'],
                         'candidate_count':s['candidate_count']} for s in sections],
            'warning':'Segmented reading cues; mixed screen and spoken materials were not merged into one speech.'}
