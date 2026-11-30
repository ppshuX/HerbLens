# 当前状态

更新于 2026-11-29。

## 当前进展

A 阶段已结束。项目负责人已完成人工验收，确认 Atlas 公网部署效果通过。阶段基线标签为 `baseline-v0.2`。

[问诊之树第一版](skills/inquire-tree/SKILL.md)已完成，包含 8 份 Markdown 文件。Atlas 在[请求路由视图](https://ppshux.github.io/HerbLens/#architecture/routing)展示技能的文件依赖与四阶段问诊流程。此次交付覆盖 Skill 与图鉴展示，临床有效性仍待专业验证。

M0 已在本地 `master` 完成初始文档建档。M1.0 认知构建和 M1.1 Atlas 专项建设已收口。[认知基线 v0.2](docs/concept-baseline.md#decisions)与[图鉴](docs/index.html)均使用 D01–D20。与原始台账逐项对照，20 个主题相同，方剂服务边界和证据不足时如何作答的表述更明确。

接管时已用本地 Chrome 从 `/HerbLens/` 子路径走通五个视角、编号搜索、决策原文与架构步进。HTTP 模式的 `?check=1` 核验 44 个实体及实际引用的 20/20 个基线锚点，零错误、零跳过。直接打开本地文件时，页面明确提示跳过原文锚点核验。四文件结构与维护约定见[图鉴设计规范](docs/atlas-design-spec.md)。

现由 Codex 负责仓库和主线工程，ChatGPT 协助研究、决策讨论与独立审查，Antigravity 在有明确设计专项时再介入。方向、关键取舍及最终验收由项目负责人决定。

M0 与 M1 已推送至远端 `master`。[Atlas 公网站点](https://ppshux.github.io/HerbLens/)已从该分支的 `/docs` 发布，首次上线版本为 `d13efbc`。线上已走通全部五个视角和 D15 深链接，成功展开基线 §8.3 原文。[公网自检](https://ppshux.github.io/HerbLens/?check=1)通过 44 个实体和 20/20 个实际引用的原文锚点。

M0 于 2026-11-27 核对学校平台时，选题已审核通过，开题节点的开始与截止时间均为“未设置”。领域访谈、专业方法审核、识别工具验证和对照实验当前均属待开展工作；正式任务书下达后复核新增约束。

## 待决事项

- 首批知识条目、文献与识别样图采用哪些来源，各自允许如何使用，需在调研中核实。

## 后续调研计划

M1.2 / M1.3 从[四类任务](docs/concept-baseline.md#requirements)各一张场景卡起步。RQ1 准备问诊方法访谈提纲，区分专业规范、个人经验和线上无法取得的信息。RQ2 为一个知识问题登记获准使用的来源、版本、原文位置及一个原文不支持的反例，同时记录技术文献的研究对象、对照与局限。取得首批真实核验资料后建立 `docs/research.md`，再将可核实材料映射到 M1.4 的开题表单。

## 后端底座与 Agent Runtime 进展（PR #3 / PR #4A 分支）

- **共享知识体系 MVP（`feat/shared-knowledge-foundation`）**：已建立 Django 6 + SQLite 知识元数据模型、痞满 4 篇已核验 Markdown 知识及 `KnowledgeRetrievalService`（MVP 关键词检索后端），保持零改动复用。
- **Agent Runtime 核心架构（`feat/pydantic-ai-runtime` · PR #4A）**：
  - 建立自定义 `accounts.Account`（`AUTH_USER_MODEL`，UUID `account_id` 无密码设计）、`LoginIdentity`（`email` / `qq` 双唯一约束）及 L2 `AccountPreference`（`user_instructions`）；
  - 实现正式账户模式与无状态临时模式（`POST /api/chat/temporary/stream/`，0 落库、0 Observer、请求体日志脱敏、HMAC 签名 `ephemeral_token` 防篡改/防伪造工具结果）物理隔离；
  - 实现 Main Graph（`GeneralAgent` 普通对话 ↔ `offer_tcm_consultation` 提议确认 ↔ `inquire-tree` 四阶段问诊引擎，支持单会话多次独立问诊及当次问诊级急症安全中断）；
  - 实现分层 `ContextAssembler`（L1–L4 指令层与 L5–L7 数据层解耦）、原子化 `ChatContextItem` + `ContextSourceLink` 来源追溯，以及独立 `manage.py run_observer_worker`（原子认领、按会话 FIFO、超时恢复、有限重试与 `formal_decision` 防覆盖硬门禁）。
- **已验证与后续分期边界**：41 项确定性自动化测试全部通过；紧随 PR #4A 之后将单独推进轻量 Vue 3 前端 PR、PR #4B（`SqliteMemoryStore` 独立实测后接入长期普通 Memory、纵向 `ConsultationRecord` 与健康授权联动）及 PR #5（邮箱验证码、JWT 多设备会话、QQ OAuth 预留、ZIP 导出与账户注销）。
