# 当前状态

更新于 2026-12-01。

## 当前进展

核心工程原型（共享知识体系 MVP、Django 6 + Pydantic AI Agent Runtime、Vue 3 轻量对话工作台及收口修复）均已合入 `master`（截至合并提交 `4e265cd`），权威认知基线升级至 [v0.4](docs/concept-baseline.md) 并同步更新 [HerbLens Atlas](docs/index.html)。

- **共享知识体系 MVP（PR #3，已合入 `master`）**：建成 Django 6 + SQLite 四表知识元数据模型、分级建索引门禁、痞满 4 篇核验 Markdown 试点条目及 `KnowledgeRetrievalService`，并内置 `authorized_local` 远端全文防外发门禁（读取受限全文后自动锁定会话仅限本地模型续聊）。
- **Agent Runtime 核心架构（PR #4A，已合入 `master`）**：
  - 自定义 `accounts.Account`（UUID 无密码设计）、`LoginIdentity`（`email` / `qq` 双唯一约束）与 L2 `AccountPreference`；
  - 正式账户模式（CSRF 校验、跨账户 404 隔离、Fencing Token 并发原子写）与无状态临时模式（`POST /api/chat/temporary/stream/`，0 落库、0 Observer、请求体日志脱敏、HMAC 签名 `ephemeral_token`）物理隔离；
  - 在线 Main Graph（`GeneralAgent` 普通对话 ↔ `offer_tcm_consultation` 提议确认 ↔ `inquire-tree` 四阶段问诊引擎），支持单会话多次独立问诊、单次问诊级急症隔离及阶段 3/4 独立收束报告生成；
  - 分层 `ContextAssembler`（L1–L4 指令层与 L5 预留 / L6 `ProcessHistory` 压缩 / L7 共享知识数据层解耦）、原子化 `ChatContextItem`（附 `ContextSourceLink`）与独立 `manage.py run_observer_worker`（原子认领、同会话 FIFO、硬门禁禁止 `pending_discussion` 覆盖 `formal_decision`）。
- **Vue 3 轻量对话工作台与联调收口（PR #5 / PR #6，已合入 `master`）**：完成普通聊天、SSE 流式渲染、问诊提议卡片、阶段进度条、`ReportDrawer`（置顶核心结论高亮 + 分栏/Markdown 视图 + 复制与 `.md`/`.json` 导出）及无痕临时模式体验；后端 45 项自动化测试与前端 4 项 Vitest / 类型构建检查通过，并已在本地联调走通完整多轮问诊与报告生成。
- **检索质量工程 Quality v0.1（本地分支 `feat/quality-engineering` 提交 `483c229`，待合入）**：在 `quality/` 建成独立无数据库 Django + Vue 3 质量工作台（检索记录、问题审核、评测集、评测实验），通过离线只读 JSONL 与受限回环 HTTP 与 HerbLens 交换数据（AST 测试强制零业务代码互导、不访问产品库、不修改知识库）；初始基线（`stage3-evidence` 20 个合成案例、字面初筛、均待人工审核）：通过 15 / 部分通过 5 / 失败 0，36 个必需证据点中 29 个已交给模型、7 个仅在条目正文。
- **Atlas 图鉴同步（v0.4）**：保持零构建四文件静态结构（见[图鉴设计规范](docs/atlas-design-spec.md)），在完整保留 v0.3 内容的基础上，于架构页增量纳入独立区域 **`06 质量工程`**（`#architecture/quality`），以两张交互式低密度矢量图（双系统边界与受控通道 + 9 步人工把关数据飞轮）及初始基线/演进对照面板完整沉淀 Quality 架构认知。

> 边界说明：以上为工程原型与确定性自动化测试进展；领域访谈、临床专业审核、中药材视觉模型实测以及 RQ1/RQ2 对照与消融实验当前均属待开展工作。

## 待决事项

- 首批知识扩充条目、医学文献与药材识别样图的合法来源及使用边界需在调研中核实。
- 正式任务书、开题模板与校内提交窗口待学校下发后复核新增约束。

## 后续推进计划

1. **研究与实证主线（M1.2 / M1.3）**：从[四类任务](docs/concept-baseline.md#requirements)各一张场景卡起步，推进 RQ1 问诊方法访谈提纲与专业审阅、RQ2 文献原文正反例登记与实验设计；取得首批核验资料后建立 `docs/research.md`。
2. **后续工程分期**：
   - **PR #4B（长期记忆与健康档案）**：先独立实测 `SqliteMemoryStore` 兼容性，再接入 L5a 通用长期 Memory、L5b 纵向 `ConsultationRecord`、健康授权开关与两阶段删除清理；
   - **PR #5（完整账户认证与生命周期）**：邮箱验证码登录、JWT 多设备会话、QQ OAuth 预留、ZIP 数据导出与账户注销擦除；
   - **视觉药材工具接入**：在合法样图与真实 API 测试后接入受控中药材识别工具。
