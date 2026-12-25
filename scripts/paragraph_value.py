#!/usr/bin/env python3
"""Paragraph-value candidate auditor.

Heuristics are review signals only. The tool does not rewrite or delete text,
attribute AI authorship, score writing quality, or decide semantic importance.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path

try:
    from .document_spans import mask_text
    from .content_diagnostics import inspect_visible
except ImportError:
    from document_spans import mask_text
    from content_diagnostics import inspect_visible

_VAGUE = (
    '持续推进', '高质量发展', '赋能', '全面提升', '核心竞争力',
    '深刻变革', '机遇与挑战', '发展前景广阔', '积极进展',
    '不断发展', '多维度协同', '持续优化',
    '显著优势', '值得持续关注', '多个方面',
)
_EMPTY_START = (
    '随着时代', '随着社会', '在当今', '本文将围绕', '本报告旨在',
    '接下来我们', '下面将介绍',
)
_EDITORIAL = (
    '建议补充', '原文尚未', '现有材料尚未', '缺少支撑',
    '待核验', '请提供数据',
)
_HEADING = re.compile(r'^\s{0,3}#{1,6}\s+')
_LIST = re.compile(r'^\s*(?:[-+*]\s+|\d+[.)]\s+)')
_TABLE = re.compile(r'^\s*\|.*\|\s*$')
_FENCE = re.compile(r'^\s{0,3}(?:`{3,}|~{3,})')
_VISIBLE_FACTS = re.compile(r'\d|https?://|\[[^]]+\]\([^)]*\)|\[[0-9]+\]')


def _kind(lines: list[str]) -> str:
    nonempty = [line for line in lines if line.strip()]
    if not nonempty:
        return 'empty'
    if any(_FENCE.match(line) for line in nonempty):
        return 'protected_code'
    if all(_HEADING.match(line) for line in nonempty):
        return 'heading'
    if all(_LIST.match(line) for line in nonempty):
        return 'list'
    if all(_TABLE.match(line) for line in nonempty):
        return 'table'
    if all(line.lstrip().startswith('>') for line in nonempty):
        return 'blockquote'
    return 'prose'


def _blocks(text: str, visible: str) -> list[dict]:
    lines = text.splitlines(keepends=True)
    masked = visible.splitlines(keepends=True)
    if len(lines) != len(masked):
        raise ValueError('masked text must preserve line structure')
    blocks=[]
    current=[]
    start=0

    def flush():
        nonlocal current, start
        if not current:
            return
        raw = ''.join(x[1] for x in current).rstrip('\r\n')
        vis = ''.join(x[2] for x in current).rstrip('\r\n')
        if raw.strip():
            blocks.append({
                'line_start': start,
                'line_end': current[-1][0],
                'raw': raw,
                'visible': vis,
                'kind': _kind([x[1] for x in current])
            })
        current=[]
        start=0

    for i, (line, unmasked) in enumerate(zip(lines,masked), start=1):
        if not line.strip():
            flush()
            continue
        special = bool(_HEADING.match(line) or _TABLE.match(line))
        prev_special = bool(current and (_HEADING.match(current[-1][1]) or _TABLE.match(current[-1][1])))
        if current and (special or prev_special):
            flush()
        if not current:
            start=i
        current.append((i,line,unmasked))
    flush()
    return blocks


def _text_units(visible: str, kind: str) -> list[str]:
    """Review words inside structure without proposing structural deletion."""
    if kind == 'prose':
        return [visible]
    if kind == 'heading':
        return [_HEADING.sub('', line) for line in visible.splitlines()]
    if kind == 'list':
        return [_LIST.sub('', line) for line in visible.splitlines()]
    if kind == 'table':
        cells = []
        for line in visible.splitlines():
            for cell in re.split(r'(?<!\\)\|', line.strip().strip('|')):
                value = cell.strip()
                if value and not re.fullmatch(r':?-{3,}:?', value):
                    cells.append(value)
        return cells
    return []


def analyze(text: str, genre: str = 'general') -> dict:
    visible, protected, warnings = mask_text(text)
    blocks = _blocks(text, visible)
    seen: dict[str, str] = {}
    findings=[]
    for index, block in enumerate(blocks, start=1):
        raw=block['raw']
        vis=block['visible']
        clean=' '.join(vis.split())
        protected_only = not clean and bool(raw.strip())
        kind=block['kind']
        tags=[]
        if not protected_only:
          for unit in _text_units(vis, kind):
            clean_unit = ' '.join(unit.split())
            norm = re.sub(r'[\s，。、：；,.!?！？“”‘’"\'()（）]+', '', clean_unit)
            # Repeated headings/cell labels can be necessary navigation.
            if kind == 'prose' and len(norm) >= 8:
                prev=seen.get(norm)
                if prev:
                    tags.append({'code':'EXACT_REPETITION','first_seen':prev})
                else:
                    seen[norm]=f'P-{index:03d}'
            if any(clean_unit.startswith(x) for x in _EMPTY_START) and not _VISIBLE_FACTS.search(clean_unit):
                tags.append({'code':'EMPTY_PREFACE'})
            vague_count=sum(clean_unit.count(s) for s in _VAGUE)
            if vague_count >= 2 and not _VISIBLE_FACTS.search(clean_unit):
                tags.append({'code':'ABSTRACT_PHRASES','pattern_count':vague_count})
            if any(s in clean_unit for s in _EDITORIAL):
                tags.append({'code':'EDITORIAL_RESIDUE','note':'May be appropriate in review text; check target genre.'})
            # V1.7: a separate context scanner diagnoses empty/misleading expressions.
            # Its signals remain advisory; protected nodes are never examined.
            content_hits=inspect_visible(unit, genre=genre)
            for item in content_hits:
                for signal in item['signals']:
                    tags.append({'code':signal['code'], 'matched':signal['matched'],
                                 'note':signal['reason'], 'confidence':signal['confidence']})
        raw_hash=hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]
        findings.append({
            'paragraph_id':f'P-{index:03d}',
            'line_start':block['line_start'],
            'line_end':block['line_end'],
            'kind':kind,
            'protected':protected_only,
            'preserve_structure':kind in {'heading', 'list', 'table', 'blockquote', 'protected_code'},
            'fingerprint':raw_hash,
            'preview':raw[:180],
            'candidate_signals':tags,
            'recommended_action':'SEMANTIC_REVIEW' if tags else 'PRESERVE_OR_CONTEXT_REVIEW',
            'actual_roles':'requires_context_review',
            'auto_deleted':False,
        })
    return {
        'status':'HEURISTIC_AUDIT_ONLY',
        'paragraph_count':len(findings),
        'candidate_count':sum(bool(x['candidate_signals']) for x in findings),
        'protected_span_count':len(protected),
        'parsing_warnings':warnings,
        'paragraphs':findings,
        'notice':'Candidates require context review; no paragraph is deleted and no human-authorship inference is made.'
    }


def main() -> int:
    parser=argparse.ArgumentParser(description='Paragraph value candidate audit')
    parser.add_argument('file',type=Path)
    parser.add_argument('--json',action='store_true')
    args=parser.parse_args()
    try:
        result=analyze(args.file.read_text(encoding='utf-8'))
    except (OSError,ValueError) as exc:
        print(json.dumps({'status':'FAIL','error':str(exc)},ensure_ascii=False))
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
