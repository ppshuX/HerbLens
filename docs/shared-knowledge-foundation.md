# HerbLens Agent Runtime & Shared Knowledge 架构说明（PR #3 + PR #4A）

本文记录 HerbLens 共享知识体系底座（PR #3）及核心 Agent Runtime 架构（PR #4A）的实际目录结构、账户归属与临时模式隔离、Main Graph + Observer Graph 职责划分、分层上下文组装（L1–L7）、医疗安全门禁与验证边界。

## 1. 架构定位与实际目录结构

HerbLens 采用 **Django 6 模块化单体（ASGI）+ SQLite + Pydantic AI（`pydantic-ai-slim[openai]==2.77.0`）**，不引入微服务、LangGraph、Pydantic Graph 或 Celery：

- **Django 6（应用与治理底座）**：自定义统一用户模型 `accounts.Account`（UUID `account_id`）、双模式 HTTP/ASGI 路由隔离、Fencing Token 并发原子写、原子化 `ChatContextItem` 受控落库、Observer 提案规则校验以及共享 Knowledge 权限治理。
- **Pydantic AI（Agent 执行底座）**：模型 Provider 适配、原生 Function Calling 循环、`run_stream_events()` 流式事件、`RunContext` 类型化依赖注入、`ProcessHistory` 非破坏性历史裁剪与 Pydantic v2 结构化输出校验。
- **Main Graph（在线对话图）**：默认进入 `GeneralAgent` 普通对话；支持意图触发或调用 `offer_tcm_consultation` 提议进入 `inquire-tree`，经用户确认后执行四阶段中医问诊，完成后自动回到普通对话并支持同一 `ChatSession` 开展多次独立问诊。
- **Observer Graph + 独立 Worker（异步上下文维护）**：在线对话仅追加 `ObserverJob(status='pending')`，绝不阻塞流式输出；由 `manage.py run_observer_worker` 进程外异步认领、按同会话 `turn_seq` 严格 FIFO 执行增量上下文提案，并经后端硬门禁审核后落库。

```text
herblens/
├── .env.example                           # 环境变量占位模板（含 HERBLENS_LLM_OBSERVER_MODEL）
├── requirements.txt                       # Django + PyYAML + pydantic-ai-slim[openai]==2.77.0 + uvicorn
├── backend/
│   ├── manage.py
│   ├── herblens_backend/
│   │   ├── settings.py                    # AUTH_USER_MODEL="accounts.Account" / ASGI / LOGGING 脱敏过滤
│   │   ├── logging_filters.py             # SensitivePayloadRedactionFilter（屏蔽密钥并清空请求体日志缓存）
│   │   ├── asgi.py & wsgi.py
│   │   └── urls.py                        # /health/ + /api/...
│   ├── accounts/                          # 统一账户与身份归属底座（PR #4A）
│   │   ├── models.py & migrations/        # Account（无密码 UUID）+ LoginIdentity（email/qq 双唯一约束）+ AccountPreference（L2）
│   │   └── tests.py
│   ├── knowledge/                         # 共享知识元数据与资产服务（保持 PR #3 零改动）
│   └── agent_runtime/                     # HerbLens 核心 Agent Runtime
│       ├── models.py & migrations/        # ChatSession / ChatTurn / ChatContextItem / ContextSourceLink / ConsultationArtifact / ObserverJob
│       ├── context_assembly.py            # 分层 ContextAssembler（分离 L1–L4 指令层与 L5–L7 数据层）
│       ├── model_provider.py              # 多角色模型配置（general / consultation / convergence / report / observer）
│       ├── dependencies.py                # 类型化 HerbLensDeps + 对话/四阶段生命周期枚举
│       ├── schemas.py                     # 阶段 3/4 问诊报告 Schema + Observer 增量提案 Schema + 多模态附件元数据协议
│       ├── safety.py                      # 服务端急危重白名单否定筛查、Skill 显式触发与提议确认/拒绝判定
│       ├── history.py                     # ProcessHistory 压缩与按需重读追踪 + 纯对话记录提取
│       ├── skill_loader.py                # 内嵌 Markdown Skill 加载与白名单防越权读取
│       ├── tools/                         # routing_tools / skill_tools / knowledge_tools / safety_tools
│       ├── agents/                        # general_agent / consultation_agent / convergence_agent / report_agent / observer_agent
│       ├── conversation_service.py        # MainGraphRunner（双模式共用核心引擎）+ ChatRuntimeService（正式账户持久化）
│       ├── temporary_service.py           # TemporaryChatService（0 落库、0 Observer、HMAC 签名防伪造临时对话）
│       ├── observer.py                    # Observer 提案审核执行器 + SQLite 原子认领/FIFO/超时恢复/重试 Worker
│       ├── management/commands/           # run_observer_worker（支持 --once 与常驻轮询）
│       ├── streaming.py & views.py & urls.py
│       └── tests.py / tests_runtime.py / tests_pr4a.py
├── knowledge/curated/piman/               # 首批已核验痞满 Markdown 知识（4 篇）
└── skills/inquire-tree/                   # 内置中医问诊 Skill（8 份 Markdown，保持零改写）
```

