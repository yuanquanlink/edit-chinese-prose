"""Small, source-bound task record shared by planning and revision checks.

Offsets are Python string character offsets, [start, end), not UTF-8 byte
offsets. A block excludes its final line ending; intervening blank lines are
outside a single selected block. Consecutive selected blocks include their
separators. Source identifiers match paragraph_value's P-001 numbering.

This validates a caller's declared task. It cannot establish user consent or
the factual accuracy of a new report drafted from source materials.
"""
from __future__ import annotations

import difflib
import hashlib
import re

try:
    from .document_spans import protected_spans
    from .edit_policy import resolve
    from .paragraph_value import _blocks
    from .section_scopes import sections as source_sections, requested_sections, verify_extracted_sections
except ImportError:
    from document_spans import protected_spans
    from edit_policy import resolve
    from paragraph_value import _blocks
    from section_scopes import sections as source_sections, requested_sections, verify_extracted_sections


try:
    from .request_view import current_instruction, particular_target, sub_block_target, named_target
except ImportError:
    from request_view import current_instruction, particular_target, sub_block_target, named_target


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def source_blocks(original: str) -> list[dict]:
    """Return exact source ranges using the diagnostic paragraph numbering."""
    if not isinstance(original, str):
        raise ValueError('Source text must be a string')
    lines = original.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    result = []
    for number, block in enumerate(_blocks(original, original), start=1):
        start = offsets[block['line_start'] - 1]
        end = offsets[block['line_end']]
        while end > start and original[end - 1] in '\r\n':
            end -= 1
        text = original[start:end]
        result.append({'paragraph_id': f'P-{number:03d}', 'start': start,
                       'end': end, 'text': text, 'sha256': _sha(text),
                       'line_start': block['line_start'],
                       'line_end': block['line_end']})
    return result


def _block_ids(values, blocks: list[dict], field: str) -> list[str] | None:
    if values is None:
        return None
    if not isinstance(values, (list, tuple)):
        raise ValueError(f'{field} must be an explicit list of block numbers or P-ids')
    available = {block['paragraph_id'] for block in blocks}
    normalized = []
    for value in values:
        if isinstance(value, bool):
            raise ValueError(f'Invalid block identifier: {value!r}')
        if isinstance(value, int):
            name = f'P-{value:03d}'
        elif isinstance(value, str) and re.fullmatch(r'P-\d+', value):
            name = f'P-{int(value[2:]):03d}'
        else:
            raise ValueError(f'Invalid block identifier: {value!r}')
        if name not in available:
            raise ValueError(f'Unknown source block: {name}')
        normalized.append(name)
    return sorted(set(normalized), key=lambda item: int(item[2:]))


def _selected_ranges(blocks: list[dict], selected: list[str]) -> list[dict]:
    ranges = []
    previous_index = None
    for index, block in enumerate(blocks):
        if block['paragraph_id'] not in selected:
            continue
        if ranges and previous_index == index - 1:
            ranges[-1]['end'] = block['end']
        else:
            ranges.append({'start': block['start'], 'end': block['end']})
        previous_index = index
    return ranges


_PARA_NUM = r'(?:\d+|[一二三四五六七八九十百两]+)'


def _requested_paragraphs(request: str, blocks: list[dict]) -> tuple[list[int], list[int], bool]:
    """Derive unambiguous paragraph targets from the trusted instruction only.

    If a request restricts changes but has no unique numbered mapping, the
    caller must supply an explicit authorized selection; never use DOCUMENT.
    """
    from_section = re.split(r'\n\s*(?:原文|素材|资料|待改内容)[：:]|```', request, maxsplit=1)[0]
    parts = re.split(r'[，,。；;\n]', from_section)
    allowed, protected = [], []
    local = False
    try:
        from .section_scopes import _num as cn_number
    except ImportError:
        from section_scopes import _num as cn_number
    reference = re.compile(rf'第\s*({_PARA_NUM})\s*段|\bP-(\d+)\b')
    for part in parts:
        is_edit = bool(re.search(r'(?:只|仅|限定|允许)[^，。；\n]{0,60}?(?:修改|改写|改|润色|调整|重写)', part))
        is_protected = bool(re.search(r'逐字保留|逐字不动|必须原样|原样返回|不得修改|不许修改|不要修改|不能修改|保持原文|其他不动|别改|别动|不许动|不能动|不要改|不要动',part))
        refs = [int(cn_number(m.group(1))) if m.group(1) else int(m.group(2)) for m in reference.finditer(part)]
        if is_protected:
            is_edit=False
        if refs and re.search(r'(?:改写|润色|修改|调整|优化|重写|改|动)\s*第',part) and not is_protected:
            is_edit=True
        if is_edit and (refs or re.search(r'(?:这|这一|指定|某)段|这句话',part)):
            local = True
        if is_edit:
            allowed += [n for n in refs if n not in allowed]
        elif is_protected:
            protected += [n for n in refs if n not in protected]
    # '只改这段' means the only paragraph only if exactly one source block exists.
    if local and not allowed and len(blocks) == 1 and not re.search(r'句话|这句|这一句|最后一句|指定段落|某段',request):
        allowed = [1]
    return allowed, protected, local


