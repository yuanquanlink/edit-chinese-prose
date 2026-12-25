"""Bounded, local Chinese reading prompts. Accept already masked text, never edit."""
from __future__ import annotations
import re

# A direct complement and the last object of a coordinated group take the
# same time verb. Avoid intervening predicates and suppress duration heads.
_TIME = r'(?:缩短|延长|拉长|压短)'
_DURATION = r'(?:时长|时间|工时|周期|等候期|等待期|交付期|期限|工期|时限|账期|寿命|里程|距离|间隔)'
_MEASURE = r'(?:制造成本|成本|费用|单价|价格|金额|数量|次数|人数|名额|容量|错误率|出错率|故障率|退货率|退件率|投诉率|不良率|返修率|合格率|通过率|毛利率|效率|频率|比例|概率)'
_END = r'(?=$|[，、。；！？,;：:\s]|从而|并且|以及|同时|且|[和与及])'
_COORD = re.compile(_TIME + r'(?:了)?(?P<a>[\u3400-\u9fff]{0,12}?'+_DURATION+r')'
                    r'(?:和|与|及|以及|、|还有)(?P<b>[\u3400-\u9fff]{0,9}?'+_MEASURE+r')'+_END)
_OTHER_VERB = re.compile(r'降低|增加|提升|提高|减少|缩减|控制|改善|调低|扩大|节省|压低|节约|削减|测量|统计|核对|核算|下降|下调|上升|记录|计算|下跌|比较|并|所需|后的')
_DIRECT = re.compile(_TIME+r'(?:了)?(?:平均|单件|单位|生产|运营|整体|综合|产品|实际|系统|单位制造|用户|电池){0,2}'+_MEASURE+_END)
# Prompt only for a marked contrast repeated on the same dimension.
_REPEAT = re.compile(r'(?P<move>(?:同比|环比)?(?:增长|下降|上升|增加|减少|回升|下滑|改善|亏损|盈利|上涨|下跌))'
                     r'[，,；;][^，。；！？，\n ]{0,16}?(?:却也|却仍然|反而还|反倒也|但却又|不过却也)(?P=move)'+_END)
_FAMILY = [re.compile(p) for p in (
    r'第二增长曲线|增长引擎|新引擎|双引擎|增长飞轮',
    r'深水区|蓝海|红海|浪潮|乘风破浪|扬帆|潮头',
    r'驶入|快车道|加速跑|赛道|换挡|最后一公里',
    r'护城河|桥头堡|压舱石|基石|阶梯|抓手|敲门砖')]
_SAME = [
    (r'(?:毛利率|净利率|利润率|盈利能力)', r'(?:公司|企业|整体|自身|综合|产品|业务|主营业务|的){0,4}盈利(?:能力|水平|表现)'),
    (r'(?:交付速度|交付效率)', r'(?:整体|公司|的|项目){0,4}交付(?:效率|速度)'),
    (r'(?:销量|销售量)', r'(?:公司|产品|的|整体){0,4}销售数量'),
    (r'(?:营收|营业收入)', r'(?:公司|企业|整体|的){0,4}(?:营业收入|营收)'),
    (r'(?:留存率|客户留存率)', r'(?:客户|用户|整体|的){0,4}留存(?:率|水平|表现)'),
]
_ECHO = [re.compile(a+r'(?:之所以)?(?:同比|环比|有所|持续|明显|显著|进一步){0,3}'
                    r'(?:提升|提高|增长|增加|上升|回升|改善|下滑|下降|减少|降低)'
                    r'[，,]?(?:是|主要|这|正|很大程度上){0,2}(?:源于|来自|因为|得益于|归因于|源自|由于|原因是)'
                    +b+r'(?:的|持续|明显|进一步|有所|显著|了){0,3}'
                    r'(?:提升|提高|增长|增加|上升|回升|改善|下降|下滑|降低|减少|变好)(?:了)?'+_END) for a,b in _SAME]
