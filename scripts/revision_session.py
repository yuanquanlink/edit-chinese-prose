"""Verified local snapshots and version-bound caller review records.

The manifest is the commit point. A journal recovers interrupted cache updates;
unrelated external edits are never overwritten. Review declarations do not
prove semantic equivalence or approve publication.
"""
from __future__ import annotations
from contextlib import contextmanager
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

try:
    from .delivery_integrity import inspect_delivery
    from .task_context import build_context, validate_context, check_scope, source_blocks
    from .diagnostic_issues import collect_issues
    from .checker_identity import checker_identity
    from .task_router import route as route_request
except ImportError:
    from delivery_integrity import inspect_delivery
    from task_context import build_context, validate_context, check_scope, source_blocks
    from diagnostic_issues import collect_issues
    from checker_identity import checker_identity
    from task_router import route as route_request

CHECKER_VERSION = 'hwe-review-2.3.0-rc4'


def _checker_id() -> str:
    return checker_identity(CHECKER_VERSION)
_RESOLUTIONS = {'EQUIVALENT', 'AUTHORIZED_CHANGE', 'VERIFIED', 'RESTORED_CONTENT', 'UNRESOLVED'}
_RANK = {'READY_FOR_SEMANTIC_REVIEW': 0, 'REVIEW_REQUIRED': 1, 'BLOCK_UNTIL_REVIEW': 2}


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _dump(value) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2)


def _read(path: Path) -> str:
    return path.read_bytes().decode('utf-8')


def _json(path: Path):
    return json.loads(_read(path))


def _write_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', newline='',
                                         dir=str(path.parent), delete=False) as handle:
            temporary = Path(handle.name)
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None and temporary.exists():
            temporary.unlink()


@contextmanager
def _locked(directory: Path, *, create: bool = False):
    directory = Path(directory)
    if create:
        directory.mkdir(parents=True, exist_ok=True)
    if not directory.is_dir():
        raise ValueError('Unknown session directory')
    with (directory / '.session.lock').open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            handle.seek(0)
            if not handle.read(1):
                handle.write(b'0'); handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _snapshot_path(directory: Path, entry: dict) -> Path:
    relative = entry.get('snapshot', f"revisions/r{entry['revision']:04d}.md")
    if not re.fullmatch(r'revisions/r\d{4,}(?:-[a-f0-9]{12,64})?\.md', relative):
        raise ValueError('Invalid snapshot path in session manifest')
    return directory / relative


def _snapshot(directory: Path, entry: dict, original: str) -> str:
    if entry['revision'] == 0 and 'snapshot' not in entry:
        text = original
    else:
        path = _snapshot_path(directory, entry)
        if not path.is_file():
            raise ValueError('Stored revision snapshot is missing')
        text = _read(path)
    if _sha(text) != entry['sha256']:
        raise ValueError('Stored revision snapshot hash does not match its history record')
    return text


def _save_snapshot(directory: Path, revision: int, text: str) -> str:
    relative = f'revisions/r{revision:04d}.md'
    path = directory / relative
    if path.exists() and _read(path) != text:
        # An interrupted, uncommitted transaction may have used this number.
        relative = f'revisions/r{revision:04d}-{_sha(text)[:16]}.md'
        path = directory / relative
    if path.exists():
        if _sha(_read(path)) != _sha(text):
            raise ValueError('An existing immutable snapshot has different content')
    else:
        _write_atomic(path, text)
    return relative


def _entry(manifest: dict, revision: int) -> dict:
    matches = [x for x in manifest['history'] if x['revision'] == revision]
    if len(matches) != 1:
        raise ValueError('Unknown or duplicate revision in session history')
    return matches[0]


def _task_basis(directory: Path, manifest: dict, original: str) -> str:
    return _snapshot(directory, _entry(manifest, manifest.get('task_basis_revision', 0)), original)


def _context_digest(manifest: dict) -> str:
    return _sha(_dump({'context': manifest['task_context'],
                       'basis_revision': manifest.get('task_basis_revision', 0),
                       'task_revision': manifest.get('task_revision', 0)}))