def build_context(original: str, *, mode: str = 'EDIT', permission: str | None = None,
                  genre: str = 'general', allowed_blocks=None,
                  authorize_substantive: bool = False, request: str = '',
                  protected_blocks=None, allowed_sections=None, protected_sections=None,
                  output_form: str = 'AUTO', as_of: str | None = None) -> dict:
    """Record a host-resolved task; None selects all text, [] selects no text."""
    if not isinstance(original, str) or not isinstance(request, str):
        raise ValueError('Source and request must be strings')
    if type(authorize_substantive) is not bool:
        raise ValueError('authorize_substantive must be a boolean declaration')
    if genre not in {'finance', 'academic', 'business', 'technical', 'public', 'general'}:
        raise ValueError(f'Unsupported genre: {genre}')
    policy = resolve(mode, permission, authorize_substantive)
    blocks = source_blocks(original)
    trusted, deferred = current_instruction(request)
    if deferred and policy['mode'] in {'EDIT', 'WRITE'}:
        try:
            from .task_router import route
        except ImportError:
            from task_router import route
        if route(request, genre=genre)['mode'] != policy['mode']:
            raise ValueError('Deferred edits are outside the current request')
    para_allowed, para_protected, para_local = _requested_paragraphs(trusted, blocks)
    requested = requested_sections(trusted)
    # Only trusted task instructions can select exact legal clauses. A keyword
    # route is not authorization; caller remains responsible for confirming it.
    req_allowed, req_protected = requested['allowed'], requested['protected']
    if allowed_sections is not None and req_allowed and set(map(str, allowed_sections)) != set(req_allowed):
        raise ValueError('Explicit allowed_sections conflicts with the trusted request')
    if protected_sections is not None and req_protected and not set(req_protected) <= set(map(str, protected_sections)):
        raise ValueError('Explicit protected_sections omits a must-preserve section')
    section_allowed = list(req_allowed if allowed_sections is None else map(str, allowed_sections))
    section_protected = list(req_protected if protected_sections is None else map(str, protected_sections))
    narrow_piece = re.search(r'(?:只|仅|单独)[^，。；\n]{0,45}(?:错别字|某个字|一个错字|最后一句|第[一二三四五六七八九十百两\d]+句|一处标点|某一句|一处措辞|最后一个词|某个词|第[一二三四五六七八九十百两\d]+个字)',trusted)
    if re.search(r'(?:只|仅)[^，。；\n]{0,32}(?:段|条|句|标题)(?:里|中|内)?的(?:[一二三四五六七八九十\d个处]*)(?:日期|日期和时间|数字|金额|第|首句|末句|名字|时间|单价|标点|[一两]处|【引用内容】)',trusted):
        narrow_piece = True
    if (narrow_piece or sub_block_target(trusted)) and policy['mode']=='EDIT':
        raise ValueError('UNRESOLVED_SCOPE: select the exact sentence or token and verify unchanged text separately')
    if policy['mode']=='EDIT' and particular_target(trusted) and not section_allowed:
        heads=[i+1 for i,b in enumerate(blocks) if re.match(r'^ {0,3}#\s+\S', b['text']) and b['line_start']==b['line_end']]
        title_only = re.search(r'(?:只|仅)(?:改|修改|改写|润色|优化)(?:一下)?(?:主)?标题(?:$|[，,。；;！\s])|(?:标题换掉|改标题)[，,。；;]正文不动',trusted)
        title_fixed = re.search(r'(?:主)?标题(?:别动|不动|不许改|保持不变|不改|不要改|原样保留|别改|不要修改|不能动|不许动)',trusted)
        if title_fixed or title_only:
            if len(heads)!=1 or (title_only and title_fixed):
                raise ValueError('UNRESOLVED_SCOPE: title cannot be uniquely located')
            if title_only:
                if para_allowed and para_allowed!=heads:
                    raise ValueError('UNRESOLVED_SCOPE: conflicting paragraph and title selection')
                para_local=True
                para_allowed=heads
            if title_fixed:
                para_protected=sorted(set(para_protected+heads))
        if allowed_blocks is None and named_target(trusted) and not title_only:
            raise ValueError('UNRESOLVED_SCOPE: locate the named part before editing')
        if not para_allowed and allowed_blocks is None and re.search(
                r'(?:改|润色|编辑|重写|调整|动|优化)[^。；，,\n]{0,15}(?:最后一段|倒数[一二三四五六七八九十\d]+段|末段|首段|开头|结尾|这段|这一段|小标题|字段)',trusted):
            raise ValueError('UNRESOLVED_SCOPE: identify the requested region independently of protected blocks')
        if not (para_allowed or para_protected or allowed_blocks is not None):
            raise ValueError('UNRESOLVED_SCOPE: narrow target needs an exact selection; do not assume the entire document')
    if para_local and (section_allowed or section_protected):
        raise ValueError('Conflicting paragraph and clause scope; resolve before editing')
    if para_local and not para_allowed and allowed_blocks is None and policy['may_rewrite_language']:
        raise ValueError('UNRESOLVED_SCOPE: local paragraph instruction requires an exact source mapping')
    if para_allowed and allowed_blocks is not None:
        caller = _block_ids(allowed_blocks, blocks, 'allowed_blocks')
        expected_ids = [f'P-{v:03d}' for v in para_allowed]
        if set(caller) != set(expected_ids):
            raise ValueError('Explicit allowed_blocks conflicts with the trusted paragraph request')
    if para_local and allowed_blocks is None:
        allowed_blocks = para_allowed
    if para_protected:
        required = set(_block_ids(para_protected, blocks, 'protected_blocks'))
        if protected_blocks is not None and not required.issubset(_block_ids(protected_blocks, blocks, 'protected_blocks')):
            raise ValueError('Explicit protected_blocks omits a protected paragraph')
        if protected_blocks is None:
            protected_blocks = para_protected
    if (section_allowed or section_protected) and (allowed_blocks is not None or bool(protected_blocks)):
        raise ValueError('Use either clause-level or paragraph-level scope, not both')
    section_map = source_sections(original) if section_allowed or section_protected else {}
    for n in set(section_allowed + section_protected):
        if n not in section_map:
            raise ValueError(f'Requested 第{n}条 cannot be mapped to the source; keep scope unresolved')
    if set(section_allowed) & set(section_protected):
        raise ValueError('A section cannot be simultaneously editable and protected')
    if as_of is not None:
        from datetime import datetime
        if re.fullmatch(r'20\d{2}-\d{2}-\d{2}', as_of):
            try:datetime.strptime(as_of,'%Y-%m-%d')
            except ValueError as exc:raise ValueError('Invalid research cutoff date') from exc
        else:
            try:
                from .pit_evidence import _when
            except ImportError:
                from pit_evidence import _when
            _when(as_of)  # Intraday PIT must be offset-aware, never naive.
    if output_form == 'AUTO':
        # Only a declared source-to-selected-clause delivery may omit the rest
        # of the source. Otherwise require the full-document invariant.
        output_form = ('EXTRACTED_ARTICLES' if section_allowed and re.search(
            r'输出[^。；\n]{0,50}?(?:条款正文|修改后的条款)',trusted) else 'FULL_SOURCE')
    if output_form not in {'FULL_SOURCE','EXTRACTED_ARTICLES'}:
        raise ValueError('Unsupported output_form')
    if output_form == 'EXTRACTED_ARTICLES' and not section_allowed:
        raise ValueError('Extracted delivery requires explicit allowed clauses')
    allowed = _block_ids(allowed_blocks, blocks, 'allowed_blocks')
    protected = _block_ids(protected_blocks, blocks, 'protected_blocks') or []
    if allowed is not None and set(allowed) & set(protected):
        raise ValueError('A block cannot be simultaneously editable and protected')
    materials = policy['mode'] == 'WRITE'
    if materials and (allowed_blocks is not None or protected_blocks is not None or section_allowed or section_protected):
        raise ValueError('WRITE uses materials as its basis, not editable draft blocks or source clauses')
    readonly = not policy['may_rewrite_language']
    scope = ('NONE' if readonly or allowed == [] else 'SECTION' if section_allowed
             else 'DOCUMENT' if allowed is None else 'LOCAL')
    ranges = ([] if readonly else
              [{'start':section_map[n]['start'],'end':section_map[n]['end']} for n in section_allowed] if section_allowed else
              [{'start': 0, 'end': len(original)}] if allowed is None else _selected_ranges(blocks, allowed))
    protected_ranges = []
    if not materials:
        for block in blocks:
            if block['paragraph_id'] in protected:
                protected_ranges.append({'start': block['start'], 'end': block['end'],
                                         'kind': 'explicit_block', 'paragraph_id': block['paragraph_id']})
        for n in section_protected:
            protected_ranges.append({'start': section_map[n]['start'], 'end': section_map[n]['end'],
                                     'kind': 'explicit_section', 'section_id': n})
        spans, _ = protected_spans(original)
        for span in spans:
            if span.kind in {'explicit_protection', 'unclosed_explicit_protection'}:
                protected_ranges.append({'start': span.start, 'end': span.end, 'kind': span.kind})
    return {'schema_version': 1, 'source_sha256': _sha(original),
            'basis_kind': 'materials' if materials else 'original_draft',
            'mode': policy['mode'], 'permission': policy['permission'], 'genre': genre,
            'authorize_substantive': bool(authorize_substantive), 'request': request,
            'scope': scope, 'allowed_blocks': allowed, 'allowed_ranges': ranges,
            'protected_blocks': protected, 'protected_ranges': protected_ranges,
            'allowed_sections': section_allowed, 'protected_sections': section_protected, 'output_form': output_form, 'as_of':as_of,
            'policy': policy, 'authorization_verified_by_software': False,
            'offset_units': 'unicode_characters',
            'note': 'The host resolves user intent. Source-to-draft text comparison cannot verify a newly written report against research materials.'}


