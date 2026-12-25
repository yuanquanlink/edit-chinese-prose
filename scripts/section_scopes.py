"""Conservative, source-anchored Chinese article/subclause scope mapping.

Supported: 第101条, 第一百零一条, 第4.2款, 第四条第二款 and
stand-alone 第二款 under an unambiguous preceding article heading.  If a
requested identifier does not resolve uniquely, callers must fail closed.
"""
from __future__ import annotations
import re

_CN = '零〇一二三四五六七八九十百千万两'
_NUM = rf'(?:\d+|[{_CN}]+)'
_REF = re.compile(rf'第\s*(?P<article>{_NUM})\s*条(?:\s*第\s*(?P<child>{_NUM})\s*款)?|第\s*(?P<decimal>\d+(?:\.\d+)+)\s*款|第\s*(?P<standalone>{_NUM})\s*款')
_HEADING = re.compile(rf'(?m)^[ \t]{{0,3}}(?:#{{1,6}}[ \t]*)?(?:\*\*)?[ \t]*(?P<ref>(?:第\s*{_NUM}\s*条(?:\s*第\s*{_NUM}\s*款)?|第\s*\d+(?:\.\d+)+\s*款|第\s*{_NUM}\s*款))(?:\*\*)?(?=[：:（(\s]|$)')
_EDITORIAL = re.compile(r'(?m)^\s*(?:#{1,6}\s*)?(?:\*\*)?(?:审校说明|编辑意见|修改说明|法务复核意见)(?:\*\*)?\s*[：:]?')
_SOURCE_END = re.compile(r'(?m)^\s*(?:说明[：:]|\[(?:来自|材料中|未授权|未经授权)[^\]]{0,35}\])')


def _num(raw: str) -> str:
    raw = raw.strip()
    if raw.isdigit(): return str(int(raw))
    d = {'零':0,'〇':0,'一':1,'二':2,'两':2,'三':3,'四':4,'五':5,'六':6,'七':7,'八':8,'九':9}
    if not raw or any(ch not in _CN for ch in raw):
        raise ValueError(f'Unsupported Chinese section number: {raw}')
    total = 0; part = 0; digit = 0
    small = {'十':10,'百':100,'千':1000}
    for ch in raw:
        if ch in d: digit = d[ch]
        elif ch in small:
            part += (digit or 1)*small[ch]
            digit = 0
        elif ch == '万':
            total += (part+digit)*10000
            part = digit = 0
    return str(total+part+digit)


def _reference_id(value: str, article_context: str | None = None) -> str:
    m = _REF.fullmatch(value.strip())
    if not m: raise ValueError(f'Unrecognized section reference: {value!r}')
    if m.group('decimal'):
        return '.'.join(str(int(x)) for x in m.group('decimal').split('.'))
    if m.group('article'):
        article = _num(m.group('article'))
        return article + ('.'+_num(m.group('child')) if m.group('child') else '')
    if article_context:
        return article_context+'.'+_num(m.group('standalone'))
    raise ValueError('A stand-alone 款 requires an article context')


def _ids(fragment: str) -> list[str]:
    result = []
    # Shared final 条, e.g. 第4、8条 / 第四及第八条.
    grouped = re.compile(rf'第\s*(?P<group>{_NUM}(?:\s*[,，、和及与]\s*(?:第)?\s*{_NUM})+)\s*条')
    masked = fragment
    matches = list(grouped.finditer(fragment))
    for m in matches:
        for n in re.findall(_NUM, m.group('group')):
            v = _num(n)
            if v not in result: result.append(v)
    for m in reversed(matches):
        masked = masked[:m.start()] + ' '*len(m.group()) + masked[m.end():]
    last_article = None
    for m in _REF.finditer(masked):
        try:
            n = _reference_id(m.group(), last_article)
        except ValueError:
            continue
        if m.group('article'): last_article = _num(m.group('article'))
        if n not in result: result.append(n)
    return result


