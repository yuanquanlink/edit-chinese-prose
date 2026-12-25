"""Narrow, non-authorizing change hints for edited Chinese. No text is rewritten."""
from collections import Counter
import json, re

# Order is relevant for anonymous printf fields and subtitle cues, but named
# variables can move with natural word order. Keep their full spellings.
_LITERALS = {
    'PLACEHOLDER':r'\{\{[\w.: -]{1,90}\}\}|\$\{[\w.:-]{1,90}\}|(?<!\{)\{[\w.:-]{1,90}\}(?!\})|%\([\w.]+\)[sdf]|%\d+\$[sdf]',
    'PRINTF_ORDER':r'(?<!%)%(?:[-+0 ]?\d{0,4}(?:\.\d{1,4})?)?[sdiuf]',
    'EMAIL':r'[A-Za-z0-9_+.-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}',
    'URL':r'https?://[a-zA-Z0-9_~%/+?=@#!:&.*$,;()\[\]\x27{}-]+',
    'MATH':r'\$\$[^$]{1,1200}\$\$|(?<![\\$])\$(?![\s$])[^$\r\n]{1,240}(?<!\s)\$(?!\$)|\\\([^\n]{1,300}?\\\)',
    'SUBTITLE_CUE':r'\b(?:\d\d:)?\d\d:\d\d[,.]\d\d\d\s*-->\s*(?:\d\d:)?\d\d:\d\d[,.]\d\d\d',
    'ESCAPE':r'\\[nrt]',
}
_LITERAL_RX={k:re.compile(v) for k,v in _LITERALS.items()}
# These are editorial leads. Compare short forms in both directions. A
# change of speech act, order of events or quantifier merits checking.
_RELATIONS = [
 ('COMPLETION',r'尚未|还没|未曾|未(?=发出|完成|开始|受理|到账|送达|寄出|提交|付款|签收|交付|确认|发货|开通|支付|生效|批准|通过|上线|收到)',r'已(?:经)?(?:发出|完成|开始|受理|到账|送达|寄出|提交|付款|签收|交付|确认|发货|开通|支付|生效|批准|通过|上线|收到)','动作是否已经完成'),
 ('PRICE',r'加价购|换购|加购价|另(?:付|收|加)|自费|补差价|加付',r'免费(?:送|领|获|赠)|赠送|获赠|白送|免收|无需另付|不加价|(?:^|[，,。]|即|就|便|再|可)送(?!(?:达|货|出|给|到|至|往|件))','额外支付与赠送'),
 ('FULFILLMENT',r'取件|来取|揽收|揽件|收件上门|上门收件|发货|寄出|已发出|已出库',r'送达|已收到货|到货|送到|签收|已交付|退回(?:商家|卖家|仓库)','揽收、寄出和实际送达'),
 ('RECEIPT',r'确认收[到悉]|确认[^，。\n]{0,14}收[到悉]|已收悉|已收到|回执|确认签收',r'通知所有|发给|群发|发出|发完|发至|转发给|已发送','已发送和已确认收悉'),
 ('INTENTION',r'再(?:来)?(?:说|聊|谈|商量|考虑|研究|讨论)|有机会再|考虑中|还在想|先看看',r'约好|说好|谈妥|商定|约定|答应|已经决定|决定了|说定|就这么定','暂缓决定与作出约定'),
 ('CHOICE',r'任选|任一(?:个|项|种|份|张)|[二三四五两]选一|任意一|其中之一|择一|或(?:者|提供|出示|提交|交|报|带|使用|选择|持)',r'同时(?:出示|持|提供|交|提交|带|报|满足)|并(?:且)?(?:出示|报|交|提供|提交|携带|带上)|还(?:应|需|须|得|要)|[两二三]项(?:都|均)|缺一不可','满足任一项或同时满足各项'),
 ('DIRECTION',r'回程|返程|去程|单向|单程|上行|下行|返向|反向|另一个方向',r'双向|往返|两个方向(?:都|均)|来回(?:都|均)|上下行(?:均|都)','单向、双向和反向例外'),
 ('ASSIGNMENT',r'由[\u4e00-\u9fff]{1,6}来|负责|接手|已承接|答应了',r'愿意|有意|想试|考虑一下|希望能','已分工和个人意愿'),
 ('NEGATION',r'不可(?:以)?|不能|不允许|不支持|不得|禁止|严禁|无需|不必',r'(?<!不)(?:可以|允许|支持|需要|必须|务必)', '允许、禁止和义务'),
 ('COMMITMENT',r'尽量|争取|力争|试试看|试着|看看能否',r'保证|确保|一定|肯定|承诺|务必','努力程度与承诺'),
 ('DECISION',r'提议|建议|拟议|意向|讨论中|提案|待商议',r'决定|敲定|确定|定于|通过决议|已同意|将于','意见与已定安排'),
 ('ROLE',r'参与|协助|配合|帮忙|共同负责|团队完成',r'独立|主导|牵头|全权|带领|一手|独自','个人贡献与职责'),
 ('ELIGIBILITY',r'仅限|只限|限于|仅对|只对|限[本持]|仅(?=周|星期|会员|学生|工作日)',r'优先|也可|均可|不限|均能|都可|也开放','资格或开放范围'),
 ('LIMIT',r'最多|至多|不超过|最高|上限|不得超过',r'最少|至少|不少于|不低于|下限|起步','数量的上下限'),
 ('OBLIGATION',r'选做|可选|自愿|非必填|非必选|非强制|不强制|可自行决定',r'必做|必选|必须|必填|务必|均须|一律要求','选做、选填与强制要求'),
 ('REFUND',r'退款申请|申请退款|发起退款|已受理退款|退款已受理|退款中|退款处理中|已提交退款',r'退款成功|已退款|退款已到账|已到账|退款完成|已退回','受理与实际退款进度'),
 ('ENTITLEMENT',r'可申请|可以申请|需申请|提出申请|提交申请|申请后|须申请',r'自动|直接享受|无需申请|即享|一定可以','申请资格与已获得的权利'),
 ('ACCESS',r'不可退|不能退|不予退|禁止退|不支持退|不得退',r'(?<![不无])可退|允许退|(?<!不)支持退|(?<!不)能退','是否允许退还'),
 ('ORDER',r'须经[^，。；\n]{0,16}后|需先[^，。；\n]{0,16}再|通过后方可|批准后才能',r'先[^，。；\n]{0,12}再申请|无需批准|不必等|可以先|先行办理','前置条件与动作顺序'),
 ('EVIDENCE',r'听说|据说|网传|未经证实|尚未证实|传闻|有消息称',r'已证实|正式确认|官宣|已经确定|已确认','消息来源与确认状态'),
 ('RESEARCH',r'相关性|存在相关|呈相关|相关关系|存在关联|相关联',r'导致|造成|引起|产生了影响|是其原因','相关与因果'),
 ('SCOPE',r'尚未全部|并未全部|未全部|并非所有|不是所有|不全是',r'全部未|全都未|都没有|一律未|一个也没|全部没有','部分否定与全部否定'),
]
_PAIRS=[(code,re.compile(a),re.compile(b),label) for code,a,b,label in _RELATIONS]
_CONDITIONS=[
 ('QUALIFIER',re.compile(r'仅限|只限|仅(?=周|星期|会员|学生|工作日)|限于|仅对|只对'), '适用范围'),
 ('PRECONDITION',re.compile(r'(?:尚待审批|尚待批准|待审批|待批准)|(?:若|如果|如能|如已|待|只有|仅当|仅在)(?:[^，。！？\n]{0,8})(?:获批|通过|同意|批准|确认|审核|完成|达标)|经批准后|批准后方可|需经同意|前提是|除非'), '生效前提'),
 ('TIME_LIMIT',re.compile(r'最早|最晚|至迟|不早于|不晚于|最快|暂定|初定|暂拟|暂不确定'),'时间限制或暂定状态'),
 ('EXCEPTION',re.compile(r'除外|例外|另有规定|仅此一次|节假日除外|不含|不包括|不适用于|另行通知'),'例外条款'),
 ('LIMIT_WORD',re.compile(r'最多|至多|上限|下限|不超过|至少|最少|不低于|不少于|不得超过|不多于|少于|超过'),'数量限定'),
 ('FREQUENCY',re.compile(r'每人|每户|每晚|每单|每日|每天|每周|每学期|每次|每月|每年|每位'),'频次或分母'),
]
_DIGIT=r'(?:\d+(?:\.\d+)?|[一二三四五六七八九十百零两]{1,7})'
_UNITS=re.compile(r'('+_DIGIT+r')\s*(?:个)?(工作日|自然日|天|小时|分钟|秒钟|毫秒|周|个月|学期|次|名|份|张|项|MB|GB|TB|KB|MiB|GiB|Mbps|Gbps|mm|cm|km|mL|mAh|kW|kWh|kg)(?![A-Za-z])')
_APPROX=re.compile(r'(?<![预签解合履违如相制公契])约\s*('+_DIGIT+r')')
_WHEN=re.compile(r'(?:星期|周|礼拜)[一二三四五六日天]|(?:凌晨|上午|中午|下午|傍晚|晚上|晚间|早上|清晨|晚|早)'+_DIGIT+r'(?:点|时)|(?:今|明|后|昨|前)天|(?:今|明|昨|后)晚')
_CUTOFF=re.compile(r'((?:星期|周|礼拜)[一二三四五六日天]|'+_DIGIT+r'(?:点|时|日|号|分钟|小时))\s*(之?前|之?后|以内|内)')
_SPEECH=re.compile(r'(?<![\\A-Za-z0-9])"([^"\n]{1,320})"(?!\s*:)|『([^』\n]{1,320})』')