def _recover_cache(directory: Path, manifest: dict, current: str) -> None:
    journal, cache = directory / 'pending.json', directory / 'current.md'
    actual = _sha(_read(cache)) if cache.exists() else None
    if journal.exists():
        pending = _json(journal)
        if _sha(_dump(manifest)) not in {pending.get('from_manifest_sha256'), pending.get('to_manifest_sha256')}:
            raise ValueError('Interrupted transaction does not match the manifest; reconciliation required')
        if actual not in {None, pending.get('from_sha256'), pending.get('to_sha256')}:
            raise ValueError('Current text changed externally during an interrupted transaction; preserving it')
        if actual != manifest['current_sha256']:
            _write_atomic(cache, current)
        journal.unlink()
    elif actual != manifest['current_sha256']:
        raise ValueError('Session content changed outside the revision workflow; manual reconciliation required.')


def _verify(directory: Path) -> tuple[dict, str, str]:
    """Call under the session lock; legacy records are verified before migration."""
    manifest = _json(directory / 'session.json')
    if manifest.get('format') not in {1, 2}:
        raise ValueError('Unsupported revision session format')
    original = _read(directory / 'original.md')
    if _sha(original) != manifest['original_sha256']:
        raise ValueError('Original source changed outside the revision workflow')
    current_entry = _entry(manifest, manifest['revision'])
    if current_entry['sha256'] != manifest['current_sha256']:
        raise ValueError('Current revision and history hash disagree')
    if manifest['format'] == 1:
        current = _read(directory / 'current.md')
        if _sha(current) != manifest['current_sha256']:
            raise ValueError('Legacy session content changed externally; reconciliation required')
        verified = [(entry, _snapshot(directory, entry, original)) for entry in manifest['history']]
        for entry, content in verified:
            entry['snapshot'] = _save_snapshot(directory, entry['revision'], content)
        manifest.update(format=2, task_context=build_context(original), reviews=[],
                        migration={'from_format': 1, 'legacy_review_claims_imported': False})
        _write_atomic(directory / 'session.json', _dump(manifest))
    current = _snapshot(directory, current_entry, original)
    _recover_cache(directory, manifest, current)
    validate_context(manifest['task_context'], _task_basis(directory, manifest, original))
    return manifest, original, current


def initialize(directory: Path, original: str, task_context: dict | None = None) -> dict:
    directory = Path(directory)
    context = deepcopy(task_context) if task_context is not None else build_context(original)
    validate_context(context, original)
    with _locked(directory, create=True):
        if any(p.name != '.session.lock' for p in directory.iterdir()):
            raise ValueError('Session directory already has content; refusing overwrite.')
        snapshot = _save_snapshot(directory, 0, original)
        _write_atomic(directory / 'original.md', original)
        _write_atomic(directory / 'current.md', original)
        manifest = {'format': 2, 'revision': 0, 'original_sha256': _sha(original),
                    'current_sha256': _sha(original), 'task_context': context, 'reviews': [],
                    'task_basis_revision': 0, 'task_revision': 0, 'task_history': [],
                    'history': [{'revision': 0, 'sha256': _sha(original), 'source': 'original', 'snapshot': snapshot,
                                 'content_role': 'MATERIALS' if context['mode'] == 'WRITE' else 'DRAFT'}],
                    'notice': 'Local snapshots and caller reviews; no automatic semantic certification.'}
        _write_atomic(directory / 'session.json', _dump(manifest))
    return {'status': 'CREATED', 'revision': 0, 'path': str(directory), 'sha256': _sha(original)}


def _presentation(manifest: dict) -> dict:
    """Same trusted task-reading context as one-off delivery defaults."""
    ctx=manifest['task_context']
    inferred=route_request(ctx.get('request',''),genre=ctx.get('genre','general')) if ctx.get('request','').strip() else {}
    return {'audience':'', 'medium':inferred.get('medium','written'),
            'purpose':inferred.get('purpose',''), 'task_type':ctx.get('request','')}


def _pair(source: str, edited: str, *, materials: bool = False,
          task_context: dict | None = None, reading: dict | None = None) -> dict:
    return inspect_delivery(source,edited,source_role='MATERIALS' if materials else 'ORIGINAL',
                            task_context=task_context,check_task_scope=False,**(reading or {}))


def _is_materials(manifest: dict, revision: int) -> bool:
    if manifest['task_context']['mode'] != 'WRITE':
        return False
    entry = _entry(manifest, revision)
    return entry.get('content_role', 'MATERIALS' if revision == 0 else 'DRAFT') == 'MATERIALS'


