"""Map detectable personal-language patterns to confirmed registry actions.

The scanner protects quotation and code. This gate creates review candidates;
not every personal preference can be machine-enforced. The registry is loaded
without requiring optional YAML packages.
"""
from __future__ import annotations
from pathlib import Path
import re
try:
    from .pattern_scan import scan_text
except ImportError:
    from pattern_scan import scan_text

REGISTRY=Path(__file__).resolve().parents[1]/'references/rule-registry.yaml'


def confirmed_blocks() -> set[str]:
    result=set()
    for mapping in re.findall(r'^\s*-\s*\{([^}\n]+)\}',REGISTRY.read_text(encoding='utf-8'),flags=re.M):
        props=dict((k.strip(),v.strip()) for k,v in re.findall(r'([\w-]+)\s*:\s*([^,}]+)',mapping))
        if (props.get('id','').startswith('PERS-') and props.get('origin')=='USER_HARD'
                and props.get('action')=='BLOCK'):
            result.add(props['id'])
    return result


def inspect_personal_patterns(text: str) -> list[dict]:
    blocks=confirmed_blocks()
    candidates=[]
    for hit in scan_text(text):
        parent=re.match(r'^PERS-\d+',hit['rule_id'])
        parent=parent.group() if parent else None
        if parent and parent not in blocks:continue
        if not parent and not hit['rule_id'].startswith('META-'):continue
        start,end=hit['span']
        candidates.append({'rule_id':hit['rule_id'],
                           'severity':'HIGH' if parent else 'MEDIUM',
                           'line':hit['line'],'column':hit['column'],
                           'excerpt':text[start:end][:180],
                           'reason':'已确认表达约束候选；准确引文、固定条款和明确原样保留可经来源审查记录豁免。'})
    return candidates