## 2. 分层 Context Assembly（L1–L7）与四类资产边界

`ContextAssembler` 严格区分 **Instructions（指令层 L1–L4）** 与 **Context Data（上下文数据层 L5–L7）**：

- **L1 System Instructions**：开发者固化的全局身份、不暴露内部实现、医疗急症优先与非临床诊断红线（最高优先级）。
- **L2 User Instructions**：`AccountPreference.user_instructions`（跨聊天生效的个人表达风格偏好，严禁突破 L1 红线）。
- **L3 Chat Instructions**：将当前会话 `status='active'` 的原子化 `ChatContextItem`（`goal`、`formal_decision`、`progress`、`todo`、`fact`、`user_preference`、`pending_discussion`、`open_issue`）分类渲染注入，明确要求不得把 `pending_discussion` 当作 `formal_decision`。
- **L4 Skill Instructions**：仅在 `active_skill` 激活时注入 `SKILL.md` 总入口与常驻 `safety-and-limits.md`，其余参考文件由 `read_skill_reference` 按需渐进读取。
- **L5 Long-Term Context Data**：预留独立的 `L5a`（普通个人长期记忆）与 `L5b`（已授权历史问诊精简摘要）只读插槽，在 PR #4A 中保持为空，留待 PR #4B 接入。
- **L6 Conversation History**：`ChatTurn` 对话序列与 `ModelMessage` 历史（经 `ProcessHistory` 压缩历史大体积工具返回并支持压缩后按需重读）。
- **L7 Knowledge Context**：通过 `KnowledgeRetrievalService` 按需检索的核验知识与文献定位（对远端模型自动阻断 `authorized_local` 原文全文外发）。

## 3. 正式账户模式 vs 无状态临时模式

1. **正式账户模式（需已认证且 `status='active'` 的 `Account`，未认证统一返回 `401`）**：
   - `GET /api/auth/session/`、`POST /api/auth/dev-login/`（仅 `DEBUG=True` 本地开发可用）与 `POST /api/auth/logout/`：基于标准 Django Session Auth（`sessionid`）接入开发期正式账户体验。
   - `GET / POST /api/sessions/`：按当前 `Account` 列出或创建会话（默认进入普通对话 `active_skill=""`）。
   - `GET /api/sessions/<session_id>/` 与 `GET /api/sessions/<session_id>/context/`：严格校验 `Account` 归属（跨账户访问返回 `404`），返回持久化的轮次、报告产物及带 `ContextSourceLink` 来源追溯的 `ChatContextItem`。
   - `GET / PATCH /api/preferences/`：读写当前 `Account` 的 L2 `user_instructions`。
   - `POST /api/chat/stream/`：Fencing Token 并发保护，流式完成后原子写入 `ChatTurn` 与 `ObserverJob(status='pending')`。
