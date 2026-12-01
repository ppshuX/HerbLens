# 当前状态

更新于 2026-11-30。

## 当前进展

核心工程原型（共享知识体系 MVP、Django 6 + Pydantic AI Agent Runtime、Vue 3 轻量对话工作台及收口修复）均已合入 `master`（截至合并提交 `4e265cd`），权威认知基线升级至 [v0.3](docs/concept-baseline.md) 并同步更新 [HerbLens Atlas](docs/index.html)。

- **共享知识体系 MVP（PR #3，已合入 `master`）**：建成 Django 6 + SQLite 四表知识元数据模型、分级建索引门禁、痞满 4 篇核验 Markdown 试点条目及 `KnowledgeRetrievalService`，并内置 `authorized_local` 远端全文防外发门禁（读取受限全文后自动锁定会话仅限本地模型续聊）。
- **Agent Runtime 核心架构（PR #4A，已合入 `master`）**：
  - 自定义 `accounts.Account`（UUID 无密码设计）、`LoginIdentity`（`email` / `qq` 双唯一约束）与 L2 `AccountPreference`；
  - 正式账户模式（CSRF 校验、跨账户 404 隔离、Fencing Token 并发原子写）与无状态临时模式（`POST /api/chat/temporary/stream/`，0 落库、0 Observer、请求体日志脱敏、HMAC 签名 `ephemeral_token`）物理隔离；
  - 在线 Main Graph（`GeneralAgent` 普通对话 ↔ `offer_tcm_consultation` 提议确认 ↔ `inquire-tree` 四阶段问诊引擎），支持单会话多次独立问诊、单次问诊级急症隔离及阶段 3/4 独立收束报告生成；
  - 分层 `ContextAssembler`（L1–L4 指令层与 L5 预留 / L6 `ProcessHistory` 压缩 / L7 共享知识数据层解耦）、原子化 `ChatContextItem`（附 `ContextSourceLink`）与独立 `manage.py run_observer_worker`（原子认领、同会话 FIFO、硬门禁禁止 `pending_discussion` 覆盖 `formal_decision`）。
- **Vue 3 轻量对话工作台与联调收口（PR #5 / PR #6，已合入 `master`）**：完成普通聊天、SSE 流式渲染、问诊提议卡片、阶段进度条、`ReportDrawer`（置顶核心结论高亮 + 分栏/Markdown 视图 + 复制与 `.md`/`.json` 导出）及无痕临时模式体验；后端 45 项自动化测试与前端 4 项 Vitest / 类型构建检查通过，并已在本地联调走通完整多轮问诊与报告生成。
- **检索质量工程 Quality（分支 `feat/quality-engineering`，待合入）**：在 `quality/` 建成可独立启动的 Django（无数据库）+ Vue 3 工作台（检索记录、问题审核、评测集、评测实验四页）；HerbLens 侧仅增加检索诊断、JSONL 检索记录与受限本地内部接口，不改检索策略、提示词、Skill 与知识库（见[设计与边界](docs/quality-engineering.md)、[启动说明](quality/README.md)）。初始基线（提交 `7bfbec4`、知识库指纹 `d4ee4cfda5915d30`、评测集 `stage3-evidence` 20 个合成案例、字面初筛）：通过 15 / 部分通过 5 / 失败 0 / 基础设施异常 0，必需证据点 29/36 已交给模型、7 个仅在条目正文中；运行明细存于本地 `quality/local/runs/`（不入库）；检查修正后（提交 `bce5133`）复跑，20 个案例与基线对比全部不变。交付前自检用真实 deepseek-flash 走通“正式问诊 → 检索记录 → AI 诊断 → 修改后采纳为 Badcase → 案例草稿 → 加入评测集 → 运行（初筛 / 初筛 + AI）→ 设为基线 → 对比”，并据此修正真实记录保存模型原始引用文本（`5e87a10`）与推理模型输出被截断（`f54825a`）两处问题。自动化测试：HerbLens 60 项、Quality 后端 67 项、Quality 前端 13 项。
- **Quality v0.1 使用反馈修缮（分支 `feat/quality-engineering`，待验收）**：修复知识库摘录与 AI 诊断文本把 `##`、`>`、`-`、`**` 等 Markdown 标记原样显示的问题——根因是 Quality 前端没有任何 Markdown 渲染（仓库与真实数据中均不存在把 `*` 转义为 `\*` 的代码），因此新增零依赖、先 HTML 转义再生成白名单标签的安全渲染，而非替换标记；AI 逐字引用仍保持纯文本以便核对。检索记录页前置收束判断、引用校验、信号与调用结论，完整出处、候选方向、证据还原明细改为按需展开（有不一致时默认展开），评测页环境与版本信息折叠；新增零依赖堆叠条可视化：检索调用耗时时间线、结论分布、必需证据点覆盖、版本对比变化，数值已由卡片或标签给出时关闭图例。未改检索策略、页面结构与整体设计，未动 Atlas 与评测数据、初始基线。
- **Atlas 图鉴同步（v0.3）**：保持零构建四文件静态结构（见[图鉴设计规范](docs/atlas-design-spec.md)），同步刷新全景、概念、决策与研究状态，并将架构页按低密度原则拆分为 5 张聚焦图示（01 在线主链路、02 上下文与异步观察双小图、03 Skill 运行逻辑、04 知识与取证、05 产物与边界），避免单图过载。

> 边界说明：以上为工程原型与确定性自动化测试进展；领域访谈、临床专业审核、中药材视觉模型实测以及 RQ1/RQ2 对照与消融实验当前均属待开展工作。

## 待决事项

- 首批知识扩充条目、医学文献与药材识别样图的合法来源及使用边界需在调研中核实。
- 正式任务书、开题模板与校内提交窗口待学校下发后复核新增约束。
- Quality 评测集 20 个案例由 Agent 依据知识条目原文起草，均为待审核，需在评测集页逐条人工审核；初始基线为初筛结论。AI 诊断与语义评价已用 deepseek-flash 实测可用（语义评价 18 例与初筛结论一致，2 个证据点的引用无法核对已回退初筛），但其判断质量尚未经人工系统评估。

## 后续推进计划

1. **研究与实证主线（M1.2 / M1.3）**：从[四类任务](docs/concept-baseline.md#requirements)各一张场景卡起步，推进 RQ1 问诊方法访谈提纲与专业审阅、RQ2 文献原文正反例登记与实验设计；取得首批核验资料后建立 `docs/research.md`。
2. **后续工程分期**：
   - **PR #4B（长期记忆与健康档案）**：先独立实测 `SqliteMemoryStore` 兼容性，再接入 L5a 通用长期 Memory、L5b 纵向 `ConsultationRecord`、健康授权开关与两阶段删除清理；
   - **PR #5（完整账户认证与生命周期）**：邮箱验证码登录、JWT 多设备会话、QQ OAuth 预留、ZIP 数据导出与账户注销擦除；
   - **视觉药材工具接入**：在合法样图与真实 API 测试后接入受控中药材识别工具。
3. **Quality 首次优化实验（另行开展）**：基线中 5 个部分通过案例均指向摘录只截取单个段落（版本差异案例只取到二级标题、组合条件位于相邻段落、超出 360 字截断）。案例审核后先重跑基线，再按“问题 → 假设 → 评测对比”在检索层验证。
