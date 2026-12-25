#!/usr/bin/env python3
"""Locate protected Markdown spans while preserving original character offsets.

Uses markdown-it-py for block parsing when installed. Fallback is deliberately
conservative. This is a diagnostic mask, not a complete document round-tripper.
"""
from __future__ import annotations

from dataclasses import dataclass
from bisect import bisect_right
import re

try:
    from markdown_it import MarkdownIt
except ImportError:
    MarkdownIt = None

START = '<!-- HWE:PROTECT-START -->'
END = '<!-- HWE:PROTECT-END -->'

# The mask and literal comparator share this inventory. A masked region must
# not disappear between candidate scanning and exact-content review. These
# groups are review boundaries, not a claim that software grants edit rights.
EXACT_LITERAL_GROUPS = {
    'fence': 'fenced_code',
    'unclosed_fence': 'fenced_code',
    'code_block': 'indented_code',
    'html_block': 'html_blocks',
    'frontmatter': 'frontmatter',
    'explicit_protection': 'explicit_protection',
    'unclosed_explicit_protection': 'explicit_protection',
    'inline_code': 'inline_code',
    'link_destination': 'link_urls',
    'direct_quote': 'direct_quotes',
    'markdown_quote': 'blockquote_quotes',
}

@dataclass(frozen=True)
class Span:
    start: int
    end: int
    kind: str


def _line_starts(text: str) -> list[int]:
    return [0] + [i + 1 for i, c in enumerate(text) if c == '\n']


def _block_ranges(text: str):
    starts = _line_starts(text)
    spans = []
    warnings = []
    lines = text.splitlines(keepends=True)
    if MarkdownIt is not None:
        try:
            tokens = MarkdownIt('commonmark').parse(text)
            for token in tokens:
                if token.type in {'fence', 'code_block', 'html_block'} and token.map:
                    first, last = token.map
                    start = starts[min(first, len(starts)-1)]
                    end = starts[min(last, len(starts)-1)] if last < len(starts) else len(text)
                    spans.append(Span(start, end, token.type))
        except Exception as exc:
            warnings.append('MARKDOWN_PARSER_ERROR: ' + str(exc))
    if not spans:
        opening = None
        kind = None
        for i, line in enumerate(lines):
            m = re.match(r'^\s{0,3}(`{3,}|~{3,})', line)
            if opening is None and m:
                opening = (i, m.group(1)[0], len(m.group(1)))
            elif opening and m and m.group(1)[0] == opening[1] and len(m.group(1)) >= opening[2]:
                start = starts[opening[0]]
                end = starts[i + 1] if i + 1 < len(starts) else len(text)
                spans.append(Span(start, end, 'fence'))
                opening = None
        if opening:
            spans.append(Span(starts[opening[0]], len(text), 'unclosed_fence'))
            warnings.append('UNCLOSED_FENCE: protected to end')
    # Front matter is metadata, never a rewriting target.
    if lines and lines[0].strip() == '---':
        for j, line in enumerate(lines[1:], 1):
            if line.strip() in {'---', '...'}:
                spans.append(Span(0, starts[j + 1] if j + 1 < len(starts) else len(text), 'frontmatter'))
                break
    return spans, warnings


def protected_spans(text: str, protect_quotes: bool = True):
    spans, warnings = _block_ranges(text)
    # Explicit author-controlled protected regions.
    cursor = 0
    while (start := text.find(START, cursor)) >= 0:
        end = text.find(END, start + len(START))
        if end < 0:
            spans.append(Span(start, len(text), 'unclosed_explicit_protection'))
            warnings.append('UNCLOSED_PROTECT_START: protected to end')
            break
        spans.append(Span(start, end + len(END), 'explicit_protection'))
        cursor = end + len(END)
    if END in text and START not in text:
        warnings.append('STRAY_PROTECT_END: review required')

    def inside_other(a, b):
        return any(s.start <= a and b <= s.end for s in spans)

    # Inline code. The exact delimiter length must match. Newlines are allowed.
    code_pattern = re.compile(r'(?<!`)(`+)(?!`)(.*?)(?<!`)\1(?!`)', re.DOTALL)
    for m in code_pattern.finditer(text):
        if not inside_other(m.start(), m.end()):
            spans.append(Span(m.start(), m.end(), 'inline_code'))
    # A Markdown link URL can contain strict words, and should not be rewritten.
    for m in re.finditer(r'!?\[[^\]\n]*\]\((<?[^\s)]+>?)', text):
        a, b = m.start(1), m.end(1)
        if not inside_other(a, b):
            spans.append(Span(a, b, 'link_destination'))
    if protect_quotes:
        # Markdown block quotes are quotations as well. Preserve their exact
        # text separately; their contents are not authored prose for personal
        # phrase linting, including nested '>>' lines.
        quote_line = re.compile(r'(?m)^[ \t]{0,3}(?:>[ \t]*)+[^\n]*(?:\n|$)')
        for m in quote_line.finditer(text):
            if not inside_other(m.start(),m.end()):
                spans.append(Span(m.start(),m.end(),'markdown_quote'))
        for m in re.finditer(r'“[^”\n]*”|「[^」\n]*」', text):
            if not inside_other(m.start(), m.end()):
                spans.append(Span(m.start(), m.end(), 'direct_quote'))
    return sorted(spans, key=lambda s: (s.start, s.end)), warnings


def mask_text(text: str, protect_quotes: bool = True) -> tuple[str, list[Span], list[str]]:
    spans, warnings = protected_spans(text, protect_quotes=protect_quotes)
    chars = list(text)
    for span in spans:
        for i in range(span.start, span.end):
            if chars[i] not in '\n\r':
                chars[i] = ' '
    return ''.join(chars), spans, warnings


def exact_literals(text: str) -> dict[str, list[str]]:
    """Extract the same protected types used by the editing mask.

    Keep the historical quote/fence representations for caller compatibility;
    explicit protection, metadata and other blocks remain exact source text.
    """
    spans, _ = protected_spans(text)
    result = {group: [] for group in dict.fromkeys(EXACT_LITERAL_GROUPS.values())}
    for span in spans:
        group = EXACT_LITERAL_GROUPS.get(span.kind)
        if group is None:
            raise ValueError(f'Protected span has no literal comparison policy: {span.kind}')
        value = text[span.start:span.end]
        if group == 'direct_quotes':
            value = value[1:-1]
        elif group == 'fenced_code':
            value = value.strip()
        result[group].append(value)
    return result


def location(text: str, offset: int) -> tuple[int, int]:
    starts = _line_starts(text)
    i = bisect_right(starts, offset) - 1
    return i + 1, offset - starts[i] + 1