# Do not attempt general named-entity resolution. Preserve role order for
# short message chains; unresolved pronouns still need a contextual reading.
_RECEIVER=re.compile(r'(?:转发|发|转|寄|交|传|送|递|还|退|提交|邮寄|转交|发送)给\s*(我们|你们|他们|她们|[我你您他她]|[小老][\u4e00-\u9fff]|[\u4e00-\u9fff](?:老师|同学|经理|主任|师傅|先生|女士)|本人|家长|学生|老师|班主任|客服|客户|前台|买家|卖家|商家)')
_SPEAKER=re.compile(r'^[ \t]*(?:[-*] )?([\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9·]{0,7})[ \t]*[:：][ \t]*(?=\S)',re.M)
_STORE=re.compile(r'保存|保留|留存|仍在|还在|仍然在|仍然存在|保管|清空|删除|销毁|抹去')
_NEGATIVE=re.compile(r'(?:并非|不再|不|不会|未|没有|没|无需|不可|不能|禁止)(?:被|会|自动|彻底|永久|同步|一并|一起|继续|再|直接|全部|被系统){0,3}$')

def _storage(text):
    # "不删除" and "保留" are consistent here. Do not infer a state
    # if several objects with opposite outcomes occur together.
    for m in _STORE.finditer(text):
        keeps=m.group() not in {'清空','删除','销毁','抹去'}
        if _NEGATIVE.search(text[max(0,m.start()-15):m.start()]):keeps=not keeps
        yield keeps,m.group()