_EFFICIENCY = re.compile(r'(?P<what>服务|生产|审核|交付|配送|工作|运行|运营)效率(?:之所以)?(?:得以|明显|有所|能够)?(?:提高|改善|提升)(?:了)?[，,]?(?:是|主要|这){0,2}(?:源于|来自|因为|得益于|归因于|源自|由于)(?P=what)(?:变得|变|更加|更为)?更?高效(?:了)?'+_END)
_ECHO.append(_EFFICIENCY)
_STACK = re.compile(r'(?:实现|推动|促进|助力)(?:了)?[\u3400-\u9fff]{1,16}?(?:提升|提高|改善|优化|增长|发展)的?(?:能力|水平|效果)的?(?:持续|有效|进一步|全面)?(?:增强|提升|提高|优化|改善)')
_JOIN = re.compile(r'(?:从而|进而|继而|因此|所以|然而|但是|与此同时)[，,]?(?:从而|进而|因此|所以|然而|但是)(?!说)')
_FORM = re.compile(r'(?:构建|打造|形成|推进)[\u3400-\u9fff]{1,8}(?:化|性|式)(?:建设|管理|提升|发展|治理|应用){2,3}(?:体系|能力|机制|水平)')
_CHANGE = re.compile(r'(?:上涨|增加|下降|增长|提高|降低|上升)(?:了)?\d+(?:\.\d+)?[%％]个百分点')

# Colloquial 'points' can hide a missing unit. Ask, never convert.
_POINTS = re.compile(
    r'(?:同比|环比|多|少|降|跌|涨|上涨|增加|减少|下滑|下降|增长|提高|降低|上升|提升|回落)'
    r'(?:了|近|大约|约|将近|超过){0,2}\s*(?:\d+(?:\.\d+)?|[零一二两三四五六七八九十百]{1,6}(?:点[零一二三四五六七八九]{1,4})?)'
    r'\s*个点(?=$|[\s，、。；！？,;：:]|左右|上下|以上|以下|的幅度|[和与及])')

def inspect_paragraph(p: str):
    """Yield (category, exact excerpt, review question), once per issue in a sentence."""
    for unit in re.finditer(r'[^。；;！!？?\r\n]+', p):
        s = unit.group()
        paired = next((m for m in _COORD.finditer(s) if not _OTHER_VERB.search(m['b'])), None)
        if paired:
            yield ('ZH_SHARED_VERB', paired.group(),
                   '分别读两个宾语，“'+paired['b']+'”是否也能用这个时间动词？若已有独立谓语或共同中心语，保留。')
        else:
            m = _DIRECT.search(s)
            if m:
                yield ('ZH_MEASURE', m.group(), '核对时长、比例和数量的动词。先确认指标和方向，不猜测数值。')
        m = _REPEAT.search(s)
        if m:
            yield ('ZH_TURN', m.group(), '两处变化同向。前文有相反预期时可保留转折，否则核对承接。')
        for expression in _ECHO:
            m = expression.search(s)
            if m:
                yield ('ZH_CAUSAL_ECHO',m.group(),'后半句是否提供了独立于结果的解释？有明确的指标分解时保留，不擅自补原因。')
                break
        if sum(bool(f.search(s)) for f in _FAMILY) >= 3:
            yield ('ZH_IMAGES',s.strip()[:180],'相邻画面较多。逐个辨认对应关系，保留行业固定用语、字面义及有意的修辞。')
        for pat, code, reason in [
            (_STACK,'ZH_NOMINAL_CHAIN','核实实际变化与能力变化是否相同，再化简名词链。'),
            (_JOIN,'ZH_CONNECTORS','相邻连接词是否分别承担关系？检查删去一个会失去什么。'),
            (_FORM,'ZH_NOUN_STACK','确认复合名词的中心语和实际动作，保留正式名称。'),
            (_POINTS,'ZH_AMBIGUOUS_POINTS','核对原始单位，区分相对变化、百分点、基点和指数点数。引语、计数和非金融用法另读。'),
            (_CHANGE,'ZH_PERCENT_UNIT','同一变化同时出现百分号和百分点。核查相对变化及绝对差，勿自行选取口径。')]:
            m = pat.search(s)
            if m:
                yield code,m.group(),reason
