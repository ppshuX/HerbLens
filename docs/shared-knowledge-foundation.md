# HerbLens Agent Runtime & Shared Knowledge 架构说明

本文记录 HerbLens 共享知识体系底座（PR #3）及正式引入 **Pydantic AI** Agent Framework（PR #4）后的实际目录结构、模块边界、模型配置、流式接口、会话历史管理与当前验证状态。

## 1. 架构定位与实际目录结构

HerbLens 采用 **Django 6 模块化单体（ASGI）+ Pydantic AI（`pydantic-ai-slim[openai]==2.77.0`）**，不引入微服务、LangGraph、Pydantic Graph 或 Celery：

- **Django 6（应用后端）**：HTTP/ASGI 路由、SSE 流式响应、会话持久化（`ChatSession` / `ConsultationArtifact`）、并发锁、Knowledge 元数据与权限治理。
- **Pydantic AI（Agent Framework）**：模型 Provider 适配、原生 Function Calling 循环、`run_stream_events()` 流式事件、`RunContext` 类型化依赖注入、`ProcessHistory` 上下文裁剪、`ModelMessagesTypeAdapter` 历史序列化、Pydantic v2 结构化输出校验与重试。
- **Markdown Skills（专业方法论）**：`skills/inquire-tree/` 保持零改写，通过动态 `@agent.instructions` 注入总入口与常驻安全边界，通过白名单工具 `read_skill_reference` 渐进式按需读取参考文件。
- **Shared Knowledge（共享知识资产）**：`backend/knowledge/` 与 `agent_runtime/knowledge_retrieval/` 独立于 Agent Framework，通过 `FunctionToolset` 暴露给模型。

```text
herblens/
├── .env.example                           # 环境变量占位模板（不含任何真实密钥）
├── requirements.txt                       # Django + PyYAML + pydantic-ai-slim[openai]==2.77.0 + uvicorn
├── backend/
│   ├── manage.py
│   ├── herblens_backend/
│   │   ├── settings.py                    # ASGI_APPLICATION / SQLite / SKILLS_DIR / KNOWLEDGE_CURATED_DIR
│   │   ├── asgi.py                        # ASGI 入口（uvicorn 流式接口运行必备）
│   │   ├── wsgi.py
│   │   └── urls.py                        # /health/ + /api/chat/stream/ + /api/sessions/<session_id>/
│   ├── knowledge/                         # 共享知识元数据与资产服务（独立于 Agent Framework）
│   │   ├── models.py                      # Topic / Document / KnowledgeEntry / KnowledgeSourceLink
│   │   ├── migrations/
│   │   ├── services/                      # 原始文献存储去重 + Curated Markdown 加载同步
│   │   └── management/commands/           # seed_piman_pilot（幂等导入痞满试点）
│   └── agent_runtime/                     # 基于 Pydantic AI 的正式 Agent Runtime
│       ├── models.py & migrations/        # ChatSession（含版本与并发锁）+ ConsultationArtifact
│       ├── model_provider.py              # 统一环境变量模型配置（openai_compatible / deepseek / ollama）
│       ├── dependencies.py                # 类型化 HerbLensDeps + 四阶段枚举 ConsultationStage
│       ├── schemas.py                     # Stage 3 ConvergenceAssessment + Stage 4 ConsultationReport（7 模块）
│       ├── safety.py                      # 独立服务端医疗安全硬门禁与用户主动停止检测
│       ├── history.py                     # ProcessHistory 上下文裁剪（不删库内原始记录）+ 脱敏对话提取
│       ├── skill_loader.py                # 嵌入式 Skill 加载与白名单防越权读取适配器
│       ├── tools/                         # skill_tools / knowledge_tools / safety_tools（FunctionToolset）
│       ├── agents/                        # consultation_agent（阶段1-2）/ convergence_agent（阶段3）/ report_agent（阶段4）
│       ├── conversation_service.py        # 四阶段状态机、并发保护、run_stream_events()、安全门禁与持久化
│       ├── streaming.py                   # SSE 帧编码、脱敏进度文案、ThinkingPart 屏蔽与异常脱敏
│       ├── views.py & urls.py             # Django ASGI 异步 SSE 与会话查询接口
│       ├── knowledge_retrieval/           # 统一检索契约与可替换 Backend（完整保留自 PR #3）
│       ├── tests.py & tests_runtime.py    # 自动化确定性测试（FunctionModel，0 API 费用）
│       └── smoke_live_llm.py              # 可选真实模型冒烟脚本（不随 CI 自动执行）
├── knowledge/curated/piman/               # 首批已核验痞满 Markdown 知识（4 篇）
└── skills/inquire-tree/                   # 真实中医问诊 Skill（8 份 Markdown，未做简化改写）
```

