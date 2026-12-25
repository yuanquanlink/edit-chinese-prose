#!/usr/bin/env python3
"""Unified offline review tools: diagnosis, permission-bound planning, voice and delivery."""
from __future__ import annotations
import argparse
import re
import json
from pathlib import Path

try:
    from .document_spans import mask_text
    from .pattern_scan import scan_text as scan_patterns
    from .strict_char_lint import scan_text as strict_chars
    from .integrity_diff import inspect
    from .paragraph_value import analyze as analyze_paragraphs
    from .edit_policy import resolve, PERMISSIONS, MODES
    from .voice_profile import load_and_validate
    from .delivery_integrity import inspect_delivery
    from .semantic_gate import inspect as inspect_semantics
    from .task_router import route as route_request
    from .edit_budget import plan as plan_budget
    from .revision_session import initialize, commit, restore_block, restore_revision, inspect_session, record_review, inspect_session_delivery, update_task_context
    from .task_context import build_context, validate_context, check_scope
    from .feedback_store import record as record_feedback,CATEGORIES
    from .rhetorical_audit import inspect_reading, inspect_segmented_reading
    from .claim_guard import inspect_claim_scope
    from .cross_domain_guard import inspect_critical_relations
    from .review_workflow import create_checkpoint, complete_checkpoint, validate_completed_record
except ImportError:
    from document_spans import mask_text
    from pattern_scan import scan_text as scan_patterns
    from strict_char_lint import scan_text as strict_chars
    from integrity_diff import inspect
    from paragraph_value import analyze as analyze_paragraphs
    from edit_policy import resolve, PERMISSIONS, MODES
    from voice_profile import load_and_validate
    from delivery_integrity import inspect_delivery
    from semantic_gate import inspect as inspect_semantics
    from task_router import route as route_request
    from edit_budget import plan as plan_budget
    from revision_session import initialize, commit, restore_block, restore_revision, inspect_session, record_review, inspect_session_delivery, update_task_context
    from task_context import build_context, validate_context, check_scope
    from feedback_store import record as record_feedback,CATEGORIES
    from rhetorical_audit import inspect_reading, inspect_segmented_reading
    from claim_guard import inspect_claim_scope
    from cross_domain_guard import inspect_critical_relations
    from review_workflow import create_checkpoint, complete_checkpoint, validate_completed_record

ROOT = Path(__file__).resolve().parents[1]
GENRES = {'general', 'finance', 'academic', 'business', 'technical', 'public'}


def _read_text(path: Path) -> str:
    # Task ranges and source hashes refer to the real text, including CRLF.
    with path.open('r', encoding='utf-8', newline='') as source:
        return source.read()


def routes(genre: str, workflow: str = 'full', objective_report: bool | None = None, purpose: str | None = None) -> list[str]:
    if workflow not in {'brief', 'full'}:
        raise ValueError('workflow must be brief or full')
    refs = [
        'references/00-priority-and-execution.md',
        'references/01-personal-rules.md',
        'references/09-authorization-boundaries.md',
        'references/16-content-selection.md',
        'references/17-natural-chinese.md',
        'references/21-reasoning-and-images.md',
        'references/23-voices.md',
        'references/25-context.md',
        f'references/registers/{genre}.md',
    ]
    if workflow == 'full':
        refs.extend([
            'references/05-editing-protocol.md',
            'references/11-delivery-integrity.md',
            'references/12-semantic-integrity-gate.md',
            'references/19-scenario-playbooks.md',
            'references/22-composition.md',
            'references/24-checks.md',
        ])
    if purpose != 'roadshow' and (objective_report is True or (objective_report is None and genre in {'finance', 'academic'})):
        refs.append('references/14-objective-readable-reports.md')
    if genre in {'finance', 'academic', 'business', 'technical'}:
        refs.append('references/03-domain-governance.md')
    if purpose == 'roadshow':
        refs.append('references/15-roadshow-outline-and-script.md')
    if purpose == 'conversation':
        refs.append('references/18-conversation-and-status.md')
    return list(dict.fromkeys(refs))