def requested_sections(request: str) -> dict:
    if not request: return {'allowed':[], 'protected':[]}
    clean = re.split(r'\n\s*(?:原文|素材|资料|合同摘录|输入材料)[：:]|```', request, maxsplit=1)[0]
    allowed, protected = [], []
    # Evaluate clauses independently so '只修改第4条，第9条不得修改' cannot
    # inadvertently put article 9 into the editable list.
    parts = re.split(r'[，,。；;\n]', clean)
    active = None
    for part in parts:
        a = bool(re.search(r'(?:只|仅|限定|允许)[^。；\n]{0,65}?(?:修改|改写|润色|调整|重写|改)|(?:只改|仅改)', part))
        p = bool(re.search(r'(?:不得|不能|不可|禁止|不允许|不准|切勿|原样|逐字|保持原文|不动)[^。；\n]{0,65}?(?:修改|改动|保留|返回|一致|不动)?', part))
        # Preserve statements can follow their target: '第9条必须原样返回'.
        if p and re.search(r'必须原样|逐字(?:不动|保留|一致)|原样返回|不得修改|禁止修改|不允许修改|保持原文|不能修改|不可修改', part):
            active = 'protect'
        elif a:
            active = 'allow'
        ids = _ids(part)
        if ids:
            target = protected if active == 'protect' else allowed if active == 'allow' else None
            if target is not None:
                target.extend(n for n in ids if n not in target)
    return {'allowed':allowed,'protected':protected}


def sections(text: str) -> dict:
    matches = list(_HEADING.finditer(text))
    rows = []
    last_article = None
    for m in matches:
        ref = m.group('ref')
        n = _reference_id(ref, last_article)
        if '.' not in n: last_article = n
        elif not (last_article and n.split('.')[0] == last_article):
            # Explicit 4.2 is allowed even without its own article heading.
            last_article = n.split('.')[0]
        rows.append((n,m))
    result = {}
    for i,(n,m) in enumerate(rows):
        if n in result: raise ValueError(f'Duplicate source clause heading: {n}')
        # A parent article covers its subclauses until the next top-level article.
        next_rows = rows[i+1:]
        if '.' in n:
            terminator = next((q.start() for ident,q in next_rows if ident.split('.')[0] != n.split('.')[0] or '.' in ident), len(text))
        else:
            terminator = next((q.start() for ident,q in next_rows if '.' not in ident),len(text))
        trailing = _SOURCE_END.search(text,m.end(),terminator)
        end = trailing.start() if trailing else terminator
        literal = text[m.start():end].rstrip('\r\n')
        result[n]={'start':m.start(),'end':end,'text':text[m.start():end],
                   'literal':literal,'label':m.group('ref')}
    return result


def verify_extracted_sections(source: str, draft: str, *, allowed: list[str], protected: list[str]) -> dict:
    originals=sections(source)
    split=_EDITORIAL.search(draft)
    body=draft[:split.start()] if split else draft
    output_sections=sections(body)
    expected=set(allowed)|set(protected)
    violations=[]
    for n in expected:
        if n not in originals: violations.append({'code':'UNMAPPED_SOURCE_SECTION','clause':n})
        if n not in output_sections: violations.append({'code':'MISSING_REQUIRED_SECTION','clause':n})
    for n,item in output_sections.items():
        if n not in expected:
            violations.append({'code':'UNAUTHORIZED_SECTION_IN_OUTPUT','clause':n})
        elif n in protected and originals[n]['literal'] != item['literal']:
            violations.append({'code':'PROTECTED_SECTION_NOT_EXACT','clause':n,
                'source':originals[n]['literal'][:90], 'output':item['literal'][:90]})
    if body.strip() and not output_sections:
        violations.append({'code':'NO_RECOGNIZED_SECTION_OUTPUT'})
    if output_sections:
        first=min(x['start'] for x in output_sections.values())
        if body[:first].strip(): violations.append({'code':'UNAUTHORIZED_CONTRACT_PREAMBLE','text':body[:first][:90]})
    return {'status':'BLOCKED_SCOPE' if violations else 'WITHIN_SCOPE',
            'violations':violations, 'scope':'EXTRACTED_ARTICLES',
            'checked_sections':sorted(output_sections), 'authorization_verified_by_software':False,
            'notice':'Exact retained-section and output-range check only; edited clause legal effect requires expert review.'}
