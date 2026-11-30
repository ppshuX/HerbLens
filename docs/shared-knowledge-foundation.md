# HerbLens Agent Runtime & Shared Knowledge 架构说明

本文记录 HerbLens 共享知识体系底座（PR #3）及正式引入 **Pydantic AI** Agent Framework（PR #4）后的实际目录结构、模块边界、权限与安全护栏、模型配置、流式接口与当前验证状态。

## 1. 架构定位与实际目录结构

HerbLens 采用 **Django 6 模块化单体（ASGI）+ Pydantic AI（`pydantic-ai-slim[openai]==2.77.0`）**，不引入微服务、LangGraph、Pydantic Graph 或 Celery：

- **Django 6（应用后端）**：HTTP/ASGI 路由、服务端签发会话与归属校验（`owner_key`）、SSE 流式响应、会话持久化（`ChatSession` / `ConsultationArtifact`）、Fencing Token 并发锁与原子事务、Knowledge 元数据与权限治理。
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
│   │   └── urls.py                        # /health/ + /api/sessions/ + /api/sessions/<id>/ + /api/chat/stream/
│   ├── knowledge/                         # 共享知识元数据与资产服务（独立于 Agent Framework）
│   │   ├── models.py                      # Topic / Document / KnowledgeEntry / KnowledgeSourceLink
│   │   ├── migrations/
│   │   ├── services/                      # 原始文献存储去重 + Curated Markdown 加载同步
│   │   └── management/commands/           # seed_piman_pilot（幂等导入痞满试点）
│   └── agent_runtime/                     # 基于 Pydantic AI 的正式 Agent Runtime
│       ├── models.py & migrations/        # ChatSession（含 owner_key 与 lock_token）+ ConsultationArtifact
│       ├── model_provider.py              # 统一环境变量模型配置与本地/远端模型目的地识别
│       ├── dependencies.py                # 类型化 HerbLensDeps + 四阶段枚举 ConsultationStage
│       ├── schemas.py                     # Stage 3 ConvergenceAssessment（证据锚定）+ Stage 4 ReportNarrativeFields / ConsultationReport
│       ├── safety.py                      # 独立服务端急危重白名单否定筛查与用户停止/报告意图判定
│       ├── history.py                     # ProcessHistory 非破坏性裁剪（记录被压缩文件允许按需重读）+ 纯对话提取
│       ├── skill_loader.py                # 嵌入式 Skill 加载与白名单防越权读取适配器
│       ├── tools/                         # skill_tools / knowledge_tools / safety_tools（FunctionToolset）
│       ├── agents/                        # consultation_agent（阶段1-2）/ convergence_agent（阶段3）/ report_agent（阶段4事实栏目）
│       ├── conversation_service.py        # 会话归属、Fencing 原子写、急症即时持久化、四阶段执行与证据护栏
│       ├── streaming.py                   # SSE 帧编码、进度文案、ThinkingPart 屏蔽与异常安全映射
│       ├── views.py & urls.py             # Django ASGI 异步会话签发、SSE 流式与归属查询接口
│       ├── knowledge_retrieval/           # 统一检索契约与可替换 Backend（完整保留自 PR #3）
│       ├── tests.py & tests_runtime.py    # 自动化确定性测试（FunctionModel，0 API 费用）
│       └── smoke_live_llm.py              # 可选真实模型冒烟脚本（不随 CI 自动执行）
├── knowledge/curated/piman/               # 首批已核验痞满 Markdown 知识（4 篇）
└── skills/inquire-tree/                   # 真实中医问诊 Skill（8 份 Markdown，未做简化改写）
```

原始文献二进制/全文文件仅在确认合法本地保存权限后写入 Django `MEDIA_ROOT/knowledge/documents/`（已在 `.gitignore` 排除）。

## 2. 数据模型、分级索引与文献外发策略

- **知识模型**：`Topic`、`Document`、`KnowledgeEntry`、`KnowledgeSourceLink` 保持 PR #3 的正交权限、分级索引与 SHA-256 去重规则。
- **分级索引强约束**：默认检索仅返回 `review_status in (source_verified, expert_reviewed)` 且 `index_status in (priority_indexed, indexed)` 条目；Agent 工具层始终经由 `KnowledgeRetrievalService`（通过 `sync_to_async` 避免阻塞 ASGI 事件循环）访问，绝不绕过权限与分级门禁。
- **本地文献授权与模型目的地边界**：
  - `public_domain` 文献允许按需返回本地原文；
  - `authorized_local`（仅限本地保存与内部检索）文献**仅当模型明确运行于本地回环地址（如本地 Ollama）时才允许读取本地原文**；当配置远端模型供应商（如 DeepSeek、公网 OpenAI 兼容接口）时，`get_source_document` 自动阻止外发本地全文，仅返回获准使用的书目、版本与出处定位信息。
- **检索命中 ≠ 证据充分**：知识工具绝不向前端暴露 `internal_score`、`BM25`、`mvp_keyword`、后端名或候选总数。
- **未来 RAG 演进**：后续新增 `HybridRagBackend(RetrievalBackend)` 即可，无需改动 `KnowledgeRetrievalService`、Pydantic AI Toolsets 或任何 Markdown Skill。

## 3. 四阶段问诊执行、上下文管理与医疗安全硬门禁

1. **阶段 1（开场）→ 阶段 2（动态问诊）**：由 `consultation_agent` 通过 `run_stream_events()` 执行完整工具循环，动态 `@agent.instructions` 注入 `SKILL.md` + 常驻 `safety-and-limits.md` + 会话阶段与已加载参考清单（不重复写入 `message_history`）。
2. **阶段 3（独立收束判断与出处锚定）**：由 `convergence_agent` 读取 `diagnosis-method.md` 对纯对话记录进行综合分析，产出 `ConvergenceAssessment`。服务端随后执行 `ground_convergence_assessment()`：**每一条 `professional_references` 必须能回链到本会话实际检索取得的证据**，未查阅或虚构的出处一律剔除；若本会话未查阅到本地核验出处，则强制 `professional_references=[]`、补写缺乏专业依据的局限说明并禁止输出「倾向性相对明确」。存在重要且可取得缺口且用户未提前停止时，返回阶段 2 补充追问。
3. **阶段 4（独立结构化报告呈现）**：`report_agent` 仅输出 `ReportNarrativeFields`（第一至第五模块事实记录及安全提示）；第六、七模块（关键事实、待核实事项、收束情况及完整辨证倾向分析、专业依据与局限）由服务端直接复用已校验的阶段 3 `ConvergenceAssessment` 组装为 `ConsultationReport`，结构上杜绝阶段 4 改写结论或伪造出处。
4. **原始历史、上下文裁剪与重读机制**：
   - `ChatSession.messages_json` 始终通过 `ModelMessagesTypeAdapter` 追加保存完整未裁剪原始记录；
   - `ProcessHistory` 在模型调用前将较早轮次过大的 Skill/知识工具返回值压缩为摘要，并把被压缩的 Skill 文件名记录至 `compacted_references`；同轮重复读取仍去重，但跨轮已被压缩出上下文的参考文件允许按需重新读取完整正文。
   - **关于对话文本的诚实说明**：`extract_dialogue_transcript()` 仅剔除内部工具载荷与思考内容，**逐字保留用户原始发言，尚未实现自动 PII/PHI 隐私脱敏**；接入真实用户健康信息前，必须在首次模型调用前补齐授权提示、最小化/脱敏处理与明确的数据保存范围说明。
5. **医疗安全硬门禁与即时持久化**：
   - 服务端在模型调用前执行保守的急危重规则筛查，否定判定采用严格症状列表白名单（如「没有发烧呕血黑便」不误杀，「没有诱因就呕血」「没有发烧就是喘不过气」均按安全兜底触发中断）。
   - 模型调用 `trigger_emergency_interrupt` 工具时，**工具内部立即以 Fencing Token 持久化 `stage=emergency_interrupted` 与 `emergency_triggered=True` 到数据库**，且流式主循环检测到中断后立即终止常规输出并发送确定性就医安全提示；即便后续模型请求超时/失败或客户端断连，中断状态也不会丢失，且永久硬阻止常规报告生成。
   - 明确否定优先于关键词子串（「先别生成报告，请继续问」「我不想结束问诊」不会被误判为同意出报告或停止）；会话进入 `stopped_by_user` 后，普通寒暄消息不再盲目触发问诊模型。
   - *诚实局限：服务端确定性规则仅为保守安全兜底，不等同经临床验证的完整急症分诊系统，措辞仍待临床专业人员复核。*

## 4. 会话归属、并发 Fencing、模型配置与 ASGI SSE 接口

### 4.1 环境变量配置（参考 `.env.example`）

- `HERBLENS_LLM_PROVIDER`：`openai_compatible` | `deepseek` | `ollama`（当 `base_url` 指向 `api.deepseek.com` 时自动选用内置 `DeepSeekProvider`）。
- `HERBLENS_LLM_BASE_URL`、`HERBLENS_LLM_API_KEY`、`HERBLENS_LLM_MODEL`（另支持 `HERBLENS_LLM_CONVERGENCE_MODEL`、`HERBLENS_LLM_REPORT_MODEL` 独立覆盖）。
- 禁止将真实 API Key 写入源码、文档或 Git 提交。

### 4.2 本地 ASGI 运行与接口约定

```bash
python backend/manage.py migrate
python backend/manage.py seed_piman_pilot
uvicorn herblens_backend.asgi:application --app-dir backend --host 127.0.0.1 --port 8000
```

- **服务端签发与归属校验**：每个会话通过 `owner_key` 绑定当前已登录 Django 用户（`user:<pk>`）或匿名浏览器 Django 会话（`anon:<session_key>`）。读写接口执行同一归属校验，未持有归属权的客户端访问已有 `session_id` 或传入未知 `session_id` 统一返回 `404`。
- **`POST /api/sessions/`**（`201 Created`）：由服务端签发不可预测的 `session_id`（`cs-<urlsafe>`）并绑定当前请求归属。
- **`POST /api/chat/stream/`**（`text/event-stream; charset=utf-8`）：
  - 请求体：`{"session_id": "可选，省略则由服务端签发", "message": "...", "skill_name": "inquire-tree", "request_convergence": false, "generate_report": false, "stop_consultation": false, "force_report": false}`；响应头附带 `X-HerbLens-Session-Id`。
  - SSE 事件：`status`、`delta`（屏蔽 `ThinkingPart`）、`report`、`done`、`error`（屏蔽密钥与堆栈）。
  - 并发与过期锁 Fencing 保护：每次获取锁签发唯一 `lock_token`，同会话并发提交返回 `409 Conflict`（`session_busy`）；所有状态写入、锁释放以及「创建 `ConsultationArtifact` + 更新最终阶段」原子事务均校验 `lock_token`，过期被接管的慢请求无法覆盖新历史或写入脏报告。
- **`GET /api/sessions/<session_id>/`**：仅向归属方返回持久化的阶段、版本、消息数、已加载参考文件、引用、阶段 3 收束结果、安全中断状态及报告列表。

## 5. 当前实现与验证边界（诚实区分）

- **已实现并通过确定性自动化测试（`FunctionModel`，0 API 费用）**：覆盖 PR #3 全部知识与检索测试，以及服务端签发会话与跨客户端/跨用户归属隔离、急症工具即时持久化（含后续模型失败/超时/客户端断连）、成对临床否定与肯定症状回归、阶段 3 零出处与伪造出处拦截、阶段 4 禁止改写阶段 3 结论、`authorized_local` 文献远端外发阻断、否定意图优先（「先别生成报告」「我不想结束问诊」）与已停止会话禁调模型、`HistoryProcessor` 压缩后按需重读 Skill 原文、过期锁 Fencing 写入与原子报告事务防护等全部用例。
- **此前可选真实模型冒烟测试记录（`deepseek-flash` via `DeepSeekProvider`）**：在 `b3da995` 上执行过一次双病例分叉与急危重中断实测（0 错误，耗时 235.41s）；**本轮安全/权限/报告结构重构后的新提交未重跑付费远端模型**，需后续按需复验。
- **尚未实现 / 未来计划**：Vue 3 对话与报告前端、真实用户上线前的 PII 隐私脱敏与明确知情授权流程、Embedding / Hybrid RAG 检索后端、非痞满病种知识沉淀、中医临床专家正式审阅（当前痞满条目仍为 `source_verified`）以及 Magpie + 腾讯内网 Hy3 兼容核验。
