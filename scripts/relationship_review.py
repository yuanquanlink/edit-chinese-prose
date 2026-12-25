"""Bounded review hints for changed *bindings* in otherwise similar prose.

Input is already masked. No external segmentation service, inferred identity,
or automatic correction. Cancelling unchanged clauses is deliberately lossy.
"""
from collections import Counter, defaultdict, deque
import re
import unicodedata

_SPLIT = re.compile(r'[。！？!?；;\r\n]+|，|(?<!\d),|,(?!\d)')
_WORD = re.compile(r'\d+(?:[.,]\d+)*%?|[A-Za-z]+|[^\s]')
_ROLE = re.compile(
    r'向|给|替|代为|委托|被|由|归|借|还款|交接|转[交让账发]|授权|付款|'
    r'收[取到款]|发给|负责|协助|支持|管理|审核|批准|签[收字]|通知|接替|推荐|'
    r'持有|控股|收购|投资|增持|减持|担保|补贴|资助|承担|追偿|欠|归还|返还|借用|收回|委派|任命|接收|采访|录用|选择|转入|转出|转移|上报|转达|告知|访问|邀请|带领|指导|接送|请求|支付|赔偿|补偿|救助|帮助|捐赠')
_BOUND = re.compile(
    r'\d|[周期拜][一二三四五六日天]|早班|晚班|今天|明天|上午|下午|'
    r'必须|只|仅|都|均|才|须|要|可|不|没|未|禁止|限|除外|分别|依次|先|再|后|:|说|表示|指出')
_PEERS = re.compile(r'([^和与及、]+)[和与及、]([^和与及、]+?)((?:各|均|都).+)')
_RESULT = re.compile(r'(审核|审批|核对|复核|复测|检查|检验|校验|验证|验收|审查|评审|检测|测试|考核|复查|签收)(通过|合格|无误|成功|确认|达标)?(?:之)?后')
_PERIOD = re.compile(r'(每(?:个)?(?:季度|学期|星期|财年|年|月|周|季|日))(初|末|底|首|尾)?')
_TIME = re.compile(
    r'(?:上|下|本|这)?(?:周|星期|礼拜)[一二三四五六日天]|(?:上|下|本|这)(?:周|月|季度)|'
    r'(?:昨|今|明|后|前)天|(?:去|今|明|后|前)年|上午|下午|晚上|早上|中午|'
    r'\d{1,2}月\d{1,2}[号日]|\d{1,2}点(?:半|\d{1,2}分)?')
_WAIT = re.compile(
    r'(?:^|[，,；;。！？\n])\s*((?:等到?|待|须经|经)[\u3400-\u9fffA-Za-z]{0,10}?'
    r'(确认|核准|批准|同意|审批|签字|授权|签收|核实|验收|审核通过|复核通过)(?:之)?后)')


def _clauses(text):
    for i, part in enumerate(_SPLIT.split(text)):
        if not part.strip() or len(part) > 160:
            continue
        x = re.sub(r'\s+', '', unicodedata.normalize('NFKC', part))
        if x and re.search(r'[\u3400-\u9fff]', x):
            yield i, x, part.strip()


def _unmatched(items, others):
    rest = Counter(x for _, x, _ in others)
    for row in items:
        if rest[row[1]]:
            rest[row[1]] -= 1
        else:
            yield row


def _signature(rows):
    return tuple(sorted(_WORD.findall(''.join(r[1] for r in rows))))


def _time_moved(x, y):
    """Moving a single temporal adjunct between subject and sentence start."""
    first = _TIME.match(x)
    if not first or len(_TIME.findall(x)) != 1:
        return False
    i = y.find(first.group())
    if not 0 < i <= 10 or _ROLE.search(y[:i]) or re.search(r'不|没|未|仅|只|:|才',y[:i]):
        return False
    return y[:i] + y[i+len(first.group()):] == x[first.end():]


