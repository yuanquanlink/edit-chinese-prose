"""Numeric-token provenance hints for new writing from materials.

Only compares explicit tokens. It cannot validate calculations, units, period
bindings or which company a figure describes. Structural page/slide numbers
are excluded; financial values and genuine quantities remain reviewable.
"""
from __future__ import annotations
from collections import Counter
from decimal import Decimal, InvalidOperation
import re

_NUMBER=re.compile(r'(?<![A-Za-z0-9])[-+]?\d[\d,]*(?:\.\d+)?[%％]?')
_PAGE_PREFIX=re.compile(r'(?m)^\s*(?:#{1,5}\s*)?(?:第?\s*\d+\s*(?:页|张|部分|节|[｜|、.．]))\s*')


def _canon(token):
    val=token.replace(',','').replace('％','%')
    suffix='%' if val.endswith('%') else ''
    if suffix: val=val[:-1]
    try:
        d=Decimal(val)
        return format(d.normalize(),'f')+suffix
    except InvalidOperation:
        return token


def tokens(text):
    # Drop only clearly structural page labels at line starts; do not remove
    # numbers in body text or inside substantive tables.
    no_labels=_PAGE_PREFIX.sub('',text)
    return Counter(_canon(m.group()) for m in _NUMBER.finditer(no_labels))


def compare_material_numbers(source, output, *, derived_tokens=None, converted_tokens=None):
    a,b=tokens(source),tokens(output)
    explained={_canon(str(x)) for x in (derived_tokens or [])}
    converted={_canon(str(x)) for x in (converted_tokens or [])}
    # Narrow, explicit working-time arithmetic: 每单6分钟，共1200单 -> 120小时.
    # Do not suppress arbitrary new values based only on mathematical coincidence.
    per_item=re.search(r'每单\s*(\d+(?:\.\d+)?)\s*分钟',source)
    order_count=re.search(r'共\s*(\d+(?:\.\d+)?)\s*单',source)
    total_hours=re.search(r'(\d+(?:\.\d+)?)\s*小时',output)
    if per_item and order_count and total_hours:
        actual=(Decimal(per_item.group(1))*Decimal(order_count.group(1)))/Decimal(60)
        if actual==Decimal(total_hours.group(1)):
            explained.add(_canon(total_hours.group(1)))
    novel=sorted(set(b)-set(a)-explained-converted)
    return {'status':'SOURCE_REFERENCE_ONLY',
            'unmatched_output_numeric_tokens':novel,
            'explained_derived_tokens':sorted(explained),
            'explained_converted_tokens':sorted(converted),
            'source_numeric_types':len(a), 'draft_numeric_types':len(b),
            'warning':'Matching numbers do not establish attribution. Novel values may be valid derived calculations, dates or unverified claims.'}
