"""Local checks on ordered drafts. No manuscript text in the report.

Only caller-supplied literal instructions are tested as constraints. Sentence
locations are reading suggestions, never a style rating or a release gate.
"""
from __future__ import annotations
import json
import re
from collections import defaultdict

if __package__:
    from .paragraph_value import _blocks
    from .document_spans import mask_text
else:
    from paragraph_value import _blocks
    from document_spans import mask_text


def parse_rules(data):
    def unique(pairs):
        obj = dict(pairs)
        if len(obj) != len(pairs):
            raise ValueError('Duplicate field in literal instructions')
        return obj
    return json.loads(data, object_pairs_hook=unique)


def _literal(versions, rules):
    if not isinstance(rules, list):
        raise ValueError('Expected an array of literal instructions')
    for n, row in enumerate(rules, 1):
        error = ValueError('Invalid literal instruction at row '+str(n))
        if not isinstance(row, dict):
            raise error
        op, start, text = (row.get(k) for k in ('op','start','text'))
        if not isinstance(text, str) or not text.strip() or type(start) is not int:
            raise error
        last = row.get('through', len(versions))
        if type(last) is not int or not 1 <= start <= last <= len(versions):
            raise error
        if op == 'replace_once':
            if (start < 2 or not isinstance(row.get('to'),str) or
                    set(row) != {'op','start','text','to'} or text == row['to']):
                raise error
            prev = versions[start-2]
            pos = prev.find(text)
            if pos < 0 or prev.find(text,pos+1) != -1:
                yield dict(rule=n, version=start, code='NON_UNIQUE_SOURCE')
            elif prev[:pos] + row['to'] + prev[pos+len(text):] != versions[start-1]:
                yield dict(rule=n, version=start, code='OTHER_CHANGES')
        elif op in ('keep','omit') and not set(row)-{'op','start','text','through'}:
            for version in range(start,last+1):
                draft = versions[version-1]
                if op == 'keep' and text not in draft:
                    yield dict(rule=n, version=version, code='REQUIRED_TEXT_MISSING')
                if op == 'omit' and text in draft:
                    yield dict(rule=n, version=version, code='OMITTED_TEXT_FOUND')
        else:
            raise error


def _patterns(draft):
    visible, _, warnings = mask_text(draft)
    phrases, heads = defaultdict(list), defaultdict(list)
    for n, block in enumerate(_blocks(draft, visible),1):
        if block['kind'] != 'prose':
            continue
        key = 'P-%03d' % n
        # Never join two pieces across a masked literal or a line break.
        for idx,(raw, line) in enumerate(zip(block['raw'].splitlines(),
                                            block['visible'].splitlines())):
            if raw != line or re.match(r'^\s*(?:[>#|*+-]|\d+[.)])', line):
                continue
            if idx == 0:
                head = re.match(r'^\s*([\u3400-\u9fff]{5})',line)
                if head:
                    heads[head[1]].append(key)
            for s in re.split(r'[。！？!?]',line):
                s = s.strip()
                if 12 <= len(s) <= 180 and re.search(r'[\u3400-\u9fff]',s):
                    if not phrases[s] or phrases[s][-1] != key:
                        phrases[s].append(key)
    return phrases, heads, bool(warnings)


def check(versions, rules):
    if (not isinstance(versions,list) or not versions or
            not all(isinstance(x,str) and x.strip() for x in versions)):
        raise ValueError('Expected one or more nonempty drafts in chronological order')
    flags = list(_literal(versions,rules))
    previous, warnings = {}, []
    for k,draft in enumerate(versions,1):
        sentences, starts, warning = _patterns(draft)
        if warning:
            warnings.append(k)
        if k == len(versions):
            for s, places in sentences.items():
                if len(places) > 1:
                    flags.append(dict(code='REPEATED_SENTENCE',version=k,blocks=places))
                if s in previous and previous[s][0] < k-1:
                    old, where = previous[s]
                    flags.append(dict(code='SENTENCE_RETURNED',version=k,blocks=places,
                                      last_seen=old,previous_blocks=where))
            for places in starts.values():
                if len(places) >= 3:
                    flags.append(dict(code='REPEATED_OPENING',version=k,blocks=places))
        previous.update({s:(k,places) for s,places in sentences.items()})
    return dict(status='READING_HINTS_ONLY',draft_count=len(versions),rules_checked=len(rules),
                parsing_warning_versions=warnings,flags=flags,auto_edited=False,
                notice='按传入顺序对照。字面约束需核实授权和位置。重复及恢复可能有意，未检测语义等价、作者身份或全文质量。')