def _issues(diagnostic: dict, source_sha: str, target_sha: str, comparison: str) -> list[dict]:
    """Map canonical issues into stable, source/target-bound session IDs."""
    result=[]
    checker=_checker_id()
    for issue in collect_issues(diagnostic):
        identity={'checker':checker,'source':source_sha,'target':target_sha,
                  'canonical_issue_id':issue['issue_id']}
        category=('material' if issue['code'].startswith(('MATERIAL_', 'UNMATCHED_MATERIAL'))
                  else issue['group'].lower())
        result.append({'issue_id':'I-'+_sha(_dump(identity))[:20],
                       'canonical_issue_id':issue['issue_id'],
                       'code':issue['code'], 'category':category,
                       'source_sha256':source_sha,'target_sha256':target_sha,
                       'comparisons':[comparison],'severity':issue['severity'],
                       'blocking':issue['severity']=='HIGH' or (category=='content' and issue['severity']=='MEDIUM'),
                       'detail':issue})
    return result


def _diagnostics(manifest: dict, original: str, before: str, edited: str,
                 *, before_is_materials: bool = False) -> dict:
    writing=manifest['task_context']['mode']=='WRITE'
    reading=_presentation(manifest)
    adjacent=_pair(before,edited,materials=writing and before_is_materials,reading=reading)
    cumulative=_pair(original,edited,materials=writing,reading=reading,
                     task_context=manifest['task_context'])
    combined={}
    for label,source,diagnostic in [('adjacent',before,adjacent),('cumulative',original,cumulative)]:
        for issue in _issues(diagnostic,_sha(source),_sha(edited),label):
            if issue['issue_id'] in combined:
                combined[issue['issue_id']]['comparisons'].append(label)
            else:combined[issue['issue_id']]=issue
    return {'adjacent':adjacent,'cumulative':cumulative,'issues':list(combined.values()),
            'raw_status':max((adjacent['risk_status'],cumulative['risk_status']),key=lambda x:_RANK.get(x,1)),
            'risk_status':cumulative['risk_status']}


def _check_base(current: str, expected: str | None) -> None:
    if expected is not None and expected != _sha(current):
        raise ValueError('Concurrent change detected: revision base hash does not match current document.')


def _scope(directory: Path, manifest: dict, original: str, edited: str) -> dict:
    return check_scope(manifest['task_context'], _task_basis(directory, manifest, original), edited)


def _review_event(manifest: dict, diagnostics: dict, *, review_note: str,
                  decisions: list[dict] | None, content_reviewed: bool,
                  readability_reviewed: bool, allow_high_risk: bool) -> dict:
    if decisions is not None and (not isinstance(decisions, list) or any(not isinstance(d, dict) for d in decisions)):
        raise ValueError('Review decisions must be a list of decision objects')
    if any(type(value) is not bool for value in (content_reviewed, readability_reviewed, allow_high_risk)):
        raise ValueError('Review acknowledgement flags must be booleans')
    if not isinstance(review_note, str) or not review_note.strip():
        raise ValueError('Review requires a concrete written note')
    if decisions and not content_reviewed:
        raise ValueError('Issue decisions require acknowledged content review')
    lookup = {issue['issue_id']: issue for issue in diagnostics['issues']}
    recorded, seen = [], set()
    for decision in decisions or []:
        issue_id, resolution = decision.get('issue_id'), decision.get('resolution')
        if not isinstance(issue_id, str) or not isinstance(resolution, str) or issue_id not in lookup or issue_id in seen or resolution not in _RESOLUTIONS:
            raise ValueError('Review decisions must identify unique current issues and valid resolutions')
        if not isinstance(decision.get('note'), str) or not decision['note'].strip():
            raise ValueError('Each issue decision requires its own explanation')
        if resolution == 'AUTHORIZED_CHANGE' and manifest['task_context']['permission'] != 'SUBSTANTIVE_REVISION':
            raise ValueError('An authorized substantive change requires that task permission')
        if resolution == 'VERIFIED' and manifest['task_context']['mode'] != 'WRITE' and manifest['task_context']['permission'] != 'SUBSTANTIVE_REVISION':
            raise ValueError('Use EQUIVALENT for language editing; factual revision requires substantive permission')
        if resolution == 'RESTORED_CONTENT':
            history = _entry(manifest, manifest['revision'])
            if history.get('source') not in {'restore', 'restore_block'} or set(lookup[issue_id]['comparisons']) != {'adjacent'}:
                raise ValueError('RESTORED_CONTENT only addresses adjacent-only candidates of the current restoration; original-source issues remain separate')
        if resolution != 'UNRESOLVED' and lookup[issue_id]['severity'] == 'HIGH' and not allow_high_risk:
            raise ValueError('Resolving a high-risk candidate requires explicit high-risk acknowledgement')
        recorded.append({'issue_id': issue_id, 'resolution': resolution, 'note': decision['note']})
        seen.add(issue_id)
    return {'review_id': f"R-{len(manifest.get('reviews', [])) + 1:04d}",
            'revision': manifest['revision'], 'source_sha256': manifest['original_sha256'],
            'current_sha256': manifest['current_sha256'], 'checker_version': _checker_id(),
            'task_context_sha256': _context_digest(manifest),
            'review_note': review_note, 'decisions': recorded,
            'content_review_acknowledged': bool(content_reviewed),
            'readability_review_acknowledged': bool(readability_reviewed),
            'semantic_equivalence_proven': False,
            'notice': 'Caller declarations; a general note does not resolve individual candidates.'}