原始文献二进制/全文文件仅在确认合法本地保存权限后写入 Django `MEDIA_ROOT/knowledge/documents/`（已在 `.gitignore` 排除）。

## 2. 数据模型、分级索引与统一检索边界

- **知识模型**：`Topic`、`Document`、`KnowledgeEntry`、`KnowledgeSourceLink` 保持 PR #3 的正交权限、分级索引与 SHA-256 去重规则。
- **分级索引强约束**：默认检索仅返回 `review_status in (source_verified, expert_reviewed)` 且 `index_status in (priority_indexed, indexed)` 条目；Agent 工具层始终经由 `KnowledgeRetrievalService`（通过 `sync_to_async` 避免阻塞 ASGI 事件循环）访问，绝不绕过权限与分级门禁。
- **检索命中 ≠ 证据充分**：知识工具返回条目版本、核验状态与原文定位供模型审慎对照，绝不向前端暴露 `internal_score`、`BM25`、`mvp_keyword`、后端名或候选总数。
- **未来 RAG 演进**：后续新增 `HybridRagBackend(RetrievalBackend)` 即可，无需改动 `KnowledgeRetrievalService`、Pydantic AI Toolsets 或任何 Markdown Skill。

## 3. 四阶段问诊执行、上下文管理与医疗安全硬门禁

1. **阶段 1（开场）→ 阶段 2（动态问诊）**：由 `consultation_agent` 通过 `run_stream_events()` 执行完整工具循环，动态 `@agent.instructions` 注入 `SKILL.md` + 常驻 `safety-and-limits.md` + 会话阶段与已加载参考清单（不重复写入 `message_history`）。
2. **阶段 3（独立收束判断）**：由 `convergence_agent` 读取 `diagnosis-method.md` 对脱敏完整对话进行综合分析，必要时调用共享知识工具复核鉴别依据，产出独立结构化 `ConvergenceAssessment`。若存在重要且可取得的信息缺口且用户未要求提前停止，则输出 `decision="need_more_inquiry"` 返回阶段 2 补充追问。
3. **阶段 4（独立结构化报告生成）**：由 `report_agent` 读取 `report-template.md`，仅接收脱敏对话记录与已完成的阶段 3 `ConvergenceAssessment`（**不重新诊断**），输出通过 Pydantic v2 校验的 7 模块 `ConsultationReport`（附 Markdown 渲染）并落库 `ConsultationArtifact`。
4. **原始历史与上下文裁剪分离**：`ChatSession.messages_json` 始终通过 `ModelMessagesTypeAdapter` 追加保存完整未裁剪原始记录；模型调用前经 Pydantic AI `ProcessHistory` 将历史轮次中过大的 Skill/知识工具返回值压缩为摘要占位，防止上下文膨胀。
5. **医疗安全硬门禁**：服务端在模型调用前执行独立的保守急危重规则筛查（支持同子句否定列表识别），模型亦可调用 `trigger_emergency_interrupt`。一旦 `emergency_triggered=True` 落库，服务端硬门禁永久阻止该会话进入阶段 3/4 生成常规问诊报告。*注意：服务端确定性规则仅为保守安全兜底，不等同经临床验证的完整急症分诊系统。*