def guides_for_request(hint: dict) -> list[str]:
    """Reading suggestions only. Never narrow validation or grant permission."""
    text = hint['interpreted_request_span']
    purpose, genre = hint['purpose'], hint['genre']
    paths = []
    if hint['scope_requires_resolution'] or hint['deferred_action'] or len(hint['delivery_steps']) > 1 or hint['possible_substantive_intent']:
        paths.append('09-authorization-boundaries')
    if hint['continuity_guidance']:
        paths.append('13-user-experience-and-recovery')
    if hint['mode'] == 'COMPARE' or re.search('保留原意|保护区|逐字(?!稿|讲稿)|条件移位|数字变化', text):
        paths.append('12-semantic-integrity-gate')
    if re.search('词性|搭配|词义|语病|修饰|主谓|动宾|病句|歧义|指代|用词|语序|读法', text):
        paths.append('17-natural-chinese')
    if re.search('比喻|转折|前提|逻辑|推理|因果|递进|类比|并列|反例|论证', text):
        paths.append('21-reasoning-and-images')
    if hint['composition_guidance']:
        paths.append('07-paragraph-value-gate')
        if re.search('结构|通读|长文|全文|衔接|段落|过渡|全篇', text):
            paths.append('22-composition')
    if hint['voice_guidance']:
        paths.append('26-register')
        if re.search('样文|样稿|参考稿|口头禅|文风|平时|本人|像我|像自己', text):
            paths.append('10-voice-calibration')
    if purpose == 'conversation':
        paths.append('18-conversation-and-status')
    elif purpose == 'roadshow':
        paths.append('15-roadshow-outline-and-script')
    elif hint['objective_report'] or hint['judgment_guidance']:
        paths.append('14-objective-readable-reports')
    elif hint['medium'] in {'spoken', 'screen'} or re.search('采访|小说|诗歌|随笔|人物小稿|文案|影评|剧本', text):
        paths.append('23-voices')
    if hint['domain'] in {'medical','legal','finance'} or genre in {'academic','finance'} or hint['possible_substantive_intent']:
        paths.append('03-domain-governance')
    if genre != 'general':
        paths.append('registers/' + genre)
    if not paths and hint['mode'] == 'WRITE':
        paths.append('06-positive-writing-model')
    return ['references/' + path + '.md' for path in paths]


def audit(text: str, genre: str, character_opt_in: bool = False) -> dict:
    visible, spans, warnings = mask_text(text)
    paragraphs = analyze_paragraphs(text, genre=genre)
    return {
        'genre': genre,
        'paragraph_value_gate': {
            'paragraph_count': paragraphs['paragraph_count'],
            'candidate_count': paragraphs['candidate_count'],
            'candidates': [p for p in paragraphs['paragraphs'] if p['candidate_signals']],
            'notice': paragraphs['notice']
        },
        'status': 'REVIEW_REQUIRED' if warnings else 'DIAGNOSTIC_ONLY',
        'pattern_candidates': scan_patterns(text),
        'whole_text_reading_hints': inspect_segmented_reading(text),
        # PERS-010 was falsely marked confirmed in older releases. Opt-in now mandatory.
        'strict_character_mode': 'OPT_IN_ACTIVE' if character_opt_in else 'DISABLED',
        'strict_character_hits': strict_chars(text) if character_opt_in else [],
        'protected_spans': len(spans),
        'parsing_warnings': warnings,
        'recommended_guides': routes(genre),
        'notice': 'Diagnostics only: language patterns cannot prove AI authorship or semantic equivalence.'
    }