2. **无状态临时模式（`POST /api/chat/temporary/stream/`，无需登录）**：
   - **零持久化**：不创建 `Account`、`django_session`、`ChatSession`、`ChatTurn`、`ChatContextItem`、`ConsultationArtifact` 或 `ObserverJob`。
   - **防伪造验真**：入参白名单硬拒绝客户端直接提交 `messages`、`history`、`tool_return`、`citations` 或未签名状态；多轮衔接唯一信任服务端通过 `django.core.signing`（HMAC-SHA256 + 压缩 + 24h 有效期）签发的 `ephemeral_token`，篡改任意字节立即返回 `400`。
   - **多模态协议预留**：消息入参支持校验 `attachments` 元数据描述符（`kind` / `name` / `mime_type` / `size_bytes` / `attachment_ref`），本阶段不接入视觉模型、不落盘二进制内容。

## 4. 单次问诊急症隔离与 Observer Worker 运行

- **单次问诊急症作用域**：急危重信号（服务端白名单否定前筛或 `trigger_emergency_interrupt` 工具即时持久化）仅安全终止**当次问诊**（重置 `active_skill=""`、标记 `stage="emergency_interrupted"`、硬性拦截该次问诊生成报告），不会永久锁死整个 `ChatSession`；后续非急症普通对话及新的独立问诊均可正常进行并重新执行全套安全筛查。
- **Observer Worker 启动方式**：
  ```bash
  # 单次排空当前待处理任务（适合测试与定时调度）
  python backend/manage.py run_observer_worker --once

  # 常驻后台轮询运行
  python backend/manage.py run_observer_worker --poll-interval 2.0
  ```
  后端提案执行器硬性拦截任何试图以 `pending_discussion`（或非 `formal_decision` 动作）覆盖、替代、归档或删除已有活跃 `formal_decision` 的操作。

正式会话的浏览器写请求使用 Django CSRF 校验。前端先读取 `GET /api/auth/session/` 获取 CSRF Cookie，登录前后均使用当前令牌发送写请求。临时聊天继续使用无账户的独立入口。

读取仅限本地授权的文献全文后，整个会话仅可用本地模型续聊；临时令牌也保留这一限制。配置远端模型的 Observer 跳过这类会话。升级前已生成收束结果、报告或留有本地受限全文记录的会话，以及带历史的旧临时令牌，按本地模式续用。需要远端模型时可新建会话。

### 从共享知识试点升级

共享知识试点使用 Django 默认用户表，本版使用 UUID 账户。已执行过旧版迁移的 SQLite 库不能直接在本版运行 migrate。保留原库及媒体目录，给新版设置环境变量 HERBLENS_DB_PATH，指向另一个全新 SQLite 文件，再执行 migrate。仅使用仓库试点资料时，可随后执行 seed_piman_pilot。有自定义知识条目时，在旧版环境用 Django 的 dumpdata knowledge 导出，再用新版的 loaddata 导入空知识表，并核对条目、关联和授权文献的本地文件。原账户和管理日志仍保存在旧库，账户映射需要单独处理。

## 5. 当前验证状态与后续路线图

- **PR #4A 自动化测试**：`accounts`、`knowledge`、`agent_runtime` 共 45 项确定性测试全部通过（0 API 费用）。
- **后续分期计划**：
  1. **轻量前端 PR（Vue 3 初版）**：对接普通聊天、流式输出、Skill 提议确认、报告查看导出与临时模式。
  2. **PR #4B（长期记忆与健康档案）**：先独立实测 `SqliteMemoryStore` 兼容性，再接入普通 Memory、纵向 `ConsultationRecord`、健康授权开关与两阶段删除清理。
  3. **PR #5（完整账户认证与生命周期）**：邮箱验证码登录、JWT 多设备会话、QQ OAuth 预留、ZIP 数据导出与账户注销擦除。