def _hint(a, b):
    x, y = a[0][1], b[0][1]
    if len(a) == 1:
        if x == y or _time_moved(x,y) or _time_moved(y,x):
            return
        u, v = _PEERS.fullmatch(x), _PEERS.fullmatch(y)
        if u and v and u.groups() == (v[2],v[1],v[3]) and '分别' not in x:
            return
        # Two distinct sides of the same predicate exchanged positions.
        for match in _ROLE.finditer(x):
            left, right = x[:match.start()], x[match.end():]
            if left and right and y.startswith(right[:2]) and left in y[1:]:
                return '重新确认动作的发出者、接收者和方向。'
        if '分别' in x or '依次' in x:
            return '核对同句中各项和各自的数量、顺序。'
        if (_ROLE.search(x) or _BOUND.search(x)) and x[:1] == y[:1]:
            # The common prefix may include a date or a shared family name.
            p = next((i for i,(s,t) in enumerate(zip(x,y)) if s != t),0)
            x, y = x[p:], y[p:]
        if _ROLE.search(x) and _ROLE.search(y):
            return '同一句里词序变了，核对谁对谁做了什么。'
        if len(re.findall(r'\d+(?:\.\d+)?',x)) >= 2:
            return '核对同句中各项和各自的数量、顺序。'
        if re.search(r'不|未|没|仅|只|先|再|才|被|:',x):
            return '核对分句中的归属、次序或限定范围。'
        return
    body = ''.join(r[1] for r in a)
    if re.search(r'^[^:]{1,10}:',x):
        return '将每段发言或字段值与原来的标签逐一配对。'
    if re.search(r'先.+(?:再|然后|接着|后)',body):
        return '按照原稿和改稿分别执行，核对先后次序。'
    if _ROLE.search(body) or _BOUND.search(body):
        return '分句里的要素仍在，核对每个人或项目对应的动作、数值、时段与条件。'


def _permutations(a, b):
    # Match only small windows next to each other in their respective texts.
    # No quadratic all-pairs search and no whole-document bag of characters.
    used_a, used_b = set(), set()
    for size in (1, 2, 3, 4):
        if len(a) == len(used_a) or len(b) == len(used_b):
            break
        def windows(seq, used):
            for i in range(len(seq)-size+1):
                chunk = seq[i:i+size]
                if chunk[-1][0]-chunk[0][0] > size or any(r[0] in used for r in chunk):
                    continue
                yield chunk
        index = defaultdict(deque)
        for rows in windows(b, used_b):
            index[_signature(rows)].append(rows)
        for rows in windows(a, used_a):
            options = index.get(_signature(rows))
            while options:
                other = options.popleft()
                if any(r[0] in used_b for r in other):
                    continue
                note = _hint(rows, other)
                if note:
                    used_a.update(r[0] for r in rows)
                    used_b.update(r[0] for r in other)
                    yield 'RELATION_REASSIGNMENT','MEDIUM','，'.join(r[2] for r in rows),'，'.join(r[2] for r in other),note
                break


def _alternatives(s):
    # Only direct syntactic contrasts. Verify both the language and context.
    for match in _RESULT.finditer(s):
        if match[2]:
            yield (s[:match.start(2)] + s[match.end(2):], 'RESULT', '核对后续步骤是否还要求达到指定的检查结果。')
    for match in _PERIOD.finditer(s):
        if match[2]:
            yield (s[:match.start(2)] + s[match.end(2):], 'PERIOD', '核对期初、期末等时间点有没有变化。')
    for m in re.finditer(r'([\u3400-\u9fff]{1,6})(只|仅)(?!有)(.+)',s):
        if not m[1].startswith(('仅','只')):
            yield (s[:m.start()]+m[2]+'有'+m[1]+m[3], 'FOCUS', '限定的是做这件事的人，还是他所做的事？')
    # Allow the reverse paraphrase when the lender really becomes the subject.
    for m in re.finditer(r'([^向从给借:]{1,8})[向从]([^借]{1,8})借(?:了|入)?(.+)',s):
        for particle in ('','了'):
            yield s[:m.start()]+m[1]+'借给'+m[2]+particle+m[3], 'DIRECTION','借入和借出换了表达，核对双方的身份。'


def relation_changes(before, after):
    for m in _WAIT.finditer(before):
        if m[2] not in after and after.strip():
            yield ('RELATION_WAIT','MEDIUM',m[1],after[max(0, m.start()-40):m.end()+48] or after[:80],
                   '核对原来必须等到的条件是否仍在，留意后文是否提前执行。')
            break
    left, right = list(_clauses(before)), list(_clauses(after))
    a, b = list(_unmatched(left,right)), list(_unmatched(right,left))
    if not a or not b:
        return
    seen = set()
    for src,dst,reverse in ((a,b,False),(b,a,True)):
        target = {r[1]:r[2] for r in dst}
        for _, x, orig in src:
            for variant, code, why in _alternatives(x):
                if variant in target and code not in seen:
                    seen.add(code)
                    one,two = orig,target[variant]
                    if reverse:
                        one,two = two,one
                    yield 'RELATION_'+code,'MEDIUM',one,two,why
    yield from _permutations(a,b)