def _persist_revision(directory: Path, manifest: dict, edited: str, entry: dict,
                      review: dict | None = None) -> dict:
    updated = deepcopy(manifest)
    revision = manifest['revision'] + 1
    entry = dict(entry, revision=revision, sha256=_sha(edited),
                 snapshot=_save_snapshot(directory, revision, edited))
    updated.update(revision=revision, current_sha256=_sha(edited))
    updated['history'].append(entry)
    if review is not None:
        updated['reviews'].append(dict(review, revision=revision, current_sha256=_sha(edited)))
    pending = {'from_manifest_sha256': _sha(_dump(manifest)), 'to_manifest_sha256': _sha(_dump(updated)),
               'from_sha256': manifest['current_sha256'], 'to_sha256': _sha(edited)}
    _write_atomic(directory / 'pending.json', _dump(pending))
    _write_atomic(directory / 'session.json', _dump(updated))  # Commit point.
    _write_atomic(directory / 'current.md', edited)
    (directory / 'pending.json').unlink()
    return updated


def commit(directory: Path, edited: str, base_sha256: str | None = None,
           acknowledge_review: bool = False, allow_high_risk: bool = False,
           review_note: str | None = None, *, confirm_draft: bool = False) -> dict:
    if any(type(value) is not bool for value in (acknowledge_review, allow_high_risk, confirm_draft)):
        raise ValueError('Review acknowledgement flags must be booleans')
    directory = Path(directory)
    with _locked(directory):
        manifest, original, current = _verify(directory)
        _check_base(current, base_sha256)
        if confirm_draft and not _is_materials(manifest, manifest['revision']):
            raise ValueError('Draft confirmation applies only to a WRITE session currently holding source materials')
        scope = _scope(directory, manifest, original, edited)
        if scope['status'] != 'WITHIN_SCOPE':
            return dict(scope, revision=manifest['revision'])
        diagnostics = _diagnostics(manifest, original, current, edited,
                                   before_is_materials=_is_materials(manifest, manifest['revision']))
        if edited == current and not confirm_draft:
            if acknowledge_review:
                review = _review_event(manifest, _current_diagnostics(directory, manifest, original, current),
                                       review_note=review_note, decisions=None, content_reviewed=True,
                                       readability_reviewed=False, allow_high_risk=allow_high_risk)
                manifest['reviews'].append(review)
                _write_atomic(directory / 'session.json', _dump(manifest))
                return {'status': 'REVIEW_RECORDED', 'revision': manifest['revision'], 'sha256': _sha(current),
                        'review': review, 'semantic_equivalence_proven': False}
            return {'status': 'UNCHANGED', 'revision': manifest['revision'], 'sha256': _sha(current)}
        # A new WRITE draft may legitimately omit source material, but it must
        # not silently make a HIGH factual change during its first commit.
        # Medium source-tracing candidates remain for review at delivery.
        blocking = ([i for i in diagnostics['issues'] if i['blocking'] and i['severity']=='HIGH']
                    if _is_materials(manifest,manifest['revision']) and manifest['task_context']['mode']=='WRITE'
                    else [i for i in diagnostics['issues'] if i['blocking']])
        if any(i['severity'] == 'HIGH' for i in blocking) and not (acknowledge_review and allow_high_risk and review_note):
            return {'status': 'BLOCKED_HIGH_RISK', 'revision': manifest['revision'],
                    'reason': 'High-risk candidate requires explicit review, explanation and acknowledged authority.',
                    'diagnostics': diagnostics}
        if blocking and not (acknowledge_review and review_note):
            return {'status': 'BLOCKED_REVIEW_REQUIRED', 'revision': manifest['revision'],
                    'reason': 'Source or latest-version differences require review before saving.', 'diagnostics': diagnostics}
        if allow_high_risk and not acknowledge_review:
            raise ValueError('High-risk override requires explicit review acknowledgement')
        review = None
        if acknowledge_review:
            review = _review_event(manifest, diagnostics, review_note=review_note, decisions=None,
                                   content_reviewed=True, readability_reviewed=False, allow_high_risk=allow_high_risk)
        history = {'source': 'commit', 'content_role': 'DRAFT', 'draft_confirmation': confirm_draft,
                   'diagnostic_status': diagnostics['raw_status'],
                   'semantic_review_acknowledged': bool(acknowledge_review), 'semantic_equivalence_proven': False,
                   'review_note': review_note if acknowledge_review else None, 'risk_override_used': bool(allow_high_risk)}
        updated = _persist_revision(directory, manifest, edited, history, review)
        return {'status': 'COMMITTED', 'revision': updated['revision'], 'sha256': _sha(edited),
                'semantic_review_acknowledged': bool(acknowledge_review),
                'notice': 'Snapshot saved. Review declarations do not certify content or approve publication.'}