def _roles(before,after,raw_a,raw_b):
    x,y=_RECEIVER.findall(before),_RECEIVER.findall(after)
    if x and y and x!=y:
        yield 'GENERAL_RECIPIENT','MEDIUM',str(x[:6]),str(y[:6]),'核对收件人，另读前文判断动作由谁完成。'
    x,y=_SPEAKER.findall(raw_a),_SPEAKER.findall(raw_b)
    if len(x)>=2 and len(set(x))>=2 and x!=y:
        yield 'GENERAL_LABELS','MEDIUM',str(x[:6]),str(y[:6]),'检查分行的说话人、轮次或栏目标签是否与原文对应。'
    a,b=dict(_storage(before)),dict(_storage(after))
    if len(a)==len(b)==1 and a.keys()!=b.keys():
        yield 'GENERAL_RETENTION','MEDIUM',next(iter(a.values())),next(iter(b.values())),'对照保留和删除的对象、位置及实际后果。'

def _tokens(s):
    for name,pat in _LITERAL_RX.items():
        values=pat.findall(s)
        if name=='URL': values=[v.rstrip('.,;!') for v in values]
        if name=='SUBTITLE_CUE':values=[v.replace(' ','') for v in values]
        yield name,values if name in ('PRINTF_ORDER','SUBTITLE_CUE') else sorted(values)

