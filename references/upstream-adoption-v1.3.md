# V1.3 外部设计借鉴登记

登记日：2026-11-12。各项采用功能设计思路，代码独立实现；尚未复用第三方源码。文件 SHA 为本次读取到的 GitHub 文件 Blob SHA，便于复核相应资料内容。项目许可证须在进行代码复用或公开分发前再次核验。

| 参考项目及文件 | 读取文件 Blob SHA | 借鉴机制 | V1.3 落地点 | 舍弃内容 |
|---|---|---|---|---|
| [evidence-based-humanizer](https://github.com/ln9527/evidence-based-humanizer/blob/main/humanizer-zh/SKILL.md) | `0c02dffdd617296bc10bfda3e2990ba024e236e5` | 多阶段诊断、删减、改写、残留检查、复检 | `SKILL.md`、`05-editing-protocol.md`、`pattern_scan.py` | 固定“AI味”分数、无独立证据的词频阈值 |
| [humanizer-zh-cn](https://github.com/holygeek00/humanizer-zh-cn/blob/main/LOCALIZATION.md) | `f1ba4df6d43db53f9a67dc7fd34c0e84a198f3df` | 实施主体/动作/结果/证据恢复、上游版本记录 | `05-editing-protocol.md`、`upstream-adoption-v1.3.md` | 词语黑名单、盲目机械替换 |
| [syw2039/humanizer-zh](https://github.com/syw2039/humanizer-zh/blob/main/SKILL.md) | `333e9e916109bd7a2774316dc94a752f1f079246` | EDIT/AUDIT/EMBED 模式、写作事实锁 | `SKILL.md` | 在嵌入流程中输出冗长说明 |
| [swaylq/humanize-chinese](https://github.com/swaylq/humanize-chinese/blob/main/SKILL.md) | `ffb64584ec1411b5de7610f2813b4597f560060b` | 统一CLI、检测与差异核验分离 | `scripts/hwe.py` | 静态词语替换、检测器优化、所谓统计水印清除保证 |
| [ksufer/humanizer-zh-skill](https://github.com/ksufer/humanizer-zh-skill/blob/main/SKILL.md) | `d5def14fcfc9fcc0714608c9fde2fd628f61ac50` | 按专业文体路由、引文/事实/立场保护 | `references/registers/`、`document_spans.py` | 固定主观评分门槛和机械句长重塑 |
| [ai-zixun/humanizer-zh](https://github.com/ai-zixun/humanizer-zh/blob/main/SKILL.md) | `6d63916672a4c64c0cc62e709c502a37970d28d8` | 逐级按需加载、作者声音可选 | `SKILL.md`、`references/registers/` | 默认借用外部作家口吻覆盖用户声音 |

检索说明：`evidence-based-humanizer`、`humanizer-zh-cn`、`ai-zixun/humanizer-zh` 的 MIT LICENSE 文件已核查。其他项目的许可状态尚需进一步核查，故当前以思想和流程借鉴为限。当前包未包含第三方代码复制。

具体借鉴的实现完成情况，以 `QA-REPORT-V1.3.md` 的实际程序测试为准。