def _current_diagnostics(directory: Path, manifest: dict, original: str, current: str) -> dict:
    revision = manifest['revision']
    previous = original if revision == 0 else _snapshot(directory, _entry(manifest, revision - 1), original)
    return _diagnostics(manifest, original, previous, current,
                        before_is_materials=_is_materials(manifest, max(0, revision - 1)))


def record_review(directory: Path, review_note: str, decisions: list[dict] | None = None,
                  acknowledge_review: bool = True, allow_high_risk: bool = False,
                  base_sha256: str | None = None, *, content_reviewed: bool = True,
                  readability_reviewed: bool = False) -> dict:
    directory = Path(directory)
    if type(acknowledge_review) is not bool or not acknowledge_review:
        raise ValueError('Recording a review requires caller acknowledgement')
    with _locked(directory):
        manifest, original, current = _verify(directory)
        _check_base(current, base_sha256)
        review = _review_event(manifest, _current_diagnostics(directory, manifest, original, current),
                               review_note=review_note, decisions=decisions, content_reviewed=content_reviewed,
                               readability_reviewed=readability_reviewed, allow_high_risk=allow_high_risk)
        manifest['reviews'].append(review)
        _write_atomic(directory / 'session.json', _dump(manifest))
        return {'status': 'REVIEW_RECORDED', 'revision': manifest['revision'], 'sha256': _sha(current),
                'review': review, 'semantic_equivalence_proven': False}


def inspect_session(directory: Path) -> dict:
    directory = Path(directory)
    with _locked(directory):
        manifest, _, _ = _verify(directory)
        return dict(manifest, status='SESSION_READY', sha256=manifest['current_sha256'])


