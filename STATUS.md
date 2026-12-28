# 当前状态

更新于 2026-12-28。

## 当前进展

核心工程原型（共享知识体系 MVP、Django 6 + Pydantic AI Agent Runtime、Vue 3 轻量对话工作台及收口修复）均已合入 `master`（截至合并提交 `4e265cd`），权威认知基线升级至 [v0.4](docs/concept-baseline.md) 并同步更新 [HerbLens Atlas](docs/index.html)。

- **共享知识体系 MVP（PR #3，已合入 `master`）**：建成 Django 6 + SQLite 四表知识元数据模型、分级建索引门禁、痞满 4 篇核验 Markdown 试点条目及 `KnowledgeRetrievalService`，并内置 `authorized_local` 远端全文防外发门禁（读取受限全文后自动锁定会话仅限本地模型续聊）。
- **Agent Runtime 核心架构（PR #4A，已合入 `master`）**：
  - 自定义 `accounts.Account`（UUID 无密码设计）、`LoginIdentity`（`email` / `qq` 双唯一约束）与 L2 `AccountPreference`；
  - 正式账户模式（CSRF 校验、跨账户 404 隔离、Fencing Token 并发原子写）与无状态临时模式（`POST /api/chat/temporary/stream/`，0 落库、0 Observer、请求体日志脱敏、HMAC 签名 `ephemeral_token`）物理隔离；
  - 在线 Main Graph（`GeneralAgent` 普通对话 ↔ `offer_tcm_consultation` 提议确认 ↔ `inquire-tree` 四阶段问诊引擎），支持单会话多次独立问诊、单次问诊级急症隔离及阶段 3/4 独立收束报告生成；
  - 分层 `ContextAssembler`（L1–L4 指令层与 L5 预留 / L6 `ProcessHistory` 压缩 / L7 共享知识数据层解耦）、原子化 `ChatContextItem`（附 `ContextSourceLink`）与独立 `manage.py run_observer_worker`（原子认领、同会话 FIFO、硬门禁禁止 `pending_discussion` 覆盖 `formal_decision`）。
- **Vue 3 轻量对话工作台与联调收口（PR #5 / PR #6，已合入 `master`）**：完成普通聊天、SSE 流式渲染、问诊提议卡片、阶段进度条、`ReportDrawer`（置顶核心结论高亮 + 分栏/Markdown 视图 + 复制与 `.md`/`.json` 导出）及无痕临时模式体验；后端 45 项自动化测试与前端 4 项 Vitest / 类型构建检查通过，并已在本地联调走通完整多轮问诊与报告生成。
- **Quality v0.1 检索质量工作台**已完成分支集成。独立的 Django + Vue 3 工作台通过只读 JSONL 和受限本地 HTTP 接口使用 HerbLens 的检索记录与诊断数据。检索记录页支持 Markdown 摘录、耗时和证据覆盖展示，评测页支持实验与版本对比。[设计与边界](docs/quality-engineering.md) · [启动与验证](quality/README.md)
- **初始评测基线**使用 `stage3-evidence` 的 20 个合成案例（`7bfbec4`，知识库指纹 `d4ee4cfda5915d30`）。字面初筛结果为 15 个通过、5 个部分通过，失败和基础设施异常均为 0。36 个必需证据点中 29 个已交给模型，另 7 个只出现在条目正文。此前在 `bce5133` 复跑时，20 个案例的结果均与基线一致。
- **Atlas 图鉴同步（v0.4）**：保持零构建四文件静态结构（见[图鉴设计规范](docs/atlas-design-spec.md)），在完整保留 v0.3 内容的基础上，于架构页增量纳入独立区域 **`06 质量工程`**（`#architecture/quality`），以两张交互式低密度矢量图（双系统边界与受控通道 + 9 步人工把关数据飞轮）及初始基线/演进对照面板完整沉淀 Quality 架构认知。
- **毕设阶段文档进展**：正式任务书已通过审核，开题报告已按学院 2027 届规范完成提交（待审），外文资料翻译（MediQ）已完成备稿待交；含个人身份信息、校内式样附件与第三方原件的过程文档统一由独立私有仓库维护，不纳入本公开仓。

> 边界说明：以上为工程原型与确定性自动化测试进展；领域访谈、临床专业审核、中药材视觉模型实测以及 RQ1/RQ2 对照与消融实验当前均属待开展工作。

## 待决事项

- 首批知识扩充条目、医学文献与药材识别样图的合法来源及使用边界需在调研中核实。
- 开题报告待审核确认；后续按正式任务书要求补齐系统设计图纸（含用例图、业务流程图、数据流图、E-R 图、系统架构图与关键时序图）、不少于 6 次指导记录，并择机提交已备稿的外文资料翻译。
- Quality 评测集 20 个案例由 Agent 依据知识条目原文起草，均为待审核，需在评测集页逐条人工审核；初始基线为初筛结论。AI 诊断与语义评价已用 deepseek-flash 实测可用（语义评价 18 例与初筛结论一致，2 个证据点的引用无法核对已回退初筛），但其判断质量尚未经人工系统评估。

## 后续推进计划

1. **研究与实证主线（M1.2 / M1.3）**：从[四类任务](docs/concept-baseline.md#requirements)各一张场景卡起步，推进 RQ1 问诊方法访谈提纲与专业审阅、RQ2 文献原文正反例登记与实验设计；取得首批核验资料后建立 `docs/research.md`。
2. **后续工程分期**：
   - **PR #4B（长期记忆与健康档案）**：先独立实测 `SqliteMemoryStore` 兼容性，再接入 L5a 通用长期 Memory、L5b 纵向 `ConsultationRecord`、健康授权开关与两阶段删除清理；
   - **PR #5（完整账户认证与生命周期）**：邮箱验证码登录、JWT 多设备会话、QQ OAuth 预留、ZIP 数据导出与账户注销擦除；
   - **视觉药材工具接入**：在合法样图与真实 API 测试后接入受控中药材识别工具。
3. **Quality 首次优化实验（另行开展）**：基线中 5 个部分通过案例均指向摘录只截取单个段落（版本差异案例只取到二级标题、组合条件位于相邻段落、超出 360 字截断）。案例审核后先重跑基线，再按“问题 → 假设 → 评测对比”在检索层验证。
