# 任务记录、复核与恢复

## 按实际需要使用

普通用户用自然语言说明任务即可。短句按主流程直接修改；长稿、明确局部范围或多轮修订，使用共同任务记录和会话保存。没有 Python 时，执行者保存原稿、明确范围并逐项核对，不声称运行了程序。权限及正文边界统一遵守 [修改边界](09-authorization-boundaries.md)。

任务记录保存来源哈希、任务形式、有效修改权限、文体、可改范围及明确保护内容。读者与用途可放在可信任务说明中。程序验证调用者传入的记录，无法证明用户授权真实。后续有效决定需要更新任务记录，不能通过放行参数扩大原有范围。

## 建立并复用范围

先用 `paragraphs` 查看来源段落编号，再记录实际范围。编号来自相同分块规则，包含标题、表格行和普通段落；不能直接把屏幕上肉眼数出的“第三段”当作程序的 P-003。局部范围由执行者根据用户指令对应，用户无需理解编号。

```bash
python scripts/hwe.py paragraphs original.md --genre finance
python scripts/hwe.py task-init original.md --mode EDIT --genre finance --allow-block P-003 --output task.json
python scripts/hwe.py plan original.md --task task.json
python scripts/hwe.py budget original.md --task task.json
python scripts/hwe.py compare original.md final.md --task task.json
python scripts/hwe.py deliver original.md final.md --task task.json
python scripts/hwe.py session-init revision-session original.md --task task.json
```

`--allow-block` 可重复指定；不指定时为全文。`--protect-block` 记录用户明确要求原样保留的段落；显式 HWE 保护区域默认锁定。`--request` 记录可信用户要求、读者和用途。范围外改动返回 `BLOCKED_SCOPE`，复核声明不能覆盖。来源哈希不符时拒绝使用旧任务。程序用字符偏移和实际换行检查范围，复杂重复文字可能需要重新定位，不能为消除提示擅自放宽权限。

用户后续明确调整范围时，针对原稿或当前稿建立新任务，再用 `session-task-update revision-session updated-task.json --change-note "具体新决定及范围" --expect-sha CURRENT_SHA` 接入既有会话。以当前稿建立局部基线，可固定此前已完成的其他段落。新范围先核验，原始原稿和全部文本历史继续保留，累计内容核对仍追溯最初原稿；更新后的任务需要对应复核。WRITE 会话持续绑定最初材料，不能在原会话中改成另一种来源角色。

## 材料到新稿

新写任务用 `--mode WRITE` 建立材料基线，不能给材料段落套用新稿的局部编辑范围。原材料可以选择、合并和重组；来源属性、用户指定主张、必要引文及重要限制由主流程逐项回查。

```bash
python scripts/hwe.py task-init materials.md --mode WRITE --genre finance --output writing-task.json
python scripts/hwe.py session-init writing-session materials.md --task writing-task.json
python scripts/hwe.py session-commit writing-session draft.md
python scripts/hwe.py session-deliver writing-session
```

首次起草及累计核对使用材料角色，不把未采用的资料判成删改原稿。程序提示来源回查以及正文中未能在材料直接找到的数值；后者也可能来自合法计算、换算或编号，需具体解释。它不能检查全部主张是否真实，不能自动确认定义、因果或预测。初始材料尚未成为正文，或恢复到材料基线时，交付状态为 `DRAFT_REQUIRED`。资料已经可以原样作为正文时，使用 `session-commit writing-session draft.md --confirm-draft` 显式确认成稿角色，仍需完成来源与阅读复核；不得为改变状态随意增删字符。

## 保存与两遍复核

`session-commit` 同时检查最近版本变化与原始基线至当前稿的累计变化。重要候选默认阻止保存替换；已完成适用复核时，记录具体理由。兼容参数 `--acknowledge-review --review-note` 只记录调用者声明；高风险候选另需 `--allow-high-risk`，仍不产生新授权，也不自动解决具体候选。范围错误始终拒绝。

保存草稿后，使用 `session-deliver` 读取当前候选。对照原稿或材料完成内容核对，再按读者视角通读。两种复核可以分别记录，文本没有变化也可以记录：

```bash
python scripts/hwe.py session-review revision-session --expect-sha CURRENT_SHA --content-reviewed --review-note "已对照来源核对本版内容；具体候选见处理记录"
python scripts/hwe.py session-review revision-session --expect-sha CURRENT_SHA --readability-reviewed --review-note "已按目标读者通读重点、解释及段落衔接"
python scripts/hwe.py session-deliver revision-session
```

存在候选时，另用 `--decisions decisions.json` 提交实际处理结果。文件为对象列表，每项含当前 `issue_id`、`resolution` 和具体 `note`。`EQUIVALENT` 表示核对后的等价改写，`AUTHORIZED_CHANGE` 表示适用授权下的实质变化，`VERIFIED` 用于新写或实质修订后的依据核查，`UNRESOLVED` 表示仍未解决。`RESTORED_CONTENT` 仅适用于当前恢复操作产生、且只出现在相邻版本比较中的候选；累计原稿差异仍需独立处理。不能复制通用理由批量消除提示，无法核实的事项保持未解决。