def update_task_context(directory: Path, new_context: dict, change_note: str,
                        base_sha256: str | None = None) -> dict:
    """Record an already established task decision without resetting text history."""
    if not isinstance(new_context, dict):
        raise ValueError('New task context must be an object')
    if not isinstance(change_note, str) or not change_note.strip():
        raise ValueError('Task updates require a concrete explanation of the effective decision')
    directory = Path(directory)
    with _locked(directory):
        manifest, original, current = _verify(directory)
        _check_base(current, base_sha256)
        context = deepcopy(new_context)
        was_writing = manifest['task_context']['mode'] == 'WRITE'
        if was_writing != (context.get('mode') == 'WRITE'):
            raise ValueError('WRITE material sessions and original-draft sessions cannot be interchanged')
        basis_sha = context.get('source_sha256')
        if basis_sha == manifest['original_sha256']:
            basis_revision, basis = 0, original
        elif not was_writing and basis_sha == manifest['current_sha256']:
            basis_revision, basis = manifest['revision'], current
        else:
            raise ValueError('Task basis must match the original or current verified text; WRITE remains bound to its original materials')
        validate_context(context, basis)
        coverage = check_scope(context, basis, current)
        if coverage['status'] != 'WITHIN_SCOPE':
            return dict(coverage, revision=manifest['revision'],
                        reason='The proposed task scope does not cover existing changes against its chosen basis; task unchanged.')
        previous_digest = _context_digest(manifest)
        old_context = deepcopy(manifest['task_context'])
        old_basis = manifest.get('task_basis_revision', 0)
        manifest['task_context'] = context
        manifest['task_basis_revision'] = basis_revision
        manifest['task_revision'] = manifest.get('task_revision', 0) + 1
        current_digest = _context_digest(manifest)
        event = {'task_revision': manifest['task_revision'], 'text_revision': manifest['revision'],
                 'current_sha256': manifest['current_sha256'], 'change_note': change_note,
                 'previous_context': old_context, 'context': context,
                 'previous_basis_revision': old_basis, 'basis_revision': basis_revision,
                 'previous_context_sha256': previous_digest, 'context_sha256': current_digest,
                 'authorization_verified_by_software': False}
        manifest.setdefault('task_history', []).append(event)
        _write_atomic(directory / 'session.json', _dump(manifest))
        return {'status': 'TASK_CONTEXT_UPDATED', 'revision': manifest['revision'],
                'sha256': manifest['current_sha256'], 'task_revision': manifest['task_revision'],
                'task_basis_revision': basis_revision, 'task_context_sha256': current_digest,
                'review_invalidation': 'Earlier task-context reviews remain in history but are not current.'}


def inspect_session_delivery(directory: Path) -> dict:
    directory = Path(directory)
    with _locked(directory):
        manifest, original, current = _verify(directory)
        diagnostics = _current_diagnostics(directory, manifest, original, current)
        scope = _scope(directory, manifest, original, current)
        reviews = [r for r in manifest['reviews'] if r['revision'] == manifest['revision']
                   and r['source_sha256'] == manifest['original_sha256']
                   and r['current_sha256'] == manifest['current_sha256'] and r['checker_version'] == _checker_id()
                   and r.get('task_context_sha256') == _context_digest(manifest)]
        resolutions = {}
        for review in reviews:
            resolutions.update({d['issue_id']: d for d in review['decisions']})
        issues = [dict(i, resolution=resolutions.get(i['issue_id'])) for i in diagnostics['issues']]
        unresolved = [i for i in issues if i['resolution'] is None or i['resolution']['resolution'] == 'UNRESOLVED']
        content_reviewed = any(r['content_review_acknowledged'] for r in reviews)
        readability_reviewed = any(r['readability_review_acknowledged'] for r in reviews)
        if _is_materials(manifest, manifest['revision']):
            status = 'DRAFT_REQUIRED'
        elif scope['status'] != 'WITHIN_SCOPE':
            status = scope['status']
        elif any(i['severity'] == 'HIGH' for i in unresolved):
            status = 'BLOCK_UNTIL_REVIEW'
        elif unresolved:
            status = 'REVIEW_REQUIRED'
        elif content_reviewed and readability_reviewed and any(i['severity']=='HIGH' for i in issues):
            status = 'HIGH_RISK_REVIEW_DOCUMENTED'
        elif content_reviewed and readability_reviewed:
            status = 'REVIEW_RECORDED'
        elif content_reviewed:
            status = 'READY_FOR_READABILITY_REVIEW'
        else:
            status = 'READY_FOR_SEMANTIC_REVIEW'
        return {'status': status, 'risk_status': ('BLOCKED_SCOPE' if scope['status'] != 'WITHIN_SCOPE' else diagnostics['risk_status']),
                'diagnostic_status': diagnostics['risk_status'],
                'release_state': ('REVIEW_RECORDED' if status == 'REVIEW_RECORDED' else 'NOT_RELEASED'),
                'revision': manifest['revision'], 'sha256': manifest['current_sha256'],
                'scope': scope, 'diagnostics': diagnostics, 'issues': issues,
                'unresolved_issue_ids': [i['issue_id'] for i in unresolved], 'current_reviews': reviews,
                'content_review_acknowledged': content_reviewed, 'readability_review_acknowledged': readability_reviewed,
                'semantic_equivalence_proven': False,
                'notice': 'Current-version declarations and unresolved candidates; no automatic quality certification.'}


