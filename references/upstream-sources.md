# Upstream Design Provenance — V1.2

本文件记录架构研究时参考的公开项目，便于复核来源及许可要求。当前包里的规则说明、检测脚本和评测工具为独立编写；若未来直接引入其他项目源代码，须先核查许可证、固定提交版本并保留署名。

| 项目 | 地址 | 借鉴方向 | 采纳边界 |
|---|---|---|---|
| Humanizer-zh-next | https://github.com/Hyacehila/humanizer-zh-next | 模块划分、规则出处与验证流程 | 仅借鉴架构思想 |
| lieflat-less-ai-tone | https://github.com/larashero3-dotcom/lieflat-less-ai-tone | 配对语料、证据分级、规则反例 | 统计结论尚待独立复核 |
| chinese-de-ai-writing | https://github.com/tangwenwen-md/chinese-de-ai-writing | 中文检测与误报保护 | 需验证具体文体的迁移性 |
| shuorenhua | https://github.com/MrGeDiao/shuorenhua | 最小修改、编辑边界与回滚 | 深度编辑依用户授权执行 |
| humanizer-formal | https://github.com/jiutianxvanyin/humanizer-formal | 正式语域、语料对照 | 避免机械删除行业术语 |
| academic-deai | https://github.com/LinYeeGiong/academic-deai | 论文限定、引用保真 | 学术质量须人工审稿 |
| Renwei | https://github.com/dbhosbu-dotcom/renwei | 长文本一致性和程序化扫描 | 长书稿指标待单独校准 |
| stop-slop | https://github.com/hardikpandya/stop-slop | 低信息密度识别 | 拒绝绝对化删除规则 |

**审计状态：** 以上来源尚未固定 Commit SHA，当前版本严禁声称经过精确版本许可审计。发布公共版本之前补齐每项来源的提交版本与许可证状态。

## 中文表达参考

[ThinkingLearning 的中文表达词性审查](https://github.com/ditingdapeng/ThinkingLearning/tree/main/chinese-pos-expression-audit) 及其六讲整理材料为中文搭配、读者知识、解释、句间关系、类比和完整读取提供参考。此处采用自编判例与局部检查方法。课程中的写作选择只在适用文体下参考，不当作所有中文的语法规定。