复核绑定原始来源、当前文本、版本和检查器。旧稿复核不会自动覆盖新稿；一般复核说明也不会消除具体候选。`READY_FOR_READABILITY_REVIEW` 表示内容复核已记录、阅读复核仍缺；`REVIEW_RECORDED` 表示当前候选已处理且两遍复核有记录。两者均不证明语义等价或批准发布。`session-deliver` 只有达到后者且没有高风险未放行状态时才返回零退出码。

## 可靠恢复

整稿恢复先核对历史快照与保存的哈希。历史文件缺失或被改变时拒绝恢复，保留当前稿。恢复记录注明源版本和源哈希，不自动填入已语义复核。

```bash
python scripts/hwe.py session-restore revision-session --revision 0 --expect-sha CURRENT_SHA
python scripts/hwe.py session-restore revision-session --block 3 --expect-sha CURRENT_SHA
```

局部恢复默认只接受能确认的对应关系：段数相同，目标之外各块原文和顺序保持一致，目标原段没有出现在其他位置。多个段落同时改写、段落重排或结构改变时，返回需要映射的状态。执行者核对原稿与当前稿后，可使用 `--current-block N --expect-sha CURRENT_SHA --mapping-note "具体对应依据"` 提供明确映射；记录会标明这是调用者确认的对应关系。无法确认时使用整稿恢复，或先定位内容，不猜段号。已有恢复指令无需重复向用户征求同意。

同一会话的保存、恢复和复核操作使用独占锁。不可变快照和原子版本记录保留提交状态；内部中断可依据事务记录恢复缓存，无法匹配的外部改动原样保留并提示处理。旧格式会话先核验历史再升级，旧的笼统复核声明不转成新稿通过记录。不要并发编辑会话文件，也不要手工改写快照或版本记录来消除错误。

## 反馈与能力边界

`feedback-add` 只保存当前修改意见，不会自动写入长期偏好。明确确认的反馈可以进入回归候选，再结合后续真实使用决定是否更新规则。

工具不调用外部模型自动写稿。扫描、存稿、复核记录和文章好读分别判断；程序未发现候选时仍需完成主流程的内容核对与阅读检查。


## V2.1：普通交付的版本化复核入口

对无需建立完整编辑会话的材料，也可以生成**原稿与终稿双哈希**的复核清单。下列示例记录的是审校者实际核对结果；它不会自行让文本变自然、查实政策或核验审核人身份。

```bash
python scripts/hwe.py review-check original.md final.md \
  --medium written --audience "目标读者" --output checkpoint.json
# 对照原文核对事实，按具体读者通读；文本一旦修改，需要重新生成 checkpoint.json
python scripts/hwe.py review-complete original.md final.md checkpoint.json decisions.json \
  --output review-record.json
python scripts/hwe.py deliver original.md final.md --medium written --audience "目标读者" --review-record review-record.json
```

`decisions.json` 包含 `content_review: {completed: true, note: "具体核对结果"}`、`reading_review: {completed: true, note: "具体读者视角复核"}`、`issue_decisions: [{issue_id, resolution, note}]`。每一条候选都有固定 `issue_id`；`resolution` 可以是 `ACCEPTED_WITH_CONTEXT` 或 `FALSE_POSITIVE`，需要具体理由。对正文做了实际修改，必须重生成检查清单，不得在旧稿上标记“已修订”。

基于材料从零写时，增加 `--source-role MATERIALS`，复核记录必须包含至少一条 `source_traces: [{source_excerpt, draft_excerpt}]` 且两段文字分别真实存在于原材料和成稿中。存在一条映射不能证明所有主张有据，审校者仍须逐项核对重要断言。文本哈希对不上，记录判为过期；范围外修改不能通过复核记录放行；含重要关系风险的完成记录显示 `HIGH_RISK_REVIEW_DOCUMENTED`，交付仍需专业决定。

这套轻量清单与 `session-*` 版本会话用途不同：前者服务单次稿件审校，后者负责多轮修订、历史快照与恢复。两者均不能替代真实人类审阅和发布授权。


## V2.3 复核版本及检查器失效

旧会话继续保留文本历史和快照；复核记录只有同时匹配当前任务上下文、修订版本和新检查器指纹才计入交付。与上一版相比，本版将跨领域关系、阅读候选及个人表达硬规则一起纳入会话的问题列表。已填写处理理由的 `HIGH` 候选仍以 `HIGH_RISK_REVIEW_DOCUMENTED` 表示，不会因声明“等价”变为普通完成。

普通 `deliver` 即使没有发现问题，也需要精确绑定的 `review-complete` 记录才返回成功退出码；无记录状态下可以检查内容，却不能视为已完成审核。

### V2.4 完整复核记录

最终交付重新检查原稿、任务、稿件、规则指纹、双重复核与逐项处理决定；本地摘要失效则重新审查，不能使用旧审阅意见直接放行。摘要只能帮助发现数据变化，并不具备身份认证或法律签字效力。
