#!/usr/bin/env python3
"""Unicode scanner with protected document span handling."""
from __future__ import annotations
import argparse
import json
from pathlib import Path

try:
    from .document_spans import mask_text, location
except ImportError:
    from document_spans import mask_text, location

FORBIDDEN_CODEPOINTS = {0x4E0D, 0x53EA, 0x624D, 0x800C}
FORBIDDEN_PHRASES = [(0x6CA1, 0x6709)]


def scan_text(text: str, include_code: bool = False) -> list[dict]:
    masked, spans, warnings = mask_text(text)
    if include_code:
        masked = text
    hits: list[dict] = []
    for index, char in enumerate(masked):
        cp = ord(char)
        if cp in FORBIDDEN_CODEPOINTS:
            line, column = location(text, index)
            hits.append({'line': line, 'column': column, 'type': 'character', 'codepoint': f'U+{cp:04X}'})
    for points in FORBIDDEN_PHRASES:
        phrase = ''.join(chr(cp) for cp in points)
        start = 0
        while (i := masked.find(phrase, start)) >= 0:
            line, column = location(text, i)
            hits.append({'line': line, 'column': column, 'type': 'phrase',
                         'codepoints': [f'U+{ord(c):04X}' for c in phrase]})
            start = i + len(phrase)
    return sorted(hits, key=lambda x: (x['line'], x['column']))


def main():
    p = argparse.ArgumentParser()
    p.add_argument('file', type=Path)
    p.add_argument('--include-code', action='store_true')
    p.add_argument('--json', action='store_true')
    args = p.parse_args()
    text = args.file.read_text(encoding='utf-8')
    hits = scan_text(text, include_code=args.include_code)
    _, _, warnings = mask_text(text)
    record = {'file': str(args.file), 'status': 'FAIL' if hits or warnings else 'PASS',
              'hits': hits, 'parsing_warnings': warnings}
    if args.json:
        print(json.dumps(record, ensure_ascii=False, indent=2))
    else:
        for h in hits: print(h)
        for w in warnings: print('WARN:', w)
        print(record['status'])
    return 0 if record['status'] == 'PASS' else 1

if __name__ == '__main__':
    raise SystemExit(main())