## 4. 模型配置与 ASGI SSE 接口

### 4.1 环境变量配置（参考 `.env.example`）

- `HERBLENS_LLM_PROVIDER`：`openai_compatible` | `deepseek` | `ollama`（当 `base_url` 指向 `api.deepseek.com` 时自动选用内置 `DeepSeekProvider` 以适配 DeepSeek 思考模式与工具调用约束）。
- `HERBLENS_LLM_BASE_URL`、`HERBLENS_LLM_API_KEY`、`HERBLENS_LLM_MODEL`（另支持 `HERBLENS_LLM_CONVERGENCE_MODEL`、`HERBLENS_LLM_REPORT_MODEL` 独立覆盖）。
- `HERBLENS_LLM_MAX_TOKENS`、`HERBLENS_LLM_TIMEOUT_SECONDS`、`HERBLENS_LLM_TEMPERATURE`。
- 禁止将真实 API Key 写入源码、文档或 Git 提交。

### 4.2 本地 ASGI 运行与接口约定

```bash
python backend/manage.py migrate
python backend/manage.py seed_piman_pilot
uvicorn herblens_backend.asgi:application --app-dir backend --host 127.0.0.1 --port 8000
```

- **`POST /api/chat/stream/`**（`text/event-stream; charset=utf-8`）：
  - 请求体：`{"session_id": "...", "message": "...", "skill_name": "inquire-tree", "request_convergence": false, "generate_report": false, "stop_consultation": false, "force_report": false}`
  - SSE 事件：`status`（脱敏进度文案）、`delta`（流式正文，屏蔽 `ThinkingPart`）、`report`（校验通过的结构化报告及 Markdown）、`done`（阶段/中断/引用元数据）、`error`（脱敏安全错误码与文案）。
  - 并发保护：同一 `session_id` 在上一轮尚未结束时并发提交返回 `409 Conflict`（`session_busy`），防止覆盖历史消息。
- **`GET /api/sessions/<session_id>/`**：返回持久化的阶段、版本、消息数、已加载参考文件、引用、阶段 3 收束结果、安全中断状态及报告列表。

## 5. 当前实现与验证边界（诚实区分）

- **已实现并通过确定性自动化测试（`FunctionModel`，26/26 通过）**：模型配置与密钥脱敏、严格入参校验与未知 Skill 防护、真实 `inquire-tree` 加载与白名单防越权、共享知识检索与分级索引隔离、双分支虚构病例（湿热 vs 饮食内停）完整四阶段与阶段 3→2 回环、阶段 4→3 收束档位对齐护栏、`HistoryProcessor` 非破坏性裁剪、`ThinkingPart` 屏蔽、服务端（含非否定成语对抗校验）与模型双层急危重硬中断、用户主动停止、会话隔离、带持有时间戳校验的并发锁 `409` 保护与错误脱敏。
- **已通过可选真实模型冒烟测试（`deepseek-flash` via `DeepSeekProvider`）**：实测跑通病例 A（湿热方向）、病例 B（饮食积滞动态分叉）与急危重中断三条真实链路（`0` 错误，渐进加载全部 6 份参考文件，真实检索命中并收集 11 条痞满共识出处，独立完成阶段 3 收束与阶段 4 七模块报告校验，望/闻/切诊均诚实标注未取得，急危重中断 `0` 常规报告）。*单次完整 3 病例 10+ 轮思考模型调用耗时约 235s，说明生产接入思考模型时需合理控制思考预算或选用低延迟非思考档位。*
- **尚未实现 / 未来计划**：Vue 3 对话与报告前端、Embedding / Hybrid RAG 检索后端、非痞满病种知识沉淀、中医临床专家正式审核（当前痞满条目仍为 `source_verified`，非 `expert_reviewed`）、Magpie + 腾讯内网 Hy3 渠道兼容核验（尚未实测协议与原生工具调用能力，不标记为已支持）。
