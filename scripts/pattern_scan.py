#!/usr/bin/env python3
"""Cross-line personal-pattern diagnostics with Markdown-aware masking.

Returns candidates. Meaning-level prohibition and rhetorical intent require a
semantic reviewer. Only zero-context fixed user phrases can be hard blocked.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import re

try:
    from .document_spans import mask_text, location
except ImportError:
    from document_spans import mask_text, location

NEG = chr(0x4E0D)
ER = chr(0x800C)
PHRASES = {
    'PERS-003-A': [0x8FD9, 0x610F, 0x5473, 0x7740],
    'PERS-003-B': [0x672C, 0x8D28, 0x4E0A],
    'PERS-003-C': [0x771F, 0x6B63, 0x5728, 0x4E8E],
    'PERS-003-D': [0x9700, 0x8981, 0x5F3A, 0x8C03],
    'PERS-003-E': [0x7EFC, 0x4E0A],
    'PERS-003-F': [0x603B, 0x800C, 0x8A00, 0x4E4B],
}

# Blank lines terminate cross-line checks; limited one full-stop is allowed.
MIDDLE = r'(?:(?!\n[ \t]*\n)[\s\S]){1,130}?'
CONTRASTS = [
    ('PERS-001-A', re.compile(re.escape(NEG + '是') + MIDDLE + re.escape(ER + '是'))),
    ('PERS-001-B', re.compile('并非' + MIDDLE + re.escape(ER + '是'))),
    ('PERS-001-C', re.compile(re.escape('并' + NEG + '是') + MIDDLE + re.escape(ER + '是'))),
    ('PERS-002-A', re.compile('一方面' + MIDDLE + '另一方面')),
    ('PERS-001-D', re.compile('与其说' + MIDDLE + re.escape(NEG + '如说'))),
    ('PERS-001-E', re.compile('看似' + MIDDLE + '实则')),
]

ASSISTANT_TRACES = [
    ('META-001', re.compile(r'作为(?:一个)?AI(?:语言)?模型')),
    ('META-002', re.compile(r'(?:让我|我们先)(?:想一想|思考一下|梳理一下)')),
    ('META-003', re.compile(r'已(?:深度)?思考[（(]用时[^）)]{1,18}[）)]')),
    ('META-004', re.compile(r'希望(?:以上|这些)(?:内容|信息)[^。\n]{0,20}(?:帮助|有用)')),
]


def scan_text(text: str, include_meta: bool = True, protect_quotes: bool = True) -> list[dict]:
    visible, spans, warnings = mask_text(text, protect_quotes=protect_quotes)
    hits: list[dict] = []

    def append(rule: str, pos: int, end: int, typ: str):
        # Prevent candidates from spanning across a protected code or quote.
        if any(s.start < end and s.end > pos for s in spans):
            return
        line, column = location(text, pos)
        hits.append({'rule_id': rule, 'line': line, 'column': column,
                     'type': typ, 'span': [pos, end], 'review_required': typ != 'fixed_phrase'})

    for rule, codepoints in PHRASES.items():
        word = ''.join(chr(cp) for cp in codepoints)
        start = 0
        while (pos := visible.find(word, start)) >= 0:
            append(rule, pos, pos + len(word), 'fixed_phrase')
            start = pos + len(word)

    for rule, expression in CONTRASTS:
        for m in expression.finditer(visible):
            fragment = visible[m.start():m.end()]
            if fragment.count('。') <= 1 and len(fragment) <= 150:
                append(rule, m.start(), m.end(), 'structural_candidate')

    if include_meta:
        for rule, expression in ASSISTANT_TRACES:
            for m in expression.finditer(visible):
                append(rule, m.start(), m.end(), 'assistant_trace_candidate')

    return sorted(hits, key=lambda h: (h['span'][0], h['rule_id']))


def main() -> int:
    p = argparse.ArgumentParser(description='Cross-line Chinese writing pattern scanner')
    p.add_argument('file', type=Path)
    p.add_argument('--json', action='store_true')
    p.add_argument('--no-quote-protection', action='store_true')
    args = p.parse_args()
    hits = scan_text(args.file.read_text(encoding='utf-8'),
                     protect_quotes=not args.no_quote_protection)
    if args.json:
        print(json.dumps({'file': str(args.file), 'count': len(hits), 'hits': hits}, ensure_ascii=False, indent=2))
    else:
        for h in hits:
            print(f"{h['rule_id']} {h['line']}:{h['column']} {h['type']}")
        print(f'Candidates: {len(hits)}')
    return 0

if __name__ == '__main__':
    raise SystemExit(main())