def restore_revision(directory: Path, revision: int = 0, *, base_sha256: str | None = None) -> dict:
    directory = Path(directory)
    with _locked(directory):
        manifest, original, current = _verify(directory)
        _check_base(current, base_sha256)
        source = _entry(manifest, revision)
        content = _snapshot(directory, source, original)
        scope = _scope(directory, manifest, original, content)
        if scope['status'] != 'WITHIN_SCOPE':
            return dict(scope, revision=manifest['revision'])
        if content == current:
            return {'status': 'UNCHANGED', 'revision': manifest['revision'], 'sha256': _sha(current)}
        diagnostics = _diagnostics(manifest, original, current, content,
                                   before_is_materials=_is_materials(manifest, manifest['revision']))
        entry = {'source': 'restore', 'restore_source_revision': revision,
                 'content_role': 'MATERIALS' if _is_materials(manifest, revision) else 'DRAFT',
                 'restore_source_sha256': source['sha256'], 'snapshot_hash_verified': True,
                 'diagnostic_status': diagnostics['raw_status'], 'semantic_review_acknowledged': False,
                 'semantic_equivalence_proven': False, 'risk_override_used': False,
                 'notice': 'Requested restoration of a verified snapshot; no semantic review was inferred.'}
        updated = _persist_revision(directory, manifest, content, entry)
        return {'status': 'RESTORED_REVISION', 'from_revision': revision, 'revision': updated['revision'],
                'sha256': _sha(content), 'snapshot_hash_verified': True, 'semantic_review_acknowledged': False}


def restore_block(directory: Path, block_number: int, *, current_block_number: int | None = None,
                  base_sha256: str | None = None, mapping_note: str | None = None) -> dict:
    directory = Path(directory)
    with _locked(directory):
        manifest, original, current = _verify(directory)
        _check_base(current, base_sha256)
        before, after = source_blocks(original), source_blocks(current)
        if not 1 <= block_number <= len(before):
            raise ValueError('Original block number out of range')
        if manifest['task_context']['mode'] == 'WRITE':
            return {'status': 'BLOCKED_MAPPING_REQUIRED', 'reason': 'Source material blocks are not draft paragraph identities.'}
        target = block_number - 1
        if current_block_number is not None:
            if base_sha256 is None or not isinstance(mapping_note, str) or not mapping_note.strip():
                raise ValueError('Explicit block mapping requires current document hash and a mapping explanation')
            destination = current_block_number - 1
            if not 0 <= destination < len(after):
                raise ValueError('Current block number out of range')
            mapping = 'caller_confirmed'
        else:
            if len(before) != len(after):
                return {'status': 'BLOCKED_STRUCTURE_MISMATCH', 'reason': 'Block count changed; explicit mapping is required.'}
            if any(i != target and item['text'] == before[target]['text'] for i, item in enumerate(after)):
                return {'status': 'BLOCKED_STRUCTURE_MISMATCH', 'reason': 'Original block appears at another position.'}
            if any(a['text'] != b['text'] for i, (a, b) in enumerate(zip(before, after)) if i != target):
                return {'status': 'BLOCKED_MAPPING_REQUIRED',
                        'reason': 'Other blocks changed; their order and identity cannot be inferred from positions.'}
            destination, mapping = target, 'unchanged_surrounding_blocks'
        old, block = before[target]['text'], after[destination]
        content = current[:block['start']] + old + current[block['end']:]
        scope = _scope(directory, manifest, original, content)
        if scope['status'] != 'WITHIN_SCOPE':
            return dict(scope, revision=manifest['revision'])
        if content == current:
            return {'status': 'UNCHANGED', 'revision': manifest['revision'], 'sha256': _sha(current)}
        diagnostics = _diagnostics(manifest, original, current, content)
        entry = {'source': 'restore_block', 'content_role': 'DRAFT', 'restore_source_revision': 0,
                 'restore_source_sha256': manifest['original_sha256'], 'original_block': block_number,
                 'current_block': destination + 1, 'mapping_basis': mapping, 'mapping_note': mapping_note,
                 'diagnostic_status': diagnostics['raw_status'], 'semantic_review_acknowledged': False,
                 'semantic_equivalence_proven': False, 'risk_override_used': False}
        updated = _persist_revision(directory, manifest, content, entry)
        return {'status': 'RESTORED_BLOCK', 'block': block_number, 'current_block': destination + 1,
                'revision': updated['revision'], 'sha256': _sha(content), 'mapping_basis': mapping,
                'semantic_review_acknowledged': False}
