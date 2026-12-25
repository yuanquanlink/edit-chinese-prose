# edit-chinese-prose · 中文写作与审校（HWE V3 RC7）

[English README](./README.md)

**Human Writing Engine `3.0.0-rc7`** —— 面向中文写作、去 AI 味、润色、压缩、改写、审稿与语义完整性核对的 Agent Skill 与离线 Python 审校工具包。

> 本仓库整理自 `HWE_V3_RC7_中文写作与审校(2).zip`（候选版本 `3.0.0-rc7`）。

## 核心能力

- **明确交付边界**：区分只审、先审再改、最小润色、压缩重写与按依据核查。
- **保护作者口吻与事实**：保留原意、数字、限定条件、格式与作者立场，不凭空补充经历或观点。
- **多语域参考规范**：覆盖日常通用、学术、商务、金融、公共写作与技术文档（`references/registers/`）。
- **离线审校脚本**：提供 `scripts/hwe.py` 统一 CLI，支持任务路由、编辑预算、语义核对、可读性诊断、连续性检查与可回滚修订会话。

## 目录结构

```text
.
├── SKILL.md                  # 技能主说明与编辑准则（HWE 3.0.0-rc7）
├── agents/
│   └── openai.yaml           # Agent 元信息配置
├── assets/
│   └── icon.svg              # 技能图标
├── examples/
│   └── voice-samples-template.json
├── references/               # 37 份参考文档（执行协议、语域规范、规则注册表与来源说明）
│   ├── 00-priority-and-execution.md ... 26-register.md
│   ├── registers/            # academic / business / finance / general / public / technical
│   ├── personal-style-profile.md
│   ├── rule-registry.yaml
│   ├── upstream-adoption-v1.3.md
│   └── upstream-sources.md
└── scripts/                  # 37 个离线 Python 工具脚本
    ├── hwe.py                # 统一命令行入口
    ├── semantic_gate.py
    ├── revision_session.py
    ├── task_router.py
    └── ...
```

## 快速开始

### 作为 Agent Skill 使用

将包含 `SKILL.md` 与 `agents/openai.yaml` 的本目录导入支持 Skill 的 Agent 环境即可使用。

### 离线 CLI（`scripts/hwe.py`）

需要 Python 3：

```bash
python scripts/hwe.py --help
```

支持的主要子命令：

- **任务与规划**：`task-init`、`route`、`budget`、`plan`、`paragraphs`
- **检测与审校**：`scan`、`reading`、`claims`、`critical`、`semantic`、`review-check`、`review-complete`、`compare`、`deliver`、`continuity`、`voice-check`
- **可回滚修订会话**：`session-init`、`session-commit`、`session-restore`、`session-inspect`、`session-review`、`session-deliver`、`session-task-update`、`feedback-add`

## 来源说明与许可证

架构参考来源见 [`references/upstream-sources.md`](./references/upstream-sources.md) 与 [`references/upstream-adoption-v1.3.md`](./references/upstream-adoption-v1.3.md)。如文档内所述，相关上游项目仅作设计思路参考、脚本为独立编写；**尚未完成上游 Commit SHA 固定与逐项许可证审计**。

本仓库采用 [MIT License](./LICENSE) 开源。