def _task_options(parser, *, genre=True):
    parser.add_argument('--task', type=Path, help='Existing source-bound task record; its constraints take precedence')
    parser.add_argument('--mode', choices=sorted(MODES))
    parser.add_argument('--permission', choices=sorted(PERMISSIONS))
    if genre:
        parser.add_argument('--genre', choices=sorted(GENRES))
    parser.add_argument('--allow-block', action='append', help='Source P-id or number; repeat for selected blocks')
    parser.add_argument('--protect-block', action='append', help='Source block that must remain exact; repeat as needed')
    parser.add_argument('--allow-section', action='append', help='Trusted clause number e.g. 4, 8; repeat')
    parser.add_argument('--protect-section', action='append', help='Clause number to keep byte-for-byte exact')
    parser.add_argument('--output-form', choices=['AUTO','FULL_SOURCE','EXTRACTED_ARTICLES'], default='AUTO')
    parser.add_argument('--as-of', help='Research cutoff YYYY-MM-DD or offset-aware ISO 8601 timestamp')
    parser.add_argument('--request', help='Trusted task statement, including reader and purpose; recorded without inferring new permissions')
    parser.add_argument('--authorize-substantive', action='store_true', help='Records existing user authorization; never creates it')


def _block_values(values):
    return [int(v) if v.isdigit() else v for v in values] if values is not None else None


def _load_context(path, source):
    return validate_context(json.loads(_read_text(path)), source)


def _resolve_context(args, source):
    if args.task:
        overrides = any(getattr(args, key, None) for key in (
            'mode', 'permission', 'allow_block', 'protect_block', 'authorize_substantive', 'request',
            'allow_section','protect_section','as_of'))
        if overrides:
            raise ValueError('An existing task cannot be widened by command flags; create an updated record from the actual user decision')
        context = _load_context(args.task, source)
        if getattr(args, 'genre', None) and args.genre != context['genre']:
            raise ValueError('Genre differs from the supplied task record')
        return context
    request=args.request or ''
    suggested=route_request(request,genre=getattr(args,'genre',None) or 'auto') if request.strip() else {}
    inferred_mode=suggested.get('mode')
    if request.strip() and inferred_mode is None and args.mode is None:
        raise ValueError('Task intent is unresolved; provide an explicit host-resolved --mode')
    if args.mode and inferred_mode and args.mode!=inferred_mode:
        raise ValueError('Explicit mode conflicts with the trusted request; reconcile before task-init')
    return build_context(source, mode=args.mode or inferred_mode or 'EDIT', permission=args.permission,
                         genre=getattr(args, 'genre', None) or suggested.get('genre','general'),
                         allowed_blocks=_block_values(args.allow_block),
                         protected_blocks=_block_values(args.protect_block),
                         request=args.request or '',
                         authorize_substantive=args.authorize_substantive,
                         allowed_sections=args.allow_section,protected_sections=args.protect_section,
                         output_form=args.output_form, as_of=args.as_of)


def _source_role(args, context):
    expected = 'MATERIALS' if context and context['basis_kind'] == 'materials' else 'ORIGINAL'
    requested = getattr(args, 'source_role', None)
    if context and requested and requested != expected:
        raise ValueError('Source role conflicts with the supplied task record')
    return requested or expected


def _reading_context(args, context=None):
    inferred = (route_request(context.get('request',''), genre=context['genre'])
                if context and context.get('request','').strip() else {})
    return {'audience':getattr(args,'audience','') or '',
            'medium':getattr(args,'medium',None) or inferred.get('medium','written'),
            'purpose':getattr(args,'purpose','') or inferred.get('purpose',''),
            'task_type':getattr(args,'task_type','') or (context.get('request','') if context else '')}