def validate_context(context: dict, original: str) -> dict:
    """Reject stale baselines and inconsistent ranges instead of widening scope."""
    if not isinstance(original, str):
        raise ValueError('Source text must be a string')
    if (not isinstance(context, dict) or type(context.get('schema_version')) is not int
            or context.get('schema_version') != 1):
        raise ValueError('Unsupported or missing task context schema')
    if context.get('source_sha256') != _sha(original):
        raise ValueError('Task context source hash does not match the original baseline')
    expected = build_context(original, mode=context.get('mode'), permission=context.get('permission'),
                             genre=context.get('genre'), allowed_blocks=context.get('allowed_blocks'),
                             authorize_substantive=context.get('authorize_substantive', False),
                             request=context.get('request', ''),
                             protected_blocks=(None if context.get('basis_kind') == 'materials'
                                               else context.get('protected_blocks')),
                             allowed_sections=context.get('allowed_sections'),
                             protected_sections=context.get('protected_sections'),
                             output_form=context.get('output_form', 'AUTO'), as_of=context.get('as_of'))
    for key in ('schema_version', 'basis_kind', 'mode', 'permission', 'genre', 'scope',
                'allowed_blocks', 'allowed_ranges', 'protected_blocks', 'protected_ranges',
                'policy', 'offset_units', 'authorization_verified_by_software',
                'allowed_sections', 'protected_sections', 'output_form','as_of'):
        if context.get(key) != expected[key]:
            raise ValueError(f'Task context contains inconsistent {key}')
    return context