def _json_shape(text):
    if not text.lstrip().startswith(('{','[')):return None
    try:
        def unique(pairs):
            if len(dict(pairs))!=len(pairs): raise ValueError('duplicate key')
            return dict(pairs)
        obj=json.loads(text,object_pairs_hook=unique)
        def shape(x,key=""):
            if isinstance(x,dict):return {k:shape(v,k) for k,v in x.items()}
            if isinstance(x,list):return [shape(v) for v in x]
            if isinstance(x,str):
                if re.fullmatch(r'(?:id|key|code|status|type|url|href|link|path|route|sku|[a-z0-9]+_(?:id|url|code))',key,re.I):
                    return ('identifier',x)
                return ('text',list(_tokens(x)),x.count('\\n'),x.count('\\t'))
            return (type(x).__name__,str(x))
        return shape(obj)
    except (ValueError,RecursionError):return None

def changes(before,after,raw_a,raw_b,*,approval_alert=False):
    """Return code, severity, before, after, reason. Editing only, not new drafts."""
    if raw_a==raw_b:return
    a,b=_json_shape(raw_a),_json_shape(raw_b)
    if a is not None and a!=b:
        yield 'JSON_STRUCTURE','HIGH','JSON','JSON','检查格式、键、字段类型、数字、变量归属及换行。仍需逐一核对未授权的字符串值。'
    for (k,x),(_,y) in zip(_tokens(raw_a),_tokens(raw_b)):
        if x!=y:
            yield 'LITERAL_'+k,'HIGH',str(x[:5]),str(y[:5]),'对照原始字符、次数及有序参数。格式转换或用户授权的变更可有理由保留。'
    if a is None and b is None and _SPEECH.findall(before)!=_SPEECH.findall(after):
        yield 'DIALOGUE_QUOTE','MEDIUM',before,after,'确认这是需逐字保留的原话，还是用户指定可以修改的对话。'
    if before==after:return
    if a is None and b is None:
        if __package__:
            from .relationship_review import relation_changes
        else:
            from relationship_review import relation_changes
        yield from relation_changes(before,after)
    yield from _roles(before,after,raw_a,raw_b)
    def counter(p,s):
        if p is _WHEN:
            # Short and long forms of clock-time modifiers at the same hour.
            return Counter(re.sub(r'^(早|晚)上?',r'\1',x) for x in p.findall(s))
        return Counter(p.findall(s))
    for pat,code,reason in [(_APPROX,'APPROX','近似数量与确定数量'),(_UNITS,'UNIT','计量单位、时长、工作日及数量'),(_WHEN,'WHEN','星期、日期和时段'),(_CUTOFF,'CUTOFF','截止点与先后方向')]:
        x,y=counter(pat,before),counter(pat,after)
        if (x or (code=='APPROX' and y)) and x!=y:
            yield 'GENERAL_'+code,'MEDIUM',str(list((x-y).elements())[:5]),str(list((y-x).elements())[:5]),'核对'+reason+'。等价换算、日历换写和指代需要读原文。'
    hits=set()
    for code,left,right,label in _PAIRS:
        l1,l2=left.search(before),left.search(after)
        r1,r2=right.search(before),right.search(after)
        if (l1 and not l2 and r2 and not r1) or (r1 and not r2 and l2 and not l1):
            hits.add(code)
            yield 'GENERAL_'+code,'MEDIUM',(l1 or r1).group(),(l2 or r2).group(),'核对'+label+'是否变化。请将词语放回对应的人、事、时间和否定范围。'
    for code,pat,label in _CONDITIONS:
        if (code=='QUALIFIER' and 'ELIGIBILITY' in hits) or (code=='LIMIT_WORD' and 'LIMIT' in hits):continue
        x,y=pat.findall(before),pat.findall(after)
        if code=='PRECONDITION' and approval_alert and len(x)==1 and not y and re.fullmatch('尚?待(?:审批|批准)',x[0]):
            continue
        if bool(x)!=bool(y) or (code=='FREQUENCY' and Counter('每日' if v=='每天' else v for v in x)!=Counter('每日' if v=='每天' else v for v in y)):
            yield 'GENERAL_'+code,'MEDIUM',str(x[:4]),str(y[:4]),'检查'+label+'是否仍有等义交代。不同表达可能等价。'