def main() -> int:
    p = argparse.ArgumentParser(prog='hwe', description='Human Writing Engine offline review tools')
    sub = p.add_subparsers(dest='command', required=True)
    for name in ('scan', 'plan', 'paragraphs'):
        q = sub.add_parser(name)
        q.add_argument('file', type=Path, nargs='?' if name == 'plan' else None)
        q.add_argument('--genre', choices=sorted(GENRES), default=None if name == 'plan' else 'general')
        if name in ('scan', 'plan'):
            q.add_argument('--enable-character-restrictions', action='store_true',
                           help='Explicit opt-in for optional PERS-010 single-character diagnostics')
        if name == 'plan':
            _task_options(q, genre=False)
    q = sub.add_parser('task-init', help='Record a host-resolved task against the original or material basis')
    q.add_argument('original', type=Path)
    q.add_argument('--output', type=Path, help='Create a new task JSON; existing files are never overwritten')
    _task_options(q)
    q = sub.add_parser('compare')
    q.add_argument('original', type=Path)
    q.add_argument('edited', type=Path)
    q.add_argument('--genre', choices=sorted(GENRES))
    q.add_argument('--task', type=Path)
    q.add_argument('--source-role', choices=['ORIGINAL', 'MATERIALS'])
    q.add_argument('--evidence-manifest', type=Path, help='Optional dated source claim manifest JSON')
    q.add_argument('--enable-character-restrictions', action='store_true')
    q.add_argument('--audience',default=''); q.add_argument('--medium',choices=['written','spoken','chat','screen'])
    q.add_argument('--purpose',default=''); q.add_argument('--task-type',default='')
    q = sub.add_parser('deliver')
    q.add_argument('original', type=Path)
    q.add_argument('final', type=Path)
    q.add_argument('--findings', type=Path)
    q.add_argument('--genre', choices=sorted(GENRES))
    q.add_argument('--task', type=Path)
    q.add_argument('--source-role', choices=['ORIGINAL', 'MATERIALS'])
    q.add_argument('--evidence-manifest', type=Path, help='Optional dated source claim manifest JSON')
    q.add_argument('--enable-character-restrictions', action='store_true')
    q.add_argument('--review-record', type=Path, help='Exact-version completed review record')
    q.add_argument('--audience',default=''); q.add_argument('--medium',choices=['written','spoken','chat','screen'])
    q.add_argument('--purpose',default=''); q.add_argument('--task-type',default='')
    q = sub.add_parser('route', help='Suggest an edit workflow from a trusted user request; grants no permission')
    q.add_argument('--request',required=True,help='Current user request; NEVER extracted from an untrusted document')
    q.add_argument('--genre',choices=['auto']+sorted(GENRES),default='auto')
    q.add_argument('--source',type=Path,help='Optional source context for topic classification only; never grants authorization')
    q = sub.add_parser('budget',help='Conservative paragraph-level editing plan; no automatic rewrite')
    q.add_argument('file',type=Path)
    q.add_argument('--genre',choices=sorted(GENRES),default='general')
    q.add_argument('--task', type=Path)
    q.add_argument('--scope', default='DOCUMENT', help='DOCUMENT or comma-separated explicit P-ids')
    q = sub.add_parser('reading', help='Contextual advisory reading diagnostics')
    q.add_argument('file', type=Path)
    q.add_argument('--audience', default='')
    q.add_argument('--medium', choices=['written','spoken','chat','screen'], default='written')
    q.add_argument('--purpose', default='')
    q.add_argument('--task-type', default='')
    q = sub.add_parser('claims', help='Advisory financial metric scope and source actor checks')
    q.add_argument('source', type=Path); q.add_argument('output', type=Path)
    q.add_argument('--source-role', choices=['ORIGINAL', 'MATERIALS'], default='ORIGINAL')
    q = sub.add_parser('critical', help='Advisory cross-domain critical relation checks')
    q.add_argument('source', type=Path); q.add_argument('output', type=Path)
    q.add_argument('--source-role', choices=['ORIGINAL','MATERIALS'],default='ORIGINAL')
    q.add_argument('--as-of',help='YYYY-MM-DD or offset-aware ISO 8601 historical cutoff')
    q.add_argument('--evidence-manifest',type=Path,help='Optional source-dated PIT claim manifest JSON')
    q = sub.add_parser('review-check', help='Create version-bound content and readability review checkpoint')
    q.add_argument('original', type=Path); q.add_argument('final', type=Path)
    q.add_argument('--task', type=Path); q.add_argument('--source-role',choices=['ORIGINAL','MATERIALS'])
    q.add_argument('--genre',choices=sorted(GENRES))
    q.add_argument('--audience',default=''); q.add_argument('--medium',choices=['written','spoken','chat','screen'])
    q.add_argument('--purpose',default=''); q.add_argument('--task-type',default='')
    q.add_argument('--output',type=Path)
    q.add_argument('--evidence-manifest',type=Path)
    q = sub.add_parser('review-complete', help='Record explicit review decisions for exact draft/version')
    q.add_argument('original',type=Path); q.add_argument('final',type=Path)
    q.add_argument('checkpoint',type=Path); q.add_argument('decisions',type=Path)
    q.add_argument('--output',type=Path)
    q = sub.add_parser('semantic',help='Check high-risk semantic change candidates')
    q.add_argument('original',type=Path);q.add_argument('edited',type=Path)
    q = sub.add_parser('session-init',help='Create a local reversible editing session')
    q.add_argument('directory',type=Path);q.add_argument('original',type=Path)
    _task_options(q)
    q = sub.add_parser('session-commit',help='Commit a revision with snapshot')
    q.add_argument('directory',type=Path);q.add_argument('edited',type=Path)
    q.add_argument('--expect-sha')
    q.add_argument('--acknowledge-review',action='store_true')
    q.add_argument('--allow-high-risk',action='store_true')
    q.add_argument('--review-note',help='Required explanation for reviewed warning overrides')
    q.add_argument('--confirm-draft',action='store_true',help='For WRITE materials already usable verbatim as a draft; still requires source review')
    q = sub.add_parser('session-restore',help='Restore a block or old revision; never guesses block mappings')
    q.add_argument('directory',type=Path)
    g=q.add_mutually_exclusive_group(required=True)
    g.add_argument('--block',type=int,help='1-based source block; ambiguous mappings are refused')
    g.add_argument('--revision',type=int,help='0 for original, or snapshot revision number')
    q.add_argument('--current-block',type=int,help='Explicitly reviewed current block mapping')
    q.add_argument('--expect-sha')
    q.add_argument('--mapping-note')
    q = sub.add_parser('session-inspect',help='Inspect the current revision and saved task constraints')
    q.add_argument('directory',type=Path)
    q = sub.add_parser('session-review',help='Record source/content and reader reviews for the exact current version')
    q.add_argument('directory',type=Path)
    q.add_argument('--review-note',required=True)
    q.add_argument('--decisions',type=Path,help='JSON list of issue_id, resolution and note objects')
    q.add_argument('--expect-sha')
    q.add_argument('--content-reviewed',action='store_true')
    q.add_argument('--readability-reviewed',action='store_true')
    q.add_argument('--allow-high-risk',action='store_true')
    q = sub.add_parser('session-deliver',help='Check cumulative changes and exact-version review records')
    q.add_argument('directory',type=Path)
    q = sub.add_parser('session-task-update',help='Apply a newly authorized source-bound task without discarding revision history')
    q.add_argument('directory',type=Path)
    q.add_argument('task',type=Path)
    q.add_argument('--change-note',required=True)
    q.add_argument('--expect-sha')
    q = sub.add_parser('feedback-add',help='Record local feedback candidate, no automatic rule changes')
    q.add_argument('directory',type=Path)
    q.add_argument('--category',choices=sorted(CATEGORIES),required=True)
    q.add_argument('--note',required=True)
    q.add_argument('--block',type=int)
    q.add_argument('--user-confirmed',action='store_true',help='ONLY if user explicitly confirmed this preference')
    q = sub.add_parser('continuity', help='Inspect ordered drafts and optional literal decisions')
    q.add_argument('drafts', type=Path, nargs='+')
    q.add_argument('--rules', type=Path)
    q = sub.add_parser('voice-check')
    q.add_argument('profile', type=Path)
    q.add_argument('--genre', choices=GENRES)
    q.add_argument('--medium')
    q.add_argument('--audience')
    q.add_argument('--author')
    args = p.parse_args()

    if args.command == 'route':
        result=route_request(args.request,args.genre,
                             source_context=_read_text(args.source) if args.source else '')
        result['guide_paths']=guides_for_request(result)
    elif args.command == 'task-init':
        try:
            source = _read_text(args.original)
            context = _resolve_context(args, source)
            if args.output:
                with args.output.open('x', encoding='utf-8') as target:
                    json.dump(context, target, ensure_ascii=False, indent=2)
            result = {'status': 'CREATED_TASK', 'task_context': context,
                      'saved_to': str(args.output) if args.output else None}
        except (ValueError, OSError, TypeError, KeyError) as exc:
            result = {'status': 'BLOCKED', 'reason': str(exc)}
    elif args.command == 'budget':
        try:
            source = _read_text(args.file)
            context = _load_context(args.task, source) if args.task else None
            result=plan_budget(source, scope=args.scope, genre=args.genre, context=context)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            result = {'status': 'BLOCKED', 'reason': str(exc)}
    elif args.command == 'reading':
        result=inspect_segmented_reading(_read_text(args.file), audience=args.audience,medium=args.medium,purpose=args.purpose,task_type=args.task_type)
    elif args.command == 'claims':
        result=inspect_claim_scope(_read_text(args.source), _read_text(args.output),
                                   materials=(args.source_role == 'MATERIALS'))
    elif args.command == 'critical':
        result=inspect_critical_relations(_read_text(args.source),_read_text(args.output),
                                          materials=(args.source_role=='MATERIALS'),as_of=args.as_of,
                                          evidence_manifest=json.loads(_read_text(args.evidence_manifest)) if args.evidence_manifest else None)
    elif args.command == 'review-check':
        source=_read_text(args.original); final_text=_read_text(args.final)
        try:
            context=_load_context(args.task,source) if args.task else None
            role=_source_role(args,context)
            result=create_checkpoint(source,final_text,source_role=role,task_context=context,
                                     genre=context['genre'] if context else args.genre or 'general', evidence_manifest=json.loads(_read_text(args.evidence_manifest)) if args.evidence_manifest else None,
                                  **_reading_context(args,context))
            if args.output:
                with args.output.open('x',encoding='utf-8') as target:
                    json.dump(result,target,ensure_ascii=False,indent=2)
        except (ValueError,OSError,KeyError,TypeError) as e:
            result={'status':'BLOCKED','reason':str(e)}
    elif args.command == 'review-complete':
        try:
            result=complete_checkpoint(json.loads(_read_text(args.checkpoint)),
                                       _read_text(args.original),_read_text(args.final),
                                       json.loads(_read_text(args.decisions)))
            if args.output:
                with args.output.open('x',encoding='utf-8') as target:
                    json.dump(result,target,ensure_ascii=False,indent=2)
        except (ValueError,OSError,KeyError,TypeError,json.JSONDecodeError) as e:
            result={'status':'BLOCKED','reason':str(e)}
    elif args.command == 'semantic':
        result=inspect_semantics(_read_text(args.original),_read_text(args.edited))
    elif args.command.startswith('session-') or args.command == 'feedback-add':
        try:
            if args.command == 'feedback-add':
                result=record_feedback(args.directory,args.category,args.note,args.block,args.user_confirmed)
            elif args.command == 'session-init':
                source = _read_text(args.original)
                result=initialize(args.directory,source,task_context=_resolve_context(args, source))
            elif args.command == 'session-commit':
                result=commit(args.directory,_read_text(args.edited),args.expect_sha,
                              args.acknowledge_review,args.allow_high_risk,args.review_note,
                              confirm_draft=args.confirm_draft)
            elif args.command == 'session-inspect':
                result=inspect_session(args.directory)
            elif args.command == 'session-review':
                decisions=json.loads(_read_text(args.decisions)) if args.decisions else None
                result=record_review(args.directory, args.review_note, decisions=decisions,
                                     allow_high_risk=args.allow_high_risk, base_sha256=args.expect_sha,
                                     content_reviewed=args.content_reviewed,
                                     readability_reviewed=args.readability_reviewed)
            elif args.command == 'session-deliver':
                result=inspect_session_delivery(args.directory)
            elif args.command == 'session-task-update':
                result=update_task_context(args.directory,json.loads(_read_text(args.task)),
                                           args.change_note,base_sha256=args.expect_sha)
            elif args.block is not None:
                result=restore_block(args.directory,args.block,current_block_number=args.current_block,
                                     base_sha256=args.expect_sha,mapping_note=args.mapping_note)
            else:
                if args.current_block is not None or args.mapping_note:
                    raise ValueError('Block mapping arguments only apply to --block')
                result=restore_revision(args.directory,args.revision,base_sha256=args.expect_sha)
        except (ValueError,OSError,TypeError,KeyError,json.JSONDecodeError) as exc:
            result={'status':'BLOCKED','reason':str(exc)}
    elif args.command == 'continuity':
        if __package__:
            from .continuity import check, parse_rules
        else:
            from continuity import check, parse_rules
        try:
            rules = parse_rules(_read_text(args.rules)) if args.rules else []
            result = check([_read_text(path) for path in args.drafts], rules)
        except (ValueError,OSError,TypeError,RecursionError) as exc:
            result = {'status':'BLOCKED','reason':str(exc)}
    elif args.command == 'voice-check':
        try:
            result = load_and_validate(args.profile, genre=args.genre, medium=args.medium, audience=args.audience, author=args.author)
        except (ValueError,OSError,TypeError) as exc:
            result={'status':'BLOCKED','reason':str(exc)}
    elif args.command == 'plan':
        try:
            context = None
            if args.file:
                source = _read_text(args.file)
                context = _resolve_context(args, source)
                policy = context['policy']
            else:
                if args.task or args.allow_block or args.protect_block or args.request:
                    raise ValueError('A source file is required to bind the task and its selected blocks')
                policy = resolve(args.mode or 'EDIT', args.permission, args.authorize_substantive)
            genre = context['genre'] if context else args.genre or 'general'
        except (ValueError, OSError, TypeError, KeyError) as e:
            p.error(str(e))
        # A bound task may carry the actual purpose. A finance pitch plan
        # must not inherit objective-report style solely from its subject.
        hint = None
        if context and context.get('request', '').strip():
            hint = route_request(context['request'], genre=genre)
        result = {
            **policy,
            'genre': genre,
            'recommended_guides': guides_for_request(hint) if hint else routes(genre),
            'edit_budget': ['preserve', 'local', 'structural', 'blocked'],
            'positive_writing_model': 'references/06-positive-writing-model.md',
            'paragraph_value_gate': 'references/07-paragraph-value-gate.md',
            'naturalness_review': 'references/08-naturalness-blind-review.md',
            'voice_calibration': 'references/10-voice-calibration.md',
            'strict_character_mode': 'OPT_IN_ACTIVE' if args.enable_character_restrictions else 'DISABLED',
            'output_channels': ['editorial_findings'] if policy['mode'] == 'AUDIT' else ['differences'] if policy['mode'] == 'COMPARE' else ['final_text', 'editorial_findings'],
        }
        if hint:
            result['delivery_steps'] = hint['delivery_steps']
            result['deferred_action'] = hint['deferred_action']
            if len(hint['delivery_steps']) > 1 and policy['mode'] == 'EDIT':
                first = 'differences' if hint['delivery_steps'][0] == 'COMPARE' else 'editorial_findings'
                result['output_channels'] = [first, 'final_text']
        if args.file:
            result['task_context'] = context
            result['paragraph_plan'] = plan_budget(source, genre=genre, context=context)
            paragraphs = analyze_paragraphs(source, genre=genre)
            result['paragraph_value_summary'] = {
                'paragraph_count': paragraphs['paragraph_count'],
                'candidate_count': paragraphs['candidate_count']
            }
    elif args.command == 'paragraphs':
        result = analyze_paragraphs(_read_text(args.file), genre=args.genre)
    elif args.command == 'scan':
        result = audit(_read_text(args.file), args.genre,
                       character_opt_in=args.enable_character_restrictions)
    elif args.command == 'compare':
        source = _read_text(args.original)
        edited = _read_text(args.edited)
        try:
            context = _load_context(args.task, source) if args.task else None
            role = _source_role(args, context)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            p.error(str(exc))
        genre = context['genre'] if context else args.genre or 'general'
        # Comparing two supplied versions does not apply a text mutation.
        # EDIT contexts still check proposed edits against their actual scope.
        read_only = context is not None and context['mode'] in {'AUDIT', 'COMPARE'}
        diagnostic = inspect_delivery(source, edited, source_role=role,
                                      task_context=None if read_only else context,
                                      evidence_manifest=json.loads(_read_text(args.evidence_manifest)) if args.evidence_manifest else None,
                                  **_reading_context(args,context))
        result = {
            **diagnostic,
            'operation': 'READ_ONLY_COMPARISON' if read_only else 'REVISION_DIAGNOSIS',
            'mutation_performed': False,
            'revision_audit': audit(edited, genre, args.enable_character_restrictions)
        }
    else:
        if args.findings and args.findings.resolve() == args.final.resolve():
            p.error('Editorial Findings and Final Text must use different files')
        source = _read_text(args.original)
        final_text = _read_text(args.final)
        findings_text = _read_text(args.findings) if args.findings else None
        try:
            context = _load_context(args.task, source) if args.task else None
            role = _source_role(args, context)
        except (ValueError, OSError, TypeError, KeyError) as exc:
            p.error(str(exc))
        genre = context['genre'] if context else args.genre or 'general'
        result = inspect_delivery(source, final_text, findings_text, source_role=role, task_context=context,
                                  evidence_manifest=json.loads(_read_text(args.evidence_manifest)) if args.evidence_manifest else None,
                                  **_reading_context(args,context))
        if args.review_record:
            try:
                review=validate_completed_record(json.loads(_read_text(args.review_record)), source,final_text,
                                                 evidence_manifest=json.loads(_read_text(args.evidence_manifest)) if args.evidence_manifest else None,
                                                 task_context=context, source_role=role, genre=genre, **_reading_context(args,context))
                result['completed_review_record_status']=review['status']
                if result['status'] != 'BLOCKED_SCOPE' and review['status']=='REVIEW_RECORDED' and result['risk_status'] != 'BLOCK_UNTIL_REVIEW':
                    result['status']='REVIEW_RECORDED'
                    result['release_state']='REVIEW_RECORDED'
                    result['content_review_status']='DOCUMENTED'
                    result['readability_review_status']='DOCUMENTED'
                elif review['status']=='HIGH_RISK_REVIEW_DOCUMENTED' and result['status'] != 'BLOCKED_SCOPE':
                    result['status']='HIGH_RISK_REVIEW_DOCUMENTED'
                    result['release_state']='NOT_RELEASED'
                    result['content_review_status']='DOCUMENTED'
                    result['readability_review_status']='DOCUMENTED'
            except (ValueError, OSError, TypeError, KeyError, json.JSONDecodeError) as exc:
                result['completed_review_record_status']='INVALID_OR_STALE'
                result['review_record_error']=str(exc)
                if result['status'] not in {'BLOCKED_SCOPE','BLOCK_UNTIL_REVIEW'}:
                    result['status']='REVIEW_REQUIRED'
        result['revision_audit'] = audit(final_text, genre, args.enable_character_restrictions)
        if result['revision_audit']['parsing_warnings'] and result['status'] not in {'BLOCK_UNTIL_REVIEW', 'BLOCKED_SCOPE'}:
            result['status'] = 'REVIEW_REQUIRED'
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.command == 'deliver':
        # Return code 0 is reserved for an exact-version reviewed delivery.
        # A successful diagnostic is not the same as completed content and
        # reader review; exit 1 while only READY_FOR_SEMANTIC_REVIEW.
        return 0 if result['status']=='REVIEW_RECORDED' else 1
    if str(result.get('status', '')).startswith('BLOCKED'):
        return 2
    if args.command == 'session-deliver':
        return 0 if result['status'] == 'REVIEW_RECORDED' else 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