def _contained(start: int, end: int, ranges: list[dict]) -> bool:
    return any(item['start'] <= start and end <= item['end'] for item in ranges)


def _anchor_scope_check(context: dict, original: str, edited: str) -> dict | None:
    """Linear, conservative local-edit check for long repeated-block reports.

    Only applies when there are explicit editable ranges and no separate
    protected literals. Immutable text between those ranges must be present
    *exactly once* in the correct order; ambiguous anchors are rejected rather
    than guessed. It never widens permissions or silently skips a change.
    """
    ranges = sorted(context['allowed_ranges'], key=lambda r:r['start'])
    if not ranges or context['protected_ranges'] or len(original)<4000:
        return None
    merged=[]
    for item in ranges:
        if merged and item['start']<=merged[-1]['end']:
            merged[-1]['end']=max(merged[-1]['end'],item['end'])
        else: merged.append(dict(item))
    immutable=[]; cursor=0
    for item in merged:
        immutable.append(original[cursor:item['start']]);cursor=item['end']
    immutable.append(original[cursor:])
    # Prefix/suffix may both be empty; interior immutable anchors are required
    # to be nonempty and unique, or the safest decision is BLOCKED_SCOPE.
    if immutable[0] and not edited.startswith(immutable[0]):
        return {'code':'IMMUTABLE_PREFIX_CHANGED'}
    if immutable[-1] and not edited.endswith(immutable[-1]):
        return {'code':'IMMUTABLE_SUFFIX_CHANGED'}
    start=len(immutable[0]); end=len(edited)-len(immutable[-1])
    for part in immutable[1:-1]:
        if not part:
            continue
        found=edited.find(part,start,end)
        if found<0:
            return {'code':'IMMUTABLE_MIDDLE_CHANGED'}
        if edited.find(part,found+1,end)>=0:
            return {'code':'AMBIGUOUS_IMMUTABLE_ANCHOR'}
        start=found+len(part)
    return {'code':'IMMUTABLE_SEGMENTS_EXACT'}


