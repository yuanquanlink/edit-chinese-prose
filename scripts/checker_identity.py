"""Deterministic rule/checker identity shared by all review paths.

Any installed rule or checker code change invalidates an earlier review. This
is an integrity fingerprint (not a digital signature or proof of approval).
"""
from __future__ import annotations
import hashlib
from functools import lru_cache
from pathlib import Path

RELEASE='3.0.0-rc7'
ROOT=Path(__file__).resolve().parents[1]


def _relevant_files():
    refs=(p for p in (ROOT/'references').rglob('*') if p.is_file() and p.suffix in {'.md','.yaml','.yml'})
    code=(p for p in (ROOT/'scripts').rglob('*.py') if p.is_file())
    return sorted([ROOT/'SKILL.md', *refs, *code],key=lambda p:str(p.relative_to(ROOT)))


@lru_cache(maxsize=4)
def _hash_snapshot(snapshot: tuple[tuple[str,int,int],...]) -> str:
    digest=hashlib.sha256()
    for rel,_,_ in snapshot:
        digest.update(rel.encode('utf-8'))
        digest.update(b'\x00')
        digest.update((ROOT/rel).read_bytes())
        digest.update(b'\x00')
    return digest.hexdigest()


def ruleset_fingerprint() -> str:
    snapshot=tuple((str(p.relative_to(ROOT)),p.stat().st_size,p.stat().st_mtime_ns) for p in _relevant_files())
    return _hash_snapshot(snapshot)


def checker_identity(prefix: str = 'hwe') -> str:
    return f'{prefix}-{RELEASE}:{ruleset_fingerprint()[:24]}'
