"""Explicit editing scope checks. Caller must verify that authorization came from the user."""
from __future__ import annotations

MODES = {'EDIT', 'AUDIT', 'WRITE', 'EMBED', 'COMPARE'}
PERMISSIONS = {'LANGUAGE_EDIT', 'RESEARCH_REVIEW', 'SUBSTANTIVE_REVISION'}
DEFAULTS = {
    'EDIT': 'LANGUAGE_EDIT',
    'AUDIT': 'RESEARCH_REVIEW',
    'WRITE': 'LANGUAGE_EDIT',  # Drafting based on supplied material; no hidden revision rights.
    'EMBED': 'LANGUAGE_EDIT',
    'COMPARE': 'LANGUAGE_EDIT',
}


def resolve(mode: str = 'EDIT', permission: str | None = None,
            authorize_substantive: bool = False) -> dict:
    if not isinstance(mode, str):
        raise ValueError('An explicit task mode is required; resolve uncertain intent in the host')
    mode = mode.upper()
    if mode not in MODES:
        raise ValueError(f'unknown mode: {mode}')
    if permission is not None and not isinstance(permission, str):
        raise ValueError('Editing permission must be a string')
    permission = (permission or DEFAULTS[mode]).upper()
    if permission not in PERMISSIONS:
        raise ValueError(f'unknown editing permission: {permission}')
    if permission == 'SUBSTANTIVE_REVISION' and not authorize_substantive:
        raise ValueError('SUBSTANTIVE_REVISION requires valid user authorization for this scope; existing authorization remains valid')
    if authorize_substantive and permission != 'SUBSTANTIVE_REVISION':
        raise ValueError('substantive authorization flag requires SUBSTANTIVE_REVISION permission')
    if mode == 'AUDIT' and permission != 'RESEARCH_REVIEW':
        raise ValueError('AUDIT is review only; choose RESEARCH_REVIEW permission')
    if permission == 'RESEARCH_REVIEW' and mode != 'AUDIT':
        raise ValueError('RESEARCH_REVIEW does not authorize rewriting; use AUDIT mode')
    if mode in {'COMPARE'} and permission == 'SUBSTANTIVE_REVISION':
        raise ValueError('COMPARE reports differences; it does not carry substantive revision authorization')
    return {
        'mode': mode,
        'permission': permission,
        'may_rewrite_language': mode in {'EDIT', 'WRITE', 'EMBED'},
        'may_change_core_claims': permission == 'SUBSTANTIVE_REVISION',
        'must_preserve_supplied_claims': permission != 'SUBSTANTIVE_REVISION',
        'may_generate_supported_analysis': mode == 'WRITE',
        'basis_kind': 'materials' if mode == 'WRITE' else 'original_draft',
        'review_only': mode in {'AUDIT', 'COMPARE'},
        'authorization_verified_by_software': False,
        'notes': 'An authorization flag records caller intent, not evidence. The host must verify the user request and any still-applicable authorization; do not ask again when it is already established.'
    }