def check_scope(context: dict, original: str, edited: str) -> dict:
    """Check every changed source range, plus explicit protected ranges.

    Diff ambiguity can conservatively reject an edit. It must not silently
    expand the declared source range. Callers must never override scope with a
    semantic-review acknowledgement or a high-risk override flag.
    """
    validate_context(context, original)
    if not isinstance(edited, str):
        raise ValueError('Edited text must be a string')
    base = {'status': 'WITHIN_SCOPE', 'violations': [], 'scope': context['scope'],
            'source_sha256': context['source_sha256'], 'edited_sha256': _sha(edited),
            'text_scope_checked': True, 'source_fidelity_checked': False,
            'authorization_verified_by_software': False}
    if context['basis_kind'] == 'materials':
        return {**base, 'text_scope_checked': False,
                'notice': 'WRITE requires claim-to-source review. Materials are not an unchanged prose baseline.'}
    if original == edited:
        return base
    if context.get('output_form') == 'EXTRACTED_ARTICLES':
        if not context['policy']['may_rewrite_language']:
            return {**base, 'status':'BLOCKED_SCOPE',
                    'violations':[{'code':'BODY_EDIT_NOT_ALLOWED', 'mode':context['mode']}]}
        detail=verify_extracted_sections(original,edited,
                    allowed=context.get('allowed_sections') or [],
                    protected=context.get('protected_sections') or [])
        return {**base, **detail}
    if not context['policy']['may_rewrite_language'] or context['scope'] == 'NONE':
        return {**base, 'status': 'BLOCKED_SCOPE',
                'violations': [{'code': 'BODY_EDIT_NOT_ALLOWED', 'mode': context['mode']} ]}
    if context['scope'] == 'DOCUMENT' and not context['protected_ranges']:
        return base
    anchors=_anchor_scope_check(context,original,edited)
    if anchors is not None:
        return base if anchors['code']=='IMMUTABLE_SEGMENTS_EXACT' else {
            **base,'status':'BLOCKED_SCOPE',
            'violations':[{'code':anchors['code']}],
            'notice':'Local edit boundary could not be verified exactly; no automatic fallback to full-document permission.'}
    # Most local edits have long unchanged prefixes/suffixes. Trim them before
    # diffing so a long report with one changed paragraph stays inexpensive.
    left = 0
    limit = min(len(original), len(edited))
    while left < limit and original[left] == edited[left]:
        left += 1
    old_end, new_end = len(original), len(edited)
    while old_end > left and new_end > left and original[old_end - 1] == edited[new_end - 1]:
        old_end -= 1
        new_end -= 1
    if _contained(left, old_end, context['allowed_ranges']) and not any(
            (span['start'] < left < span['end']) if left == old_end
            else (left < span['end'] and span['start'] < old_end)
            for span in context['protected_ranges']):
        return base
    violations = []
    matcher = difflib.SequenceMatcher(None, original[left:old_end], edited[left:new_end], autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == 'equal':
            continue
        i1 += left
        i2 += left
        j1 += left
        j2 += left
        if not _contained(i1, i2, context['allowed_ranges']):
            violations.append({'code': 'OUTSIDE_ALLOWED_RANGE', 'operation': op,
                               'source_start': i1, 'source_end': i2,
                               'edited_start': j1, 'edited_end': j2})
        for protected in context['protected_ranges']:
            a, b = protected['start'], protected['end']
            overlaps = (a < i1 < b) if i1 == i2 else (i1 < b and a < i2)
            if overlaps:
                violations.append({'code': 'PROTECTED_RANGE_CHANGED', 'operation': op,
                                   'source_start': i1, 'source_end': i2,
                                   'protection_kind': protected['kind']})
    return {**base, 'status': 'BLOCKED_SCOPE' if violations else 'WITHIN_SCOPE',
            'violations': violations}
