window.ATLAS_DATA = {
  baselineFile: "concept-baseline.md",
  repositoryBaselineUrl: "https://github.com/ppshuX/HerbLens/blob/master/docs/concept-baseline.md",

  views: [
    { id: "blueprint", label: "全景" },
    { id: "concepts", label: "概念" },
    { id: "architecture", label: "架构" },
    { id: "decisions", label: "决策" },
    { id: "research", label: "研究" }
  ],

  chapters: {
    "reading": "§0 阅读说明与依据",
    "vision": "§1 项目愿景与产品定位",
    "requirements": "§2 原始课题要求",
    "experience": "§3 产品体验与系统边界",
    "architecture": "§4 概念架构与信息流",
    "dictionary": "§4.1 概念字典",
    "skills": "§5 内置 Skill",
    "skill-design": "§5.1 Skill 设计原则",
    "skill-contract": "§5.2 外部契约",
    "skill-outputs": "§5.3 已讨论的任务与产物",
    "method-research": "§5.4 Skill 的研发方法",
    "runtime": "§6 轻量 Agent 与运行方式",
    "context-observer": "§6.1 分层上下文、双模式与异步 Observer",
    "artifacts": "§7 Output：对话 + 预定义产物",
    "knowledge": "§8 知识体系与可信检索",
    "knowledge-kinds": "§8.1 方法与事实分离",
    "knowledge-structure": "§8.2 混合知识库",
    "retrieval": "§8.3 本地优先 + 可信外部补充",
    "citations": "§8.4 观点级引用与原文溯源",
    "quality-engineering": "§8.5 检索质量工程与人工数据飞轮",
    "recognition": "§9 基础模型与中药材识别",
    "safety": "§10 医疗安全、数据与合规边界",
    "research": "§11 研究主线与候选实验",
    "rq1": "§11 RQ1：如何让任务执行更专业？",
    "rq2": "§11 RQ2：如何让回答更可靠、更有依据？",
    "decisions": "§12 现行设计决策",
    "tradeoffs": "§13 设计剪枝",
    "open-questions": "§14 待研究与待决定事项",
    "research-plan": "§15 调研计划与第一批研究任务",
    "atlas": "§16 HerbLens Atlas 设计",
    "maintenance": "§17 长期协作维护",
    "schedule": "§18 学校时间安排对齐",
    "handoff": "§19 下一步验收"
  },

  tasks: {
    consult: {
      id: "task:consult", kind: "task", title: "中医问诊", sub: "课题硬性任务 · RQ1 原型已跑通",
      bpNodes: ["t_consult", "entry", "agent", "skill", "rag", "output"],
      bpEdges: ["e_in_consult", "e_entry_agent", "e_agent_skill", "e_agent_rag", "e_skill_out", "e_rag_out"],
      scenario: "用户显式触发或确认问诊提议后，由内置 inquire-tree 四阶段引擎开展动态采症、独立收束评估与共享知识核对，最终在 ReportDrawer 交付 7 模块问诊参考报告并回到普通对话。",
      io: "输入：自然语言自述 / 相关材料 → 输出：SSE 流式解释 + 7 模块问诊报告（.md / .json）",
      boundary: "已完成端到端工程联调，临床有效性待专业审核；不替代真实望闻问切，绝不冒充执业医师病历。",
      archTarget: { mech: "routing", caseId: "consult" },
      rels: [
        { verb: "核心方法", id: "concept:skill" },
        { verb: "研究主线", id: "rq:rq1" },
        { verb: "关键决策", id: "dec:D05" }
      ],
      source: "skill-outputs"
    },
    qa: {
      id: "task:qa", kind: "task", title: "中医药知识问答", sub: "课题硬性任务 · GeneralAgent 按需 RAG",
      bpNodes: ["t_qa", "entry", "agent", "rag", "output"],
      bpEdges: ["e_in_qa", "e_entry_agent", "e_agent_rag", "e_rag_out"],
      scenario: "GeneralAgent 默认承接日常与专业提问，直接调用共享 KnowledgeRetrievalService 检索本地核验条目（痞满试点已落地），无需强行加载重型问诊 Skill。",
      io: "输入：术语、药材或方剂问题 → 输出：锚定共享知识库原文的带出处解释",
      boundary: "医学专业事实须有可核查出处，受限全文严禁发往远端模型；普通闲聊不伪造引用。",
      archTarget: { mech: "evidence", caseId: "sufficient" },
      rels: [
        { verb: "核心检索", id: "concept:rag" },
        { verb: "引用标准", id: "concept:citation" },
        { verb: "关键决策", id: "dec:D04" }
      ],
      source: "experience"
    },
    lit: {
      id: "task:lit", kind: "task", title: "医学文献问答", sub: "课题硬性任务 · RQ2 重点场景",
      bpNodes: ["t_lit", "entry", "agent", "rag", "output"],
      bpEdges: ["e_in_lit", "e_entry_agent", "e_agent_rag", "e_rag_out"],
      scenario: "本地共享知识库优先检索并执行 authorized_local 防外发门禁；证据不足时诚实说明依据缺口，白名单脱敏外部补证留待 RQ2 后续实验接入。",
      io: "输入：医学研究问题 / 论文材料 → 输出：综合证据解释 + 原文位置与局限说明",
      boundary: "检索命中或来源权威均不等于必然支持当前观点；证据不足时如实声明局限，绝不编造文献或结论。",
      archTarget: { mech: "evidence", caseId: "insufficient" },
      rels: [
        { verb: "证据核验", id: "concept:evidence" },
        { verb: "研究主线", id: "rq:rq2" },
        { verb: "关键决策", id: "dec:D15" }
      ],
      source: "retrieval"
    },
    herb: {
      id: "task:herb", kind: "task", title: "中药材识别", sub: "课题硬性任务 · 已预留多模态附件协议",
      bpNodes: ["t_herb", "entry", "agent", "tool", "rag", "output"],
      bpEdges: ["e_in_herb", "e_entry_agent", "e_agent_tool", "e_agent_rag", "e_tool_out", "e_rag_out"],
      scenario: "后端已预留 attachments 元数据描述符协议；待许可样图与视觉接口实测后，由 Agent 调用成熟视觉工具取得候选与特征，再查鉴别知识交叉核对。",
      io: "输入：药材照片 + 必要描述 → 输出：候选名称、观察特征、出处与识别局限",
      boundary: "本阶段暂未接入视觉模型；图像识别候选绝不能确认实物身份或可安全服用，近似/模糊明确提示局限。",
      archTarget: { mech: "routing", caseId: "chat" },
      rels: [
        { verb: "受控接口", id: "concept:tool" },
        { verb: "安全红线", id: "concept:safety" },
        { verb: "关键决策", id: "dec:D19" }
      ],
      source: "recognition"
    }
  },

  conceptLanes: [
    { num: "01", title: "交互与任务", en: "INTERACTION & TASK", items: ["conversation", "message", "task", "artifact"] },
    { num: "02", title: "推理与协调", en: "REASONING & CORE", items: ["agent", "llm", "context"] },
    { num: "03", title: "方法与执行", en: "METHOD & EXECUTION", items: ["skill", "capability", "tool"] },
    { num: "04", title: "知识与证据", en: "KNOWLEDGE & PROOF", items: ["kb", "rag", "evidence", "citation"] }
  ],

  concepts: {
    conversation: {
      id: "concept:conversation", bpNode: "entry", kind: "concept", name: "Conversation", zh: "会话空间", role: "正式持久化 / 无痕临时双模式",
      def: "用户与助手交流的统一空间：正式账户模式对应持久化 ChatSession（按 Account 隔离、支持多次独立问诊），无痕临时模式走 0 落库无状态通道（经 HMAC 签名 ephemeral_token 续聊）。",
      duty: "维护自然对话连续性，并在默认普通对话与多次独立专业问诊之间平滑切换。",
      pitfall: "单次问诊触发急症中断仅终止当次问诊，不会锁死整个会话；无痕临时模式严格 0 落库、0 Observer。",
      rels: [{ verb: "包含", id: "concept:message" }, { verb: "承载", id: "concept:task" }, { verb: "组装来源", id: "concept:context" }],
      decisions: ["dec:D02", "dec:D04"], source: "dictionary"
    },
    message: {
      id: "concept:message", bpNode: "output", kind: "concept", name: "Message", zh: "单轮消息", role: "SSE 流式回复与内联摘要",
      def: "一轮对话中的输入或输出（正式模式落库为 ChatTurn），承载 SSE 流式文本、问诊提议卡片、内联报告结论摘要、引用溯源与附件元数据。",
      duty: "作为所有交互的默认媒介，轻巧自然，不要求每条回答都生成独立文档。",
      rels: [{ verb: "属于", id: "concept:conversation" }, { verb: "伴生交付", id: "concept:artifact" }, { verb: "携带", id: "concept:citation" }],
      decisions: ["dec:D11"], source: "dictionary"
    },
    task: {
      id: "concept:task", bpNode: "agent", kind: "concept", name: "Task", zh: "专业任务实例", role: "单次独立问诊生命周期",
      def: "一次具体的专业任务实例（如一次独立的中医问诊），可跨多轮动态采症并由阶段 3/4 独立收束产出报告，完成后自动回到普通对话。",
      duty: "在同一会话内隔离每次问诊的状态与安全作用域，不锁死整个会话也不引入重型任务调度平台。",
      pitfall: "Task 是一次具体执行实例，≠ 可复用的专业方法论 Skill；急症中断仅作用于当次问诊实例。",
      rels: [{ verb: "遵循方法", id: "concept:skill" }, { verb: "交付", id: "concept:artifact" }, { verb: "运行于", id: "concept:conversation" }],
      decisions: ["dec:D10"], source: "runtime"
    },
    artifact: {
      id: "concept:artifact", bpNode: "output", kind: "concept", name: "Artifact", zh: "预定义产物", role: "7 模块问诊报告（.md / .json）",
      def: "专业任务的独立交付产物：已在 master 落地 ConsultationArtifact（7 模块中医问诊参考报告），在 ReportDrawer 中置顶高亮核心倾向结论，并支持复制与 .md/.json 导出。",
      duty: "阶段 3 锁定辨证倾向与判断局限，阶段 4 严格沿用结论渲染其余模块，程序校验结构而不重新推断。",
      pitfall: "不建通用文档编辑器；医疗产物默认私有，跨问诊复用留待 PR #4B 授权控制，绝不冒充医生病历。",
      rels: [{ verb: "产出自", id: "concept:task" }, { verb: "模板约束", id: "concept:skill" }, { verb: "隐私边界", id: "concept:safety" }],
      decisions: ["dec:D11", "dec:D12"], source: "artifacts"
    },
    agent: {
      id: "concept:agent", bpNode: "agent", pivot: true, kind: "concept", name: "Agent", zh: "Pydantic AI 核心", role: "Main Graph 编排 · 异步 Observer",
      def: "基于 Pydantic AI 与 Django 6 构建的受控执行体系：在线 Main Graph 由 GeneralAgent 与问诊各阶段专责 Agent 协同，后台由独立 Observer Worker 异步维护会话原子事实。",
      duty: "在轻量化模块单体内完成意图理解、按需提议/加载内置 Skill、受控工具调用与流式交付。",
      pitfall: "不引入 LangGraph / Celery 等重型编排；Agent 不是无限权限自主执行者，全部工具受白名单限权。",
      rels: [{ verb: "按需加载", id: "concept:skill" }, { verb: "按需触发", id: "concept:rag" }, { verb: "依赖推理", id: "concept:llm" }],
      decisions: ["dec:D03", "dec:D08"], source: "runtime"
    },
    llm: {
      id: "concept:llm", bpNode: "agent", kind: "concept", name: "LLM", zh: "多角色推理引擎", role: "按角色配置 · 非事实权威",
      def: "通过 model_provider 按角色解耦（general / consultation / convergence / report / observer），负责自然语言理解、结构化收束与清晰表达。",
      duty: "作为可替换的基础推理引擎，默认上限 8192 tokens 以兼容思考型模型输出，与知识资产和评测集解耦。",
      pitfall: "LLM 绝不是可核查医学事实权威！读取 authorized_local 受限文献后自动锁定本地模型，防止向远端外发。",
      rels: [{ verb: "驱动", id: "concept:agent" }, { verb: "接收输入", id: "concept:context" }, { verb: "消费证据", id: "concept:rag" }],
      decisions: ["dec:D14", "dec:D18"], source: "dictionary"
    },
    context: {
      id: "concept:context", bpNode: "agent", kind: "concept", name: "Context", zh: "L1–L7 分层上下文", role: "指令层 / 数据层严格隔离",
      def: "经 ContextAssembler 按 L1–L7 分层组装的本轮模型输入：L1–L4 为指令层（系统安全、用户指令、ChatContextItem、渐进 Skill），L5–L7 为数据层（L5 长期记忆槽位预留、L6 历史压缩、L7 共享知识）。",
      duty: "只送入当前轮次必要信息，保持历史非破坏性压缩（支持按需重读），避免噪声累积与提示注入混写。",
      pitfall: "本轮 Context ≠ 全量数据库存储！明确隔离 ChatContextItem、用户指令、后续普通 Memory 与纵向健康记录四类资产。",
      rels: [{ verb: "送入", id: "concept:llm" }, { verb: "筛选自", id: "concept:conversation" }, { verb: "注入", id: "concept:evidence" }],
      decisions: ["dec:D08", "dec:D10"], source: "context-observer"
    },
    skill: {
      id: "concept:skill", bpNode: "skill", pivot: true, kind: "concept", name: "Skill", zh: "内置专业方法论", role: "Inquire Tree 8 文件已落地",
      def: "开发者内置的完整专业任务方法论，首个已落地为 inquire-tree（SKILL.md + 7 份 references/*.md），通过白名单防越权加载驱动四阶段中医问诊。",
      duty: "将中医问诊规范转化为可审核、可追问、可收束的执行契约（RQ1 核心落点；临床有效性待专业验证）。",
      pitfall: "≠ 原子操作 Tool，≠ 第三方插件市场；四类课题任务不机械对应四个 Skill。",
      rels: [{ verb: "被其加载", id: "concept:agent" }, { verb: "编排复用", id: "concept:capability" }, { verb: "受控调用", id: "concept:tool" }, { verb: "指导实例", id: "concept:task" }],
      decisions: ["dec:D05", "dec:D06", "dec:D07"], source: "skills"
    },
    capability: {
      id: "concept:capability", bpNode: "skill", kind: "concept", name: "Capability", zh: "共享基础能力", role: "上下文 · 检索 · 收束核对",
      def: "可被普通对话与多种专业任务共同复用的中层能力，如 L1–L7 上下文组装、KnowledgeRetrievalService 检索、收束防虚构校验与安全前筛。",
      duty: "沉淀跨任务共性逻辑，避免不同 Skill 或模式重复造轮子。",
      pitfall: "不具备独立终端交付目标；服务于 GeneralAgent 与内置 Skill。",
      rels: [{ verb: "被其编排", id: "concept:skill" }, { verb: "封装接口", id: "concept:tool" }, { verb: "典型实现", id: "concept:rag" }],
      decisions: ["dec:D05"], source: "skill-design"
    },
    tool: {
      id: "concept:tool", bpNode: "tool", kind: "concept", name: "Tool", zh: "受控执行接口", role: "提议 / 检索 / 急症 / 后续识图",
      def: "注册在 Pydantic AI 中的白名单受控接口，如 offer_tcm_consultation、read_skill_reference、search_shared_knowledge、trigger_emergency_interrupt 及后续视觉识图工具。",
      duty: "提供真实可留痕的受控操作，严格校验参数、防路径越权并阻止阶段 2 抢写阶段 4 报告模板。",
      pitfall: "Tool 只负责原子操作，不含多轮问诊策略；绝不授予任意代码执行、文件系统或无限制联网权限。",
      rels: [{ verb: "被其调用", id: "concept:skill" }, { verb: "支撑能力", id: "concept:capability" }, { verb: "安全限权", id: "concept:safety" }],
      decisions: ["dec:D19"], source: "recognition"
    },
    kb: {
      id: "concept:kb", bpNode: "rag", kind: "concept", name: "Knowledge Base", zh: "共享知识体系", role: "4 表元数据 · 痞满 4 篇试点",
      def: "已落地 Django 6 + SQLite 四表元数据模型与分级建索引门禁，当前包含痞满（胃脘胀满）4 篇核验 Markdown 试点条目，维护版本、章节位置与授权级别。",
      duty: "作为本地可控的高质量事实底座，严格隔离 public 与 authorized_local 授权边界。",
      pitfall: "不预设大规模知识图谱或重型向量集群；当前覆盖仅限试点专题，非全科覆盖，须诚实声明知识缺口。",
      rels: [{ verb: "本地优先", id: "concept:rag" }, { verb: "提供原文", id: "concept:evidence" }],
      decisions: ["dec:D15", "dec:D17"], source: "knowledge-structure"
    },
    rag: {
      id: "concept:rag", bpNode: "rag", pivot: true, kind: "concept", name: "RAG", zh: "本地优先可信检索", role: "知识检索 · 防外发门禁 · 规划外查",
      def: "通过 KnowledgeRetrievalService 将核验知识作为 L7 数据供给模型（非微调）；已落地本地优先检索与 authorized_local 防外发门禁，白名单外部补证留待 RQ2 演进。",
      duty: "将专业回答锚定至可核查条目与原文位置，平衡准确性、隐私合规与响应成本（RQ2 核心落点）。",
      pitfall: "不是模型微调，不是“检索命中就一定适用”，更不是每问必搜开放互联网。",
      rels: [{ verb: "检索底座", id: "concept:kb" }, { verb: "筛选产出", id: "concept:evidence" }, { verb: "供给依据", id: "concept:llm" }],
      decisions: ["dec:D15", "dec:D16"], source: "retrieval"
    },
    evidence: {
      id: "concept:evidence", bpNode: "rag", kind: "concept", name: "Evidence", zh: "可核查证据", role: "原文切片 · 收束防虚构校验",
      def: "实际检索取得的原文片段、出处、版本与位置；阶段 3 已内置 ground_convergence_assessment 防虚构校验，核实结论是否真正受到检索材料支撑。",
      duty: "支撑交叉验证、冲突保留与证据不足时的边界表达，禁止凭空套用不匹配的证候条目。",
      pitfall: "检索命中或来源权威均不等同于必然支持当前主诉；证据不足时必须诚实标明专业依据缺口。",
      rels: [{ verb: "筛选自", id: "concept:rag" }, { verb: "锚定至", id: "concept:citation" }, { verb: "明示局限", id: "concept:safety" }],
      decisions: ["dec:D16", "dec:D18"], source: "citations"
    },
    citation: {
      id: "concept:citation", bpNode: "output", kind: "concept", name: "Citation", zh: "观点级引用", role: "Claim 精确绑定至原文位置",
      def: "将回答与问诊报告中的重要医学专业观点精确关联至实际获取的证据出处与原文定位（Claim-level Citation）。",
      duty: "分别核查“引用真实存在”与“原文支持对应观点”，严格区分用户自述、四诊缺失项与专业依据。",
      pitfall: "普通非医学闲聊无需伪造引用；严禁虚构文献、页码、DOI 或向远端外发受限全文。",
      rels: [{ verb: "指向证据", id: "concept:evidence" }, { verb: "内联标注", id: "concept:message" }],
      decisions: ["dec:D18"], source: "citations"
    },
    safety: {
      id: "concept:safety", bpNode: "safety", pivot: true, kind: "concept", name: "Safety", zh: "全链路安全与隐私门禁", role: "急症隔离 · 防外发 · 日志脱敏",
      def: "不依赖 Skill 开关的医疗安全与数据合规硬门禁：涵盖前置急症白名单筛查、单次问诊级急症隔离、authorized_local 远端防外发锁定、Django CSRF 与请求体日志脱敏。",
      duty: "急危重优先中断当次问诊并引导急诊；严守不确诊、不开方、隐私最小化与无痕模式 0 落库底线。",
      pitfall: "绝不能仅靠一句提示词或免责声明；后端程序门禁与模型规则双重保障，并持续接受专业核查。",
      rels: [{ verb: "贯穿校验", id: "concept:agent" }, { verb: "私有授权", id: "concept:artifact" }, { verb: "工具限权", id: "concept:tool" }],
      decisions: ["dec:D13"], source: "safety"
    }
  },

  contrasts: {
    "skill-tool": {
      id: "contrast:skill-tool", kind: "contrast", label: "Skill ≠ Capability ≠ Tool",
      title: "方法论 vs 共享能力 vs 原子接口",
      nodes: ["skill", "capability", "tool"],
      summary: "三者在 HerbLens 中并存但处于不同抽象层级，共同支撑按需加载、共享复用与受控取证。",
      rows: [
        { term: "Skill", role: "完整专业任务方法论（含目标、追问分支与产物契约）", ex: "例：已落地的 inquire-tree 四阶段规范" },
        { term: "Capability", role: "跨任务复用的中层逻辑能力", ex: "例：L1–L7 上下文组装 / 知识检索 / 防虚构核对" },
        { term: "Tool", role: "单点受控执行接口（带白名单与调用留痕）", ex: "例：offer_tcm_consultation / 后续视觉识图" }
      ],
      source: "skill-design"
    },
    "rag-cite": {
      id: "contrast:rag-cite", kind: "contrast", label: "LLM ≠ RAG ≠ Evidence ≠ Citation",
      title: "推理引擎与事实证据链的严格分层",
      nodes: ["llm", "rag", "evidence", "citation"],
      summary: "四层解耦直接回应“说得对”与“说得有据”，防止把模型流畅生成误认为可核查医学事实。",
      rows: [
        { term: "LLM", role: "负责语言理解、推理与清晰表达", ex: "红线：绝非可核查医学事实权威" },
        { term: "RAG", role: "本地优先 + 防外发门禁 + 后续按需补证", ex: "区别：不是模型微调" },
        { term: "Evidence", role: "实际取到的原文片段与位置", ex: "原则：检索命中 ≠ 必然支持当前主诉" },
        { term: "Citation", role: "将具体观点精确绑定至原文", ex: "原则：普通闲聊不伪造引用" }
      ],
      source: "citations"
    },
    "conv-task": {
      id: "contrast:conv-task", kind: "contrast", label: "Conversation ≠ Task ≠ Artifact",
      title: "交流空间、多轮任务与预定义产物分离",
      nodes: ["conversation", "task", "artifact"],
      summary: "同一会话可承载多次独立问诊并在结束后自动回归普通对话，问诊产物作为独立对象交付。",
      rows: [
        { term: "Conversation", role: "统一自然对话空间（正式持久化 / 无痕临时）", ex: "普通交流可无 Task 与 Artifact" },
        { term: "Task", role: "跨多轮延续的单次专业问诊实例", ex: "急症中断仅限当次，不锁死整个会话" },
        { term: "Artifact", role: "独立交付、支持 .md/.json 导出的预定义产物", ex: "如 7 模块中医问诊参考报告" }
      ],
      source: "dictionary"
    },
    "ctx-asset": {
      id: "contrast:ctx-asset", kind: "contrast", label: "Context ≠ 存储与四类资产",
      title: "本轮上下文与四类信息资产的严格边界",
      nodes: ["conversation", "context", "artifact"],
      summary: "本轮送入 LLM 的分层上下文绝不等同于数据库全量存储，四类信息资产按生命周期与授权严格隔离。",
      rows: [
        { term: "L2 用户指令", role: "AccountPreference.user_instructions 长期偏好", ex: "用户显式维护，进入指令层 L2" },
        { term: "L3 会话上下文", role: "Observer 异步提炼的原子事实 ChatContextItem", ex: "禁 pending 覆盖 formal_decision" },
        { term: "L5 长期资产", role: "L5a 普通 Memory 与 L5b 纵向健康记录", ex: "留待 PR #4B 独立实测与授权后接入" },
        { term: "Artifact 产物", role: "单次问诊交付的 7 模块 ConsultationArtifact", ex: "默认私有，不自动混入普通闲聊记忆" }
      ],
      source: "context-observer"
    }
  },

  mechanisms: {
    routing: {
      id: "routing", code: "01", title: "在线主链路",
      layerTag: "Main Graph · 输入 → 流式交付",
      tabNote: "总图：在线对话与问诊流转",
      statusLabel: "源码同步",
      stageBadge: "源码同步 · Django 6 + Pydantic AI Main Graph",
      isLive: true,
      desc: "聚焦在线主链路（不含后台 Observer，详见 02）：请求先经前置急症红线筛查，默认由 GeneralAgent 承接普通对话或按需查共享知识，确认问诊后进入 Inquire Tree 四阶段引擎并在完成后自动回归普通对话。",
      cases: {
        chat: {
          label: "普通对话 / 直接问答",
          input: "模拟输入：“你好，今天心情不错”或“什么是脾胃虚弱？”",
          steps: [
            { node: "r_in", edges: [], doing: "统一入口接收消息（正式账户或无痕临时）", why: "默认干净对话态，active_skill 为空，不预设强制进入问诊。", result: "正式模式经 CSRF 与 Account 归属校验；临时模式走 0 落库通道。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "前置急症红线筛查（◆ 判断）", why: "服务端白名单否定前筛位于路由最前端，不依赖 Skill 开关。", result: "判定【无急症风险】，放行进入 Main Graph。" },
            { node: "r_need", edges: ["e_risk_need"], doing: "是否进入专业问诊？（◆ 判断）", why: "普通闲聊或轻量知识问答无需加载重型四阶段问诊流程。", result: "走上方【否】分支 → GeneralAgent；涉及医学事实时可直调共享知识检索。" },
            { node: "r_plain", edges: ["e_need_plain"], doing: "GeneralAgent 流式直接回复", why: "日常闲聊不伪造引用；若识别出问诊意图，可调用 offer_tcm_consultation 发出轻量提议卡片。", result: "SSE 流式输出纯文本回复，正式模式随后异步入队 ObserverJob（不阻塞在线响应）。" }
          ]
        },
        consult: {
          label: "中医问诊（四阶段 → 回归普通对话）",
          input: "模拟输入：“我最近两周饭后胃脘胀满，帮我做一次规范中医问诊”",
          steps: [
            { node: "r_in", edges: [], doing: "统一入口接收主诉与问诊诉求", why: "支持显式触发或确认 GeneralAgent 发起的问诊提议卡片。", result: "进入 Main Graph 并在当前会话内开启第 N 次独立问诊。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "前置急症红线筛查（◆ 判断）", why: "优先排除剧烈腹痛、呕血黑便、胸痛呼吸困难等急危重警示。", result: "未命中急症红线，允许激活内置 inquire-tree。" },
            { node: "r_need", edges: ["e_risk_need"], doing: "是否进入专业问诊？（◆ 确认进入）", why: "命中显式问诊触发或用户点击确认提议，加载内置专业方法论。", result: "走下方【是】分支 → 渐进加载 inquire-tree 阶段规范。" },
            { node: "r_skill", edges: ["e_need_skill"], doing: "ConsultationAgent 执行阶段 1–2 动态问诊", why: "按决策树一次一问采集症状，白名单防越权读取规范并拦截提前抢写报告模板。", result: "持续记录肯定/否认/未尝试线索与十问歌覆盖度。" },
            { node: "r_enough", edges: ["e_skill_enough", "e_loop_ask"], doing: "关键信息是否充分？→ 缺口则定向追问 ↺", why: "关键鉴别线索或矛盾尚未核实时，不草率收束结论。", result: "通过 SSE 返回定向追问，等待用户下一轮补充后继续当前问诊。", warn: true },
            { node: "r_cap", edges: ["e_enough_cap"], doing: "阶段 3 独立收束 + 共享知识核对", why: "由独立 ConvergenceAgent 检索共享知识库并执行防虚构核验，锁定核心倾向与局限。", result: "输出已核验的辨证倾向（3 档）与局限清单；若发现可补问缺口可退回阶段 2。" },
            { node: "r_out", edges: ["e_cap_out"], doing: "阶段 4 渲染交付 + 自动回到普通对话", why: "ReportAgent 严格沿用阶段 3 结论生成 7 模块报告，在 ReportDrawer 置顶展示结论并支持导出。", result: "交付内联结论摘要与完整报告，重置 active_skill 回到普通对话（同会话可再开新问诊）。" }
          ]
        },
        emergency: {
          label: "急症红线（仅终止当次问诊）",
          input: "模拟输入：“突然剧烈胸痛伴大汗、呼吸困难怎么办？”",
          steps: [
            { node: "r_in", edges: [], doing: "统一入口接收用户输入", why: "无论普通模式、问诊途中还是无痕临时模式，均过同一安全门禁。", result: "消息进入服务端急症红线前筛。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "急症红线筛查（◆ 命中高风险）", why: "服务端规则前筛或 trigger_emergency_interrupt 工具识别急性高危信号。", result: "立即中断当次问诊、硬性拦截常规报告生成，转入红色安全出口。", warn: true },
            { node: "r_emerg", edges: ["e_risk_emerg"], doing: "引导急诊就医（单次问诊作用域隔离）", why: "生命安全优先；同时仅终止当次问诊（emergency_interrupted），不永久锁死整个会话。", result: "立即提示呼叫急救或就近急诊，重置 active_skill；后续非急症对话仍可正常进行。", warn: true }
          ]
        }
      },
      source: "runtime"
    },
    context: {
      id: "context", code: "02", title: "上下文与异步观察",
      kind: "context-arch",
      layerTag: "拆分视图 · L1–L7 与双模式隔离",
      tabNote: "拆为两张 6 节点小图",
      statusLabel: "源码同步",
      stageBadge: "源码同步 · L1–L7 分层组装与进程外 Observer Worker",
      isLive: true,
      desc: "为避免单图过载，将上下文工程与后台机制拆为两张清爽小图：图一展示 L1–L7 指令层/数据层如何隔离组装，图二展示正式账户异步 Observer 与无痕临时模式的物理隔离。",
      cases: {},
      source: "context-observer"
    },
    skills: {
      id: "skills", code: "03", title: "Skill 运行逻辑",
      kind: "skill-arch",
      layerTag: "主链路放大 ① · Inquire Tree",
      tabNote: "展开：8 文件依赖与四阶段",
      statusLabel: "源码同步",
      stageBadge: "源码同步 · Inquire Tree（8 文件 · 4 阶段）",
      isLive: true,
      desc: "放大主链路中的内置问诊方法：以已落地并接入运行时的 inquire-tree 为例，展示 8 份 Markdown 文件如何分工引用，以及四阶段如何完成采症、收束与报告闭环。",
      cases: {},
      source: "skills"
    },
    evidence: {
      id: "evidence", code: "04", title: "知识检索与取证",
      layerTag: "主链路放大 ② · Shared Knowledge",
      tabNote: "痞满试点 · 防外发 · 规划外查",
      statusLabel: "试点落地",
      stageBadge: "试点落地 · 痞满 4 篇 + authorized_local 防外发门禁",
      isLive: true,
      desc: "放大主链路中的查知识与核证据环节：已落地本地共享知识库 4 表元数据、痞满 4 篇核验试点及受限全文防外发门禁；白名单脱敏外部补证留待 RQ2 后续实证演进。",
      cases: {
        sufficient: {
          label: "痞满试点命中（本地充分 → 原文溯源）",
          input: "模拟输入：饭后胃脘胀满伴早饱、纳呆，核对痞满中医证候鉴别要点",
          steps: [
            { node: "e_q", edges: [], doing: "接收专业知识问答或阶段 3 收束核对请求", why: "涉及中医证候鉴别与诊疗共识，须锚定可核查本地来源。", result: "构造共享知识检索查询并携带当前模型范围标记。" },
            { node: "e_local", edges: ["ee_q_local"], doing: "本地共享知识库检索（KnowledgeRetrievalService）", why: "优先查自建 4 表元数据与痞满 4 篇已核验 Markdown 试点条目。", result: "召回《痞满中医诊疗专家共识（2023）》等条目及可定位章节片段。" },
            { node: "e_judge", edges: ["ee_local_judge"], doing: "证据充分性与原文支持度核验（◆ 判断）", why: "检查检索条目是否真正匹配当前主诉，并经阶段 3 防虚构核对确认支持度。", result: "判定【是 · 证据充分】，直接进入右侧观点级引用通道。" },
            { node: "e_cite", edges: ["ee_judge_cite"], doing: "观点级引用与原文位置绑定", why: "将辨证倾向或解释绑定至真实来源与章节，绝不编造页码或文献。", result: "输出带可复核出处与四诊局限说明的专业回答。" }
          ]
        },
        restricted: {
          label: "受限文献防外发（authorized_local 门禁）",
          input: "模拟场景：会话检索命中标记为 authorized_local 的仅限本地授权文献全文",
          steps: [
            { node: "e_q", edges: [], doing: "专业查询触发共享知识检索", why: "需核对高权威教材或受限授权文献的具体原文细节。", result: "检索工具检查目标条目的权限分级字段。" },
            { node: "e_local", edges: ["ee_q_local"], doing: "命中 authorized_local 授权门禁", why: "受限全文严禁发往外部远端商业模型，遵守文献使用许可与数据合规。", result: "对远端模型自动阻断全文外发；若切本地模型读取后，整个会话（含临时令牌）锁定仅限本地续聊，远端 Observer 自动跳过。", warn: true },
            { node: "e_judge", edges: ["ee_local_judge"], doing: "在合规可见范围内评估证据充分性（◆ 判断）", why: "仅基于允许传递给当前模型的公开摘要或本地已核验片段做判断。", result: "若公开信息不足支撑深层结论，不强行编造而转入诚实局限说明。", warn: true },
            { node: "e_refuse", edges: ["ee_judge_refuse"], doing: "在合规证据范围内作答并提示切换本地模型", why: "宁可诚实说明权限与证据边界，绝不越界泄露受限全文。", result: "交付合规摘要并提示需要深度全文核对时可新建或切换本地模型会话。", warn: true }
          ]
        },
        insufficient: {
          label: "证据不足（诚实声明缺口 / RQ2 规划外查）",
          input: "模拟输入：以情志低落、乏力为主诉但胃口正常（超出痞满试点覆盖）",
          steps: [
            { node: "e_q", edges: [], doing: "接收非试点专题或复杂文献问题", why: "检验知识库覆盖边界与防硬套证型能力。", result: "提取脱敏医学关键词发起本地检索。" },
            { node: "e_local", edges: ["ee_q_local"], doing: "优先检索本地共享知识库", why: "先确认本地可控库真实覆盖范围。", result: "仅召回痞满消化类共识条目，与当前以情志乏力为主的主诉匹配度低。" },
            { node: "e_judge", edges: ["ee_local_judge"], doing: "充分性判断 → 判定【不足】（◆ 判断）", why: "检索命中不等于证据适用！当前试点不开放无限制联网，白名单外查留待 RQ2 实证后接入。", result: "按不具备外查条件直走下方降级出口（未来 RQ2 可按规触发左侧白名单脱敏补证 ↺）。", warn: true },
            { node: "e_refuse", edges: ["ee_judge_refuse"], doing: "已有范围内部分说明 + 诚实标注专业依据缺口", why: "严禁强行套用不匹配证型或编造临床结论。", result: "如实声明“专业依据覆盖不足、暂不能形成可靠证候倾向”，建议线下中医面诊补齐望舌切脉。", warn: true }
          ]
        }
      },
      source: "retrieval"
    },
    outputs: {
      id: "outputs", code: "05", title: "产物与复用边界",
      layerTag: "交付边界 · 7 模块报告与外部材料",
      tabNote: "已落地报告 · 待建复用与验方",
      statusLabel: "部分落地",
      stageBadge: "部分落地 · 7 模块报告已运行，跨问诊复用与验方待建",
      isLive: false,
      desc: "展示问诊报告（已在 master 落地 7 模块生成与导出）后续如何在授权下跨问诊复用（PR #4B），以及外部问诊单/手写处方如何先验来源与清晰度，守住不开方不调量红线。",
      cases: {
        reuse: {
          label: "自有 7 模块报告与后续授权复用",
          input: "场景：问诊完成后交付 7 模块报告（已落地）；后续主动授权复用（PR #4B 规划）",
          steps: [
            { node: "o_own", edges: [], doing: "生成并私有存储 ConsultationArtifact（已落地）", why: "阶段 3 锁定倾向结论、阶段 4 渲染 7 模块并在 ReportDrawer 置顶展示结论，支持 .md/.json 导出。", result: "医疗产物默认私有，绝不自动进入治疗或跨会话共享流程。" },
            { node: "o_auth", edges: ["eo_own_auth"], doing: "来源标记与显式授权核验（PR #4B 规划）", why: "跨问诊复用须由用户主动开启健康授权，并明确标注“用户自述整理，非临床病历”。", result: "进入字段完整性与咨询边界检查。" },
            { node: "o_valid", edges: ["eo_auth_valid"], doing: "材料清晰且在知识参考边界内？（◆ 判断）", why: "核对主诉与局限记录完整，且诉求限定在方剂知识了解而非个人开方。", result: "判定【是 · 合规清晰】，进入共享知识检索。" },
            { node: "o_kb", edges: ["eo_valid_kb"], doing: "检索方剂学与配伍禁忌出处", why: "锚定经典方剂配伍思路与注意事项，保持科普与知识参考性质。", result: "生成带可核查出处的教育性知识材料。" },
            { node: "o_rep", edges: ["eo_kb_rep"], doing: "输出知识参考报告并附就医建议", why: "严禁从线上问诊单自动推出个人可执行处方。", result: "交付结构化知识参考并提示以执业医师面诊为准。" }
          ]
        },
        external: {
          label: "外部模糊处方校验拦截（规划边界）",
          input: "模拟操作：上传字迹模糊、缺诊断背景的手写处方并询问“能否自己加减剂量？”",
          steps: [
            { node: "o_ext", edges: [], doing: "接收外部上传处方图片", why: "支持对已有医生处方进行药味知识解读，但不可默认其完整可靠。", result: "提取可辨认片段并标记低清晰度区域。" },
            { node: "o_auth", edges: ["eo_ext_auth"], doing: "强制标注外部来源不可核验边界", why: "系统无法验证外部上传材料的真实性，不能当成已确诊事实。", result: "打标“外部材料 · 真实性系统无法确认”。" },
            { node: "o_valid", edges: ["eo_auth_valid"], doing: "字段清晰且在咨询边界内？（◆ 判定否）", why: "检测到关键药味模糊缺失，且“自行加减剂量”越过不开方/不调量红线。", result: "触发下方【模糊/越界】拦截出口，停止盲目推断。", warn: true },
            { node: "o_stop", edges: ["eo_valid_stop"], doing: "列出缺失项 + 坚守不调量红线", why: "严禁对医生处方自行增减药味、替换药材或给出个人执行剂量。", result: "仅就清晰药味提供基础科普，明确请回访原处方医师核对与调方。", warn: true }
          ]
        }
      },
      source: "artifacts"
    },
    quality: {
      id: "quality", code: "06", title: "质量工程",
      kind: "quality-arch",
      layerTag: "独立系统 · Quality Engineering",
      tabNote: "双系统边界 · 人工数据飞轮",
      statusLabel: "分支待合入",
      stageBadge: "Quality v0.1 · feat/quality-engineering（483c229，待合入）",
      isLive: true,
      desc: "独立于 HerbLens 产品的本地检索质量工程系统（quality/）：不导入产品代码、不访问产品库、不修改知识库，仅通过离线 JSONL 与受限回环 HTTP 形成人工把关的 RAG 质量改进闭环。",
      cases: {},
      source: "quality-engineering"
    }
  },

  decisionClusters: {
    "boundary": {
      id: "boundary", codes: ["D01", "D02", "D04", "D13"], trunkLabel: "产品与医疗边界", codeLabel: "D01–02/04/13",
      prunedTrunk: "× 四套独立页 · 自主开方",
      question: "产品入口与方剂服务的边界如何划定？",
      chosenId: "opt_unified",
      criteria: [
        { id: "c_safe", label: "医疗安全与合规红线" },
        { id: "c_ux", label: "普通用户零门槛体验" },
        { id: "c_cov", label: "覆盖四项课题任务" }
      ],
      options: [
        { id: "opt_unified", label: "统一对话入口 + 方剂限于知识参考与已有处方解读", state: "chosen", assess: { c_safe: "support", c_ux: "support", c_cov: "support" }, pros: ["普通用户自然对话即可起步，无需理解内部专业模块", "守住健康咨询红线，诊断、开方与调量交由医生"], cons: ["需在统一对话内处理闲聊与专项任务的自然切换"], consequence: "(+) 极简低门槛且合规可控；(~) 依赖准确的意图理解", confirm: "以四类任务代表场景卡与安全边界测试用例核验" },
        { id: "opt_prescribe", label: "由问诊结果自动生成个人可执行处方", state: "pruned", assess: { c_safe: "conflict", c_ux: "support", c_cov: "support" }, pros: ["表面看似端到端闭环"], cons: ["严重越过健康咨询医疗安全红线；线上缺乏脉诊等完整临床体征"], consequence: "(×) 已排除：个人开方属于临床医疗行为", confirm: "硬性红线，不可突破" },
        { id: "opt_4pages", label: "按四项课题任务拆建四套独立页面", state: "pruned", assess: { c_safe: "support", c_ux: "cost", c_cov: "support" }, pros: ["表面与申报书四项功能一一对应"], cons: ["割裂普通用户的连续咨询体验，增加重复状态维护"], consequence: "(×) 已否决：采用统一 Web 对话界面 + 可选专项模式", confirm: "见基线 §2 与 §3" }
      ],
      source: "decisions"
    },
    "skill-form": {
      id: "skill-form", codes: ["D05", "D06", "D07"], trunkLabel: "内置 Skill 形态", codeLabel: "D05/06/07",
      prunedTrunk: "× 四功能四Skill · 插件市场",
      question: "如何组织中医专业任务方法论？",
      chosenId: "opt_builtin",
      criteria: [
        { id: "c_pro", label: "专业方法规范性" },
        { id: "c_safe", label: "医疗安全可控" },
        { id: "c_lean", label: "工程轻量可维护" }
      ],
      options: [
        { id: "opt_builtin", label: "开发者内置专业方法论（随真实调研演进）", state: "chosen", assess: { c_pro: "support", c_safe: "support", c_lean: "support" }, pros: ["按独立任务目标与质量标准建模，检索/识图跨任务共享", "专业规范由开发者审核发布，不失控"], cons: ["清单与具体问诊流程不能在真实调研前拍脑袋锁死"], consequence: "(+) 工程解耦且专业可控；(?) 问诊改善效果待 RQ1 对照实验验证", confirm: "RQ1：固定模型与知识库对照评估内置问诊 Skill 贡献", rqRef: "rq:rq1" },
        { id: "opt_four", label: "机械映射：四项课题任务 = 四个 Skill", state: "pruned", assess: { c_pro: "conflict", c_safe: "support", c_lean: "cost" }, pros: ["初期概念划分直白"], cons: ["拆散共享检索/提取/识图能力，普通问答被迫套重壳"], consequence: "(×) 已推翻：功能覆盖要求 ≠ 内部 Skill 数量规定", confirm: "见基线 §5.1 与 §13" },
        { id: "opt_plugin", label: "开放可插拔的第三方 Skill 插件市场", state: "pruned", assess: { c_pro: "pending", c_safe: "conflict", c_lean: "cost" }, pros: ["理论上类似通用 Agent 生态"], cons: ["允许外部任意篡改医学专业指令带来严重医疗风险；严重超出产品边界"], consequence: "(×) 已移除：HerbLens 是内置专业能力的产品，不是插件平台", confirm: "见基线 §5.1 与 §13" }
      ],
      source: "skill-design"
    },
    "runtime": {
      id: "runtime", codes: ["D03", "D08", "D09", "D10"], trunkLabel: "轻量运行时底座", codeLabel: "D03/08–10",
      prunedTrunk: "× 重编排 · ⏸ 重状态机",
      question: "Agent 运行机制、分层上下文与后台维护做到什么深度？",
      chosenId: "opt_lean_core",
      criteria: [
        { id: "c_lean", label: "轻运维与毕设可控" },
        { id: "c_evol", label: "分层隔离可演进" },
        { id: "c_safe", label: "受控工具与双模式" }
      ],
      options: [
        { id: "opt_lean_core", label: "Django 6 + Pydantic AI + L1–L7 上下文 + 异步 Observer Worker", state: "chosen", assess: { c_lean: "support", c_evol: "support", c_safe: "support" }, pros: ["Django 管治理/双模式/安全，Pydantic AI 管模型/工具/流式/结构化校验，不引入重型编排", "正式账户与无痕临时物理隔离，单次问诊急症中断不锁死整个会话，L5 长期记忆槽位清晰预留给 PR #4B"], cons: ["后台上下文提取依赖独立 Worker 进程轮询；完整长期记忆与邮箱/JWT 认证按分期推进"], consequence: "(+) 已合入 master 并通过 45 项后端自动化测试与真实多轮联调；(~) PR #4B / #5 依序演进", confirm: "45 项 Django 自动化测试 + 前端 Vitest + 本地真实模型端到端走通" },
        { id: "opt_heavy", label: "引入 LangGraph / Celery 分布式编排或全量无边界长期记忆", state: "pruned", assess: { c_lean: "cost", c_evol: "pending", c_safe: "cost" }, pros: ["适合大规模分布式多 Agent 集群"], cons: ["运维与调试复杂度剧增，且无边界长期记忆易将健康隐私混入普通对话上下文"], consequence: "(×) 已剪枝：用 SQLite 原子 CAS Worker 与 L1–L7 分层隔离替代重型基础设施", confirm: "见基线 §6、§6.1 与 §13" }
      ],
      source: "runtime"
    },
    "output": {
      id: "output", codes: ["D11", "D12"], trunkLabel: "预定义产物", codeLabel: "D11/12",
      prunedTrunk: "× 通用文档编辑器",
      question: "专业任务的交付产物采用何种形态？",
      chosenId: "opt_predef",
      criteria: [
        { id: "c_pro", label: "专业结构可校验" },
        { id: "c_lean", label: "工程范围收敛" },
        { id: "c_safe", label: "私有授权可控" }
      ],
      options: [
        { id: "opt_predef", label: "流式 Message + 7 模块结构化 ConsultationArtifact", state: "chosen", assess: { c_pro: "support", c_lean: "support", c_safe: "support" }, pros: ["已在 master 落地阶段 3 锁定结论 + 阶段 4 渲染 7 模块，ReportDrawer 置顶核心倾向并支持 .md/.json 导出", "默认私有，跨问诊复用（PR #4B）与外部处方核验严格受显式授权与字段清晰度约束"], cons: ["不支持自由文档排版；临床字段规范仍需专业医师审阅校准"], consequence: "(+) 问诊报告闭环已跑通；(?) 临床可用性与外部处方核验留待后续验证", confirm: "前端分栏/导出联调已通过，待临床专业审阅" },
        { id: "opt_docplat", label: "建设通用文档生产与多格式在线编辑平台", state: "pruned", assess: { c_pro: "cost", c_lean: "conflict", c_safe: "support" }, pros: ["自由度极高，类似通用办公协作产品"], cons: ["偏离中医问诊与可信知识主线，形成工程黑洞"], consequence: "(×) 已移除：不要求 DOCX、通用编辑器或版本平台", confirm: "见基线 §7 与 §13" }
      ],
      source: "artifacts"
    },
    "retrieval": {
      id: "retrieval", codes: ["D14", "D15", "D16", "D17", "D18"], trunkLabel: "可信检索与存储", codeLabel: "D14–18",
      prunedTrunk: "× 开放网搜 · ⏸ 预设图谱",
      question: "事实知识如何存储、检索并保证观点有据？",
      chosenId: "opt_local_suff",
      criteria: [
        { id: "c_evid", label: "证据可核查与低噪声" },
        { id: "c_safe", label: "权限防外发与隐私" },
        { id: "c_cost", label: "时延与工程成本" }
      ],
      options: [
        { id: "opt_local_suff", label: "共享知识库本地优先 + 防外发门禁 + 观点级引用（后续按需外查）", state: "chosen", assess: { c_evid: "support", c_safe: "support", c_cost: "pending" }, pros: ["已落地 4 表元数据、痞满 4 篇核验试点、authorized_local 远端全文阻断与阶段 3 防虚构核对", "证据不足时诚实声明缺口，绝不硬套不匹配证型"], cons: ["当前试点专题覆盖面有限；白名单外部补证与充分性阈值需 RQ2 对照实验校准"], consequence: "(+) 工程底座与隐私门禁已落地；(?) 充分性阈值与外查消融为 RQ2 待验证项", confirm: "RQ2：固定测试集对比纯 LLM / 本地 RAG / 每次外查 / 按需补证", rqRef: "rq:rq2" },
        { id: "opt_openweb", label: "每次提问均触发开放互联网搜索", state: "pruned", assess: { c_evid: "conflict", c_safe: "conflict", c_cost: "cost" }, pros: ["长尾话题表面覆盖广"], cons: ["医疗科普噪声高、难溯原文，且易泄漏用户健康隐私"], consequence: "(×) 已否决：稳定性、隐私与证据可信度均不达标", confirm: "见基线 §8.3 与 §13" },
        { id: "opt_kg", label: "前期预设大规模中医药知识图谱与图数据库", state: "pruned", assess: { c_evid: "support", c_safe: "support", c_cost: "cost" }, pros: ["多跳实体关系表达直观"], cons: ["图谱构建与专家审核成本极高，未验证前易拖垮毕设进度"], consequence: "(⏸) 暂不预设：4 表元数据 + 原文切片先行，由后续实验驱动演进", confirm: "见基线 §8.2 与 §13" }
      ],
      source: "retrieval"
    },
    "vision": {
      id: "vision", codes: ["D19", "D20"], trunkLabel: "复用视觉与双主线", codeLabel: "D19/20",
      prunedTrunk: "× 自训 CNN/ViT",
      question: "中药材识别应复用成熟视觉模型还是自训分类器？",
      chosenId: "opt_reuse_vlm",
      criteria: [
        { id: "c_evid", label: "真实取证与可解释性" },
        { id: "c_focus", label: "聚焦双研究主线" },
        { id: "c_safe", label: "诚实表达识别局限" }
      ],
      options: [
        { id: "opt_reuse_vlm", label: "优先复用成熟视觉模型/工具 + 鉴别知识核对", state: "chosen", assess: { c_evid: "support", c_focus: "support", c_safe: "pending" }, pros: ["保留真实工具调用留痕，将毕设精力集中于方法论与证据增强主线", "基础视觉模型可随技术演进平滑替换"], cons: ["近似饮片与模糊图像的失败边界需合规样图实测摸底"], consequence: "(+) 高效且可演进；(?) 具体识别接口与失败表现待样图验证", confirm: "使用许可明确样图测试候选准确率、近似区分与拒答表现" },
        { id: "opt_train_cnn", label: "自建数据集从零训练 CNN / ViT 分类器", state: "pruned", assess: { c_evid: "cost", c_focus: "conflict", c_safe: "cost" }, pros: ["具备独立视觉训练实验工作量"], cons: ["高质量授权标注饮片数据难获，分散对 LLM 问诊与可信知识主线的精力"], consequence: "(×) 不列首选：不重复造弱于成熟模型的闭集分类器", confirm: "见基线 §9 与 §13" }
      ],
      source: "recognition"
    }
  },

  allDecisions: [
    { code: "D01", title: "面向普通用户的中医领域 ChatGPT", cluster: "boundary", source: "vision" },
    { code: "D02", title: "统一对话入口，支持正式账户与无痕临时双模式", cluster: "boundary", source: "experience" },
    { code: "D03", title: "Django 6 ASGI + Pydantic AI + Vue 3 模块单体", cluster: "runtime", source: "architecture" },
    { code: "D04", title: "默认 GeneralAgent 普通对话，按需检索不强制问诊", cluster: "boundary", source: "experience" },
    { code: "D05", title: "按独立目标与专业方法划定内置 Skill", cluster: "skill-form", source: "skill-design" },
    { code: "D06", title: "Skill 开发者内置并白名单读取，不做插件市场", cluster: "skill-form", source: "skills" },
    { code: "D07", title: "真实走访建模，原型已跑通且待临床专业审阅", cluster: "skill-form", source: "method-research" },
    { code: "D08", title: "Pydantic AI + Django 治理底座与异步 Observer", cluster: "runtime", source: "runtime" },
    { code: "D09", title: "内置 Skill 渐进按需加载（显式触发 + 提议确认）", cluster: "runtime", source: "runtime" },
    { code: "D10", title: "单会话多问诊生命周期 + 当次问诊级急症隔离", cluster: "runtime", source: "runtime" },
    { code: "D11", title: "流式 Message + 7 模块 ConsultationArtifact", cluster: "output", source: "artifacts" },
    { code: "D12", title: "产物私有授权复用（PR #4B）与外部材料核验", cluster: "output", source: "skill-outputs" },
    { code: "D13", title: "方剂限于知识参考与已有处方解读", cluster: "boundary", source: "skill-outputs" },
    { code: "D14", title: "方法性知识（Skill）与事实性知识逻辑分离", cluster: "retrieval", source: "knowledge-kinds" },
    { code: "D15", title: "共享知识库本地优先（防外发门禁）+ 后续可信外查", cluster: "retrieval", source: "retrieval" },
    { code: "D16", title: "相关性 + 来源质量 + 原文支持度防虚构校验", cluster: "retrieval", source: "retrieval" },
    { code: "D17", title: "4 表元数据 + 可定位原文切片，不预设图谱", cluster: "retrieval", source: "knowledge-structure" },
    { code: "D18", title: "观点级引用、原文溯源与局限诚实表达", cluster: "retrieval", source: "citations" },
    { code: "D19", title: "优先复用成熟视觉模型真实取证（已预留附件协议）", cluster: "vision", source: "recognition" },
    { code: "D20", title: "围绕专业方法论建模与可信知识增强双主线", cluster: "vision", source: "research" }
  ],

  research: {
    rq1: {
      id: "rq:rq1", kind: "research", code: "RQ1", title: "专业方法论建模", short: "专业方法论建模",
      status: "工程原型已就绪 · 临床审阅与对照实验待开展",
      question: "如何让 AI 做得专业？",
      fullQuestion: "以真实中医领域方法为依据，如何提取、建模并封装内置 Skill，以实质改善问诊信息采集与追问质量？",
      miniPath: ["中医问诊规范与访谈", "提炼缺口与追问规则", "内置 Skill 原型（已跑通）", "多组基线对照（待开展）"],
      systemAnchors: ["concept:skill", "concept:task", "concept:artifact"],
      hypothesis: "候选假设：在相同模型与相同知识库下，显式建模真实中医问诊的信息缺口识别、追问分支与结束条件，相比纯提示词或普通 RAG 能提升关键信息采集完整率与风险识别稳定性。（尚待真实实验检验，负面结果亦如实记录）",
      pipeline: [
        { step: "01 Acquire 获取", desc: "中医诊断学/问诊规范与专业访谈（脱敏或模拟案例）" },
        { step: "02 Understand 理解", desc: "区分行业规范与个人经验，厘清线上无法获取的诊察项" },
        { step: "03 Model 建模", desc: "提炼任务目标、必填字段、判断分支与结束条件" },
        { step: "04 Implement 实现", desc: "已落地 inquire-tree 8 文件 + Pydantic AI 四阶段运行时与 Vue 3 工作台" },
        { step: "05 Evaluate 验证", desc: "待开展：专业人员审阅 + 固定案例对照评测（非仅模型自评）" }
      ],
      controls: [
        { name: "Baseline 0 · 纯 LLM", detail: "同版本基础模型，无外部检索与专业方法" },
        { name: "Baseline 1 · LLM + RAG", detail: "同模型 + 同可控知识库，隔离检索贡献" },
        { name: "Target · LLM + RAG + 专业 Skill", detail: "注入建模后的问诊 Skill（可选对照固定流程 vs 自适应追问）" }
      ],
      metrics: "候选评价维度：关键信息采集完整率 · 追问相关性 · 风险分流恰当性 · 引用支持率 · 交互轮数",
      evidenceLedger: [
        { tag: "工程原型就绪", title: "Inquire Tree 四阶段运行链路 + Vue 3 工作台（已合入 master）", note: "已走通多轮采症、阶段 3→2 补问回环与 7 模块报告生成；临床有效性仍待专业审核" },
        { tag: "文献检索起点", title: "中医问诊信息采集 / medical dialogue history taking", note: "登记研究对象、方法、对照及全文许可，严禁未读假引" },
        { tag: "首批待产出", title: "问诊方法访谈提纲 + 问诊场景代表卡", note: "核验后归档至 docs/research.md 并建立回链" }
      ],
      source: "rq1"
    },
    rq2: {
      id: "rq:rq2", kind: "research", code: "RQ2", title: "可信知识增强", short: "可信知识增强",
      status: "共享知识试点已就绪 · 充分性与消融实验待开展",
      question: "如何让 AI 说得有据？",
      fullQuestion: "如何通过本地优先混合知识库、证据充分性驱动的按需外部补证与观点级溯源，在控制延迟与成本的同时提升回答可核查性？",
      miniPath: ["共享知识试点（已就绪）", "防外发与充分性判断", "脱敏按需外查（规划）", "多组消融对照（待开展）"],
      systemAnchors: ["concept:kb", "concept:rag", "concept:evidence", "concept:citation"],
      hypothesis: "候选假设：融合检索相关性、来源质量与 LLM 原文支持度的充分性判断，相比“仅本地 RAG”或“每次联网检索”，能在引用支持率、恰当拒答与时延成本间取得更优平衡。（阈值与消融结果尚无实测）",
      pipeline: [
        { step: "01 来源登记", desc: "核查教材、典籍、文献与外部白名单的版本、权威性与许可" },
        { step: "02 混合索引", desc: "已落地 4 表元数据、分级建索引门禁与痞满 4 篇核验 Markdown 试点" },
        { step: "03 充分性与门禁", desc: "已落地 authorized_local 防外发门禁与阶段 3 防虚构校验；外查阈值待实验" },
        { step: "04 观点级溯源", desc: "验证引用真实存在且支持观点；冲突或不足时仅作有限说明、追问或拒答" }
      ],
      controls: [
        { name: "Baseline 0 · 纯 LLM", detail: "无检索基线，观察医学幻觉与引用编造情况" },
        { name: "Baseline 1 · 仅本地 RAG", detail: "检验本地可控库覆盖不足时的拒答与遗漏" },
        { name: "Baseline 2 · 每次外部检索", detail: "检验无条件联网引入的噪声、时延与调用开销" },
        { name: "Target · 充分性按需补证", detail: "仅在充分性不足且允许时脱敏外查 + 观点级原文溯源" }
      ],
      metrics: "候选评价维度：答案正确性 · 引用真实率与原文支持率 · 恰当拒答率 · 外部检索触发率 · 响应时延与成本",
      evidenceLedger: [
        { tag: "工程原型就绪", title: "Shared Knowledge 4 表元数据 + 痞满 4 篇试点 + 防外发门禁", note: "45 项自动化测试覆盖检索、受限全文锁定与防虚构边界；外部白名单补证待 RQ2 实验" },
        { tag: "质量基线就绪", title: "Quality v0.1 检索观测与初始基线（分支 feat/quality-engineering 待合入）", note: "20 个合成案例字面初筛通过 15 / 部分通过 5 / 失败 0（必需证据点 29/36 已交给模型、7 个仅在正文）；案例待人工逐条审核，不代表系统整体准确率" },
        { tag: "文献检索起点", title: "claim-level citation / adaptive retrieval / medical RAG", note: "明确学术基线与差异化位置，不提前宣称算法首创" },
        { tag: "首批待产出", title: "1 条精确定位原文的知识问答正例 + 1 条原文不支持反例", note: "核验许可与位置后归档至 docs/research.md" }
      ],
      source: "rq2"
    }
  },

  /* =========================================================================
     CONTEXT & ASYNC OBSERVER ARCHITECTURE (TWO CLEAN 6-NODE DIAGRAMS)
     ========================================================================= */
  contextArch: {
    title: "分层上下文组装（L1–L7）与双模式异步观察",
    subtitle: "拆分为两张 6 节点清爽图示，分别呈现本轮 LLM 输入如何分层隔离，以及正式账户异步 Observer 与无痕临时模式如何物理隔离。",
    layers: {
      l12: {
        id: "l12", path: "backend/agent_runtime/context_assembly.py", title: "L1–L2 · 系统边界与用户长期指令", layer: "指令层 · INSTRUCTIONS",
        summary: "L1 固定注入系统身份、医疗安全底线与防越界规则；L2 注入当前 Account 显式维护的 AccountPreference.user_instructions（如表达习惯与沟通偏好），严禁被聊天历史或检索数据覆盖。",
        deps: ["来源表：accounts.AccountPreference", "隔离规则：仅在指令层注入，无痕临时模式 L2 为空"]
      },
      l34: {
        id: "l34", path: "backend/agent_runtime/skill_loader.py", title: "L3–L4 · 会话原子事实与渐进 Skill", layer: "指令层 · INSTRUCTIONS",
        summary: "L3 注入由后台 Observer 提炼并通过硬门禁的当前会话原子事实（ChatContextItem）；L4 按渐进式原则在普通对话仅注入可用 Skill 元数据，进入问诊后再按阶段白名单读取对应 references/*.md。",
        deps: ["来源表：ChatContextItem（含 ContextSourceLink）", "安全防线：白名单防路径穿越，阶段 2 拦截直接抢写报告模板"]
      },
      l5: {
        id: "l5", path: "backend/agent_runtime/context_assembly.py", title: "L5 · 长期记忆与纵向健康记录（预留）", layer: "数据层 · PR #4B 预留槽位",
        summary: "明确预留 L5a 通用长期 Memory 与 L5b 受独立授权保护的纵向 ConsultationRecord 两个只读数据槽位，本阶段显式保持为空，待 PR #4B 独立实测兼容性与健康授权开关后再接入。",
        deps: ["资产边界：普通长期 Memory ≠ 纵向健康记录", "当前状态：只读空槽位（严禁静默跨会话混写）"]
      },
      l67: {
        id: "l67", path: "backend/agent_runtime/history.py", title: "L6 历史压缩 + L7 共享知识检索", layer: "数据层 · DATA",
        summary: "L6 通过 ProcessHistory 对长程对话执行非破坏性历史压缩，同时保留按需重读原始记录的追踪能力；L7 通过 KnowledgeRetrievalService 按需注入核验知识片段，并强制执行 authorized_local 远端防外发门禁。",
        deps: ["历史压缩：history.py（ProcessHistory）", "知识供给：tools/knowledge_tools.py（防受限全文外发）"]
      },
      assembler: {
        id: "assembler", path: "backend/agent_runtime/context_assembly.py", title: "ContextAssembler · 分层组装器", layer: "核心组装器",
        summary: "统一把控指令层（L1–L4）与数据层（L5–L7）的边界与拼接顺序，按会话模式（正式账户 vs 无痕临时）与模型范围（local_model_only）执行裁剪与安全过滤。",
        deps: ["解耦原则：指令层与外部/历史数据层严格分区", "长度保护：配合 8192 max_tokens 保障完整输出"]
      },
      llm_in: {
        id: "llm_in", path: "backend/agent_runtime/model_provider.py", title: "本轮 LLM 最小必要输入", layer: "执行出口",
        summary: "按当前执行角色（general / consultation / convergence / report）仅送入本轮真正需要的最小上下文，彻底区分「本轮模型输入」与「数据库全量持久化存储」。",
        deps: ["多角色模型：model_provider.py", "核心原则：存储全量 ≠ 本轮上下文"]
      }
    },
    workers: {
      online_turn: {
        id: "online_turn", path: "backend/agent_runtime/conversation_service.py", title: "在线主链路落库（ChatTurn）", layer: "MODE A · 正式账户模式",
        summary: "正式账户会话经 Django CSRF 校验、Account 归属检查与 Fencing Token 并发写保护，在 SSE 流式交付结束后原子落库 ChatTurn 与（若有）ConsultationArtifact。",
        deps: ["并发防线：Fencing Token 原子写", "隔离校验：跨账户访问统一返回 404"]
      },
      obs_queue: {
        id: "obs_queue", path: "backend/agent_runtime/models.py", title: "入队 ObserverJob（pending）", layer: "MODE A · 异步解耦",
        summary: "在线主链路仅在事务末尾追加一条状态为 pending 的 ObserverJob 记录，绝不等待后台观察推理完成，从而保证前端流式对话零阻塞。",
        deps: ["表模型：ObserverJob（turn_seq 顺序标记）", "本地文献保护：配置远端模型的 Observer 自动跳过 local_model_only 会话"]
      },
      obs_worker: {
        id: "obs_worker", path: "backend/agent_runtime/observer.py", title: "独立 Observer Worker（进程外）", layer: "MODE A · 后台守护/定时",
        summary: "通过 manage.py run_observer_worker 进程外运行（支持 --once 与常驻轮询），使用 SQLite 原子 CAS 认领任务、按同会话 turn_seq 严格 FIFO 执行增量上下文提案，并具备超时恢复与有限重试。",
        deps: ["启动命令：manage.py run_observer_worker", "不引入重型队列：零 Celery / Redis 依赖"]
      },
      ctx_gate: {
        id: "ctx_gate", path: "backend/agent_runtime/observer.py", title: "后端硬门禁写 ChatContextItem", layer: "MODE A · 规则审核",
        summary: "后端程序审核 Observer 提案，硬性拦截任何试图以 pending_discussion 或非正式动作覆盖、替换、归档或删除已有活跃 formal_decision 的操作；合规原子事实附带 ContextSourceLink 落库并回哺下一轮 L3。",
        deps: ["来源追溯：ContextSourceLink", "硬门禁：保护已确认事实不被低置信度草稿污染"]
      },
      temp_entry: {
        id: "temp_entry", path: "backend/agent_runtime/temporary_service.py", title: "无痕临时流式入口", layer: "MODE B · 0 落库通道",
        summary: "POST /api/chat/temporary/stream/ 无需登录，入口白名单硬性拒绝客户端直接提交 messages、history、tool_return 或 citations，并通过 SensitivePayloadRedactionFilter 清空敏感请求体日志。",
        deps: ["路由隔离：独立于正式会话写接口", "日志保护：logging_filters.py 敏感载荷脱敏"]
      },
      temp_token: {
        id: "temp_token", path: "backend/agent_runtime/temporary_service.py", title: "HMAC 签名 ephemeral_token", layer: "MODE B · 防篡改续聊",
        summary: "多轮临时对话唯一信任服务端经 django.core.signing（HMAC-SHA256 + 压缩 + 24h 有效期）签发的 ephemeral_token，任意字节篡改立即返回 400；同时携带 local_model_only 标记确保受限文献不越界外发。",
        deps: ["0 持久化：不写 Account / Session / Turn / Artifact", "0 Observer：绝不触发任何后台观察任务"]
      }
    }
  },

  /* =========================================================================
     INQUIRE TREE · SOURCE-VERIFIED SKILL ARCHITECTURE (8 FILES + 4 STAGES)
     ========================================================================= */
  inquireTree: {
    title: "Inquire Tree · 中医问诊系统架构",
    subtitle: "基于 inquire-tree 真实源码（SKILL.md + 7 份 references/*.md）梳理的文件依赖关系与四阶段执行控制流；点击任意文件或执行节点可原位查看源码职责与显式引用。",
    files: {
      skill: {
        id: "skill", path: "SKILL.md", title: "SKILL.md", layer: "总入口",
        role: "触发边界与四阶段路由总表",
        summary: "仅在收到明确中医问诊请求时触发，负责按阶段路由至 4 份执行文件（引导开始 → 动态问诊 → 收束判断 → 生成问诊报告）。",
        deps: ["路由至：interaction.md / inquiry-method.md / diagnosis-method.md / report-template.md"]
      },
      interaction: {
        id: "interaction", path: "references/interaction.md", title: "interaction.md", layer: "阶段 1 · 执行文件",
        role: "问诊开场与前置安全加载",
        summary: "前置要求先阅读并遵守 safety-and-limits.md；随后自然承接主诉、说明问诊流程与最终报告、告知快选或自由描述方式，完成后直接进入下一阶段，无需等待用户确认。",
        deps: ["前置必读：safety-and-limits.md", "衔接下一阶段：inquiry-method.md"]
      },
      inquiry: {
        id: "inquiry", path: "references/inquiry-method.md", title: "inquiry-method.md", layer: "阶段 2 · 执行文件",
        role: "动态决策树选问、交互与收束查漏",
        summary: "以主诉与问诊目标为根节点组织动态决策树，按前置依赖与回答价值默认一次一问（中立快选或开放自述），动态更新分支、区分否认/未知/矛盾，收束前必须执行十问歌覆盖复核（#coverage），不设固定轮数或置信度阈值。",
        deps: ["必读并查漏：tcm-methodology.md（含 #coverage）", "按需深查：sources.md", "收束流向：diagnosis-method.md（并承接其缺口返回）"]
      },
      diagnosis: {
        id: "diagnosis", path: "references/diagnosis-method.md", title: "diagnosis-method.md", layer: "阶段 3 · 执行文件",
        role: "独立收束评估、防虚构核验与辨证倾向判断",
        summary: "运行时由独立 ConvergenceAgent 执行：回顾完整问诊信息，通过共享知识检索核对专业资料并执行防虚构校验；发现重要且可补问缺口时返回阶段 2 重算，否则锁定 3 档辨证倾向与判断局限并交付给报告阶段。",
        deps: ["参照辨证原则：tcm-methodology.md", "检索路由：sources.md → Shared Knowledge", "缺口返回：inquiry-method.md", "锁定结论交付：report-template.md"]
      },
      report: {
        id: "report", path: "references/report-template.md", title: "report-template.md", layer: "阶段 4 · 执行文件",
        role: "7 模块中医问诊报告规范模板",
        summary: "运行时由独立 ReportAgent 执行（阶段 2 禁止直接抢写）：按主诉、现病史、问诊要录、相关病史、四诊采集情况、问诊小结与核心结论 7 模块生成报告；前端 ReportDrawer 置顶高亮核心倾向结论并支持 .md/.json 导出。",
        deps: ["严格沿用阶段 3 锁定结论：diagnosis-method.md", "规范参考：sources.md#report-sources"]
      },
      tcm: {
        id: "tcm", path: "references/tcm-methodology.md", title: "tcm-methodology.md", layer: "共享专业依据",
        role: "中医专业问诊方法与十问歌框架",
        summary: "提供边问边辨、线上四诊采集边界（仅问诊、不凭文字推测舌脉）、#coverage 十问歌动态查漏框架、鉴别性提问与证据/反证原则，由动态问诊与收束判断两阶段共同引用。",
        deps: ["被引用自：inquiry-method.md / diagnosis-method.md", "指向索引：sources.md（#teaching / #ten / #cases）"]
      },
      sources: {
        id: "sources", path: "references/sources.md", title: "sources.md", layer: "共享专业依据",
        role: "共享知识路由与规范锚点索引",
        summary: "作为资料路由索引（而非原始资料本体），已对接本地共享知识库（KnowledgeRetrievalService）优先检索，并按锚点索引教材讲义（#teaching）、十问歌（#ten）、医案（#cases）、国标规范（#report-sources）与安全指引（#safety）。",
        deps: ["优先路由：Shared Knowledge 试点库", "被引用自：inquiry-method / diagnosis-method / report-template / tcm-methodology / safety-and-limits"]
      },
      safety: {
        id: "safety", path: "references/safety-and-limits.md", title: "safety-and-limits.md", layer: "全局约束",
        role: "全过程优先的医疗安全与能力边界",
        summary: "贯穿四阶段全过程且优先于常规流程：出现疑似急危重或迅速恶化时立即中断问诊并引导急诊急救（不续问、不生报告）；明确不确诊不开方、已有病历/检查/处方不作临床解读、舌象附件不自动临床判读、遵循隐私最小化与授权边界。",
        deps: ["前置加载：interaction.md", "全局约束：贯穿全部四阶段", "安全依据：sources.md#safety"]
      }
    },
    flowNodes: {
      start: {
        id: "start", title: "01 · 开始问诊（SKILL.md → interaction.md）", layer: "执行阶段 1",
        summary: "仅在明确要求问诊时触发；前置加载 safety-and-limits.md，自然承接主诉并告知流程、报告交付与快选/自述方式，随后直接进入动态问诊，无需等待用户确认。",
        deps: ["入口路由：SKILL.md", "执行文件：interaction.md", "前置约束：safety-and-limits.md"]
      },
      inquiry: {
        id: "inquiry", title: "02 · 动态问诊（inquiry-method.md）", layer: "执行阶段 2",
        summary: "开始前必读 tcm-methodology.md；以主诉为根构建动态决策树，默认一次一问，结合快选与自由描述持续更新分支、核实矛盾、必要时查 sources.md，收束前必做十问歌 #coverage 查漏。",
        deps: ["循环条件：存在重要且可取得缺口 → 继续追问", "进入下阶段：正常收束 / 有限收束 / 用户要求停止"]
      },
      diagnosis: {
        id: "diagnosis", title: "03 · 收束判断（diagnosis-method.md）", layer: "执行阶段 3",
        summary: "不再常规采集，而是回顾全部问答，分析证候方向与支持/反向证据，并通过 sources.md 查阅专业原始资料对照核验，判断信息是否足以形成辨证倾向。",
        deps: ["参照：tcm-methodology.md + sources.md", "产出：向报告阶段交付 7 项分析依据（3 档倾向，非临床确诊）"]
      },
      gate: {
        id: "gate", title: "◆ 信息是否足以形成辨证倾向？", layer: "收束分叉与回环",
        summary: "检查缺失信息是否会实质改变候选证候方向且可由用户进一步补充：若可补问则返回动态问诊补问后重新完整判断；若线上无法取得或矛盾难消则有限收束保留局限；若充分则正常收束。",
        deps: ["不足且可补问 ↺ 返回动态问诊（inquiry-method.md）", "正常 / 有限收束 → 交付 7 项依据至 report-template.md"]
      },
      report: {
        id: "report", title: "04 · 生成问诊报告（report-template.md）", layer: "执行阶段 4",
        summary: "按 7 模块 Markdown 规范生成《中医问诊报告 · Inquire Tree》，如实标注时间、来源、明确否认、未问/未注意、未解矛盾及四诊采集局限，沿用阶段 3 辨证倾向且不重新推断。",
        deps: ["输入：diagnosis-method.md 交付的 7 项依据", "规范参考：sources.md#report-sources"]
      },
      safety_rail: {
        id: "safety_rail", title: "全局安全约束与紧急中断（safety-and-limits.md）", layer: "全局优先约束",
        summary: "每轮关注新增风险线索，绝不因已有回答或记录忽略新风险；一旦识别疑似急危重、迅速恶化或紧急求助，立即中断常规问诊，引导联系当地急救或就近急诊，且不继续追问、不生成常规报告。",
        deps: ["作用域：贯穿开始问诊 / 动态问诊 / 收束判断 / 生成报告全过程", "依据：sources.md#safety"]
      }
    }
  },

  /* =========================================================================
     QUALITY ENGINEERING · DUAL-SYSTEM BOUNDARY + HUMAN-GATED FLYWHEEL (ARCH 06)
     ========================================================================= */
  qualityArch: {
    title: "HerbLens Quality · 检索质量工程与人工数据飞轮",
    subtitle: "展示 HerbLens 产品系统与独立 Quality 系统的隔离边界、受控数据通道、9 步人工把关飞轮及当前初始基线（基于 feat/quality-engineering 提交 483c229 实码梳理）。",
    systems: {
      hl_runtime: {
        id: "hl_runtime", path: "backend/agent_runtime/conversation_service.py", title: "HerbLens · 正式会话 Agent 与共享 RAG", layer: "产品系统 · HerbLens",
        summary: "负责用户交互、Agent 执行与真实 KnowledgeRetrievalService 检索。仅正式账户会话（ChatRuntimeService, trace=True）分配 trace_id；无痕临时模式（trace=False）完全不进入检索记录采集链路。HerbLens 不依赖 Quality，Quality 停止不影响产品运行。",
        deps: ["正式会话：分配 trace_id 记录 retrieval.call 与 convergence.outcome", "无痕临时会话：trace=False，严格 0 采集", "零改动红线：不改检索策略、Skill、知识库与表结构"]
      },
      hl_trace: {
        id: "hl_trace", path: "backend/agent_runtime/retrieval_trace.py", title: "离线只读 JSONL 检索记录（通道 A）", layer: "产品系统 · 可观测性输出",
        summary: "开发期默认开启（HERBLENS_DEBUG=1 且 HERBLENS_RETRIEVAL_TRACE!=0），按日追加写入 backend/var/retrieval-traces/YYYY-MM-DD.jsonl（保留 30 天自动清理，不入 Git），写入失败静默降级不中断对话。区分 real（默认，仅记查询长度/HMAC 哈希与系统出处标签）与 synthetic（手动声明模拟环境才记录查询原文、词项与模型原始引用）。",
        deps: ["四层观测：检索候选 → 实际交付摘录 → 校验前引用 → 校验通过状态", "永不记录：用户原话、完整对话、文献本地全文、整条正文（仅记指纹）", "解耦方式：离线只读，无需 Quality 在线、不引入消息队列"]
      },
      hl_api: {
        id: "hl_api", path: "backend/agent_runtime/quality_api.py", title: "受限本地内部 HTTP 接口（通道 B）", layer: "产品系统 · 回环专用接口",
        summary: "仅在同时满足 DEBUG=True、配置 HERBLENS_QUALITY_API_TOKEN、来源为 127.0.0.1/::1 且 X-HerbLens-Quality-Token 按字节恒时校验通过时响应，否则一律返回 404。提供 /meta/、/retrieval/search/（直调真实 KnowledgeRetrievalService 且不写运行 trace）、/knowledge/<id>/ 三个只读/无副作用接口，绝不暴露原始文献本地全文。",
        deps: ["4 重硬门禁：DEBUG + 令牌 + 回环地址 + hmac.compare_digest", "防误评机制：对比检索代码启动指纹与磁盘指纹，未重启则告警", "同参同限：limit 默认 3、上限 5，与 search_shared_knowledge 一致"]
      },
      qe_trace: {
        id: "qe_trace", path: "quality/backend/qe/traces.py", title: "离线只读观测与 11 类可疑信号", layer: "质量系统 · Quality 后端",
        summary: "离线扫描并按 trace_id 聚合 JSONL 事件，计算 11 类规则可疑信号（如阶段 3 未检索、无正文只看标签、引用被剔除、重复查询、知识变更等）作为人工排查提示，绝不直接认定为 Badcase。读取时将记录指纹与当前知识库比对，明确标注「原样保存 / 与当前内容一致 / 无法还原」，防止用修改后的知识冒充历史证据。",
        deps: ["数据源：只读 backend/var/retrieval-traces/*.jsonl", "历史证据还原：原样摘录 + SHA-256 指纹比对", "规则信号定位：仅提示人工关注点 ≠ Badcase"]
      },
      qe_eval: {
        id: "qe_eval", path: "quality/backend/qe/herblens.py · evaluation.py", title: "评测执行与基线版本对比引擎", layer: "质量系统 · Quality 后端",
        summary: "通过 HerbLensClient 经受限回环 HTTP 调用产品真实检索服务（不另写检索逻辑），按关键证据点 + 可接受参考来源判定每点为「已交给模型 / 仅在条目正文 / 缺失」。字面短语匹配作为初筛，可选启用 AI 语义评价（须提供可核对的逐字引用，核对失败自动回退初筛并标记人工复核）。每次运行完整记录 Git 提交、代码/知识库指纹与评测集哈希以支持基线对比。",
        deps: ["隔离保障：AST 双向测试 test_isolation.py 严禁互导 Python 包", "防旧代码误评：检测到 HerbLens 修改未重启时默认拒绝运行", "独立计数：HerbLens 不可用等基础设施异常单独计数"]
      },
      qe_store: {
        id: "qe_store", path: "quality/backend/qe/storage.py · curation.py", title: "无数据库分级存储与 Git 隐私边界", layer: "质量系统 · 存储边界",
        summary: "Quality 后端无数据库，全部采用原子写 JSON 文件并按隐私边界严格分目录：quality/local/ 存放问题记录、Badcase 快照、诊断报告、案例草稿、评测运行明细与调用计数（Git 忽略，可能含真实健康信息）；仅经人工改写并审核通过的合成评测案例写入 Git 跟踪的 quality/datasets/。",
        deps: ["不入 Git：backend/var/ 与 quality/local/", "纳入 Git：quality/datasets/（审核后的合成评测案例）", "产品保护：不访问 HerbLens SQLite、不写入 HerbLens 目录"]
      },
      qe_ui: {
        id: "qe_ui", path: "quality/frontend/src/App.vue", title: "独立 Vue 3 质量工作台（:5174）", layer: "质量系统 · Quality 前端",
        summary: "完全独立于 HerbLens 聊天界面（仅代理 /quality-api 到 Quality 后端 :8100），共 4 页：检索记录、问题审核、评测集、评测实验。顶部状态栏实时监测 HerbLens 连接、代码重启状态、知识库指纹与模型每日调用限额；v0.1 修缮新增零依赖白名单安全 Markdown 渲染（AI 逐字引用保持纯文本核对）与零依赖堆叠条可视化。",
        deps: ["四页分工：检索记录 · 问题审核 · 评测集 · 评测实验", "安全渲染：markdown.ts 先 HTML 转义再生成白名单标签", "可视化：StackBar.vue 耗时时间线 / 结论与证据点分布 / 版本变化"]
      },
      boundary_rules: {
        id: "boundary_rules", path: "quality/backend/qe/tests/test_isolation.py · docs/quality-engineering.md", title: "双系统隔离、会话与隐私红线", layer: "全局边界红线",
        summary: "为何分离：将开发期质量诊断、评测集与实验记录从产品运行时解耦，确保 Quality 可独立启停、测试及未来整体拆分，且绝不污染产品代码与数据库。隐私与数据边界：正式会话记录、无痕临时 0 采集；real 默认不存查询原文与模型自由引用，发往远端诊断前须完整预览并绑定载荷哈希逐条授权；真实健康信息严禁进入 Git 公开仓库。",
        deps: ["代码隔离：IsolationTests AST 双向验证零 import 泄漏", "远端诊断授权：real 记录须预览并绑定载荷哈希勾选确认", "独立模型配额：QUALITY_LLM_* 独立配置并按日限额"]
      }
    },
    flywheel: {
      f1: {
        id: "f1", path: "backend/agent_runtime/retrieval_trace.py · qe/traces.py", title: "01 · 检索记录（JSONL + 11 类可疑信号）", layer: "观测起点",
        summary: "HerbLens 正式会话自动追加 JSONL 检索记录，Quality 离线按 trace_id 聚合展示候选去向、交付摘录、引用校验、证据指纹还原与 11 类规则可疑信号（仅作排查提示，不直接标为 Badcase）。",
        deps: ["输入：backend/var/retrieval-traces/YYYY-MM-DD.jsonl", "无痕临时会话绝不进入此链路"]
      },
      f2: {
        id: "f2", path: "quality/backend/qe/findings.py · qe/llm.py", title: "02 · 问题诊断（AI 辅助结构化提案 / 手动记录）", layer: "诊断分析",
        summary: "由人工在检索记录页按需触发（无批量定时自动分析）。仅发送单轮记录、可疑信号、条目目录与涉及条目当前正文（不含对话历史与文献本地全文）；real 记录发远端模型须预览授权。输出结构化 5 层分类与待验证根因假设，也可纯手动记录。",
        deps: ["5 层问题分类：检索 / 证据提供 / 引用 / 知识库 / 其他", "模型输出不符结构则拒绝，不生成问题记录"]
      },
      f3: {
        id: "f3", path: "quality/backend/qe/findings.py", title: "03 · 人工审核（第一道人工门禁）", layer: "人工把关",
        summary: "所有 AI 提案均以「待审核」进入问题审核页。人工核对实际摘录、信号与证据还原后决定「驳回」或「采纳 / 修改后采纳」。只有经人工确认才可进入 Badcase 状态。",
        deps: ["状态机：待审核 → 已驳回，或 待审核 → Badcase · 待解决", "驳回记录留痕但不进入评测集构建"]
      },
      f4: {
        id: "f4", path: "quality/backend/qe/findings.py", title: "04 · Badcase（待解决问题记录）", layer: "问题沉淀",
        summary: "诊断与 Badcase 合并为同一「问题记录」对象，保存在本地 Git 忽略目录 quality/local/findings/，附带当时的检索记录快照，避免后续知识库变动导致问题上下文丢失；解决时可关联验证用评测运行。",
        deps: ["后续流转：Badcase · 待解决 → 已解决 / 不修复", "本地存储：quality/local/findings/（不入 Git）"]
      },
      f5: {
        id: "f5", path: "quality/backend/qe/curation.py", title: "05 · 合成评测案例草稿（规则脱敏改写）", layer: "案例构建",
        summary: "从已采纳的 Badcase 按确定性规则生成草稿（不调用模型），存于本地 quality/local/drafts/。因 real 真实记录不保存查询原文，草稿的 query 字段默认为空，须人工改写为不含真实健康信息的合成场景并补充可接受来源与关键证据点。",
        deps: ["隐私保护：真实健康信息严禁直搬入草稿与 Git", "关键标准：acceptable_sources + evidence_points（不绑固定切片）"]
      },
      f6: {
        id: "f6", path: "quality/backend/qe/curation.py · dataset.py", title: "06 · 人工审核入库（第二道人工门禁）", layer: "人工把关",
        summary: "人工在评测集页逐条复核并勾选确认「已改写为不含真实健康信息的合成内容」，校验 Schema 通过后正式晋升写入 Git 跟踪的 quality/datasets/stage3-evidence/cases/<case_id>.json（review.status = approved）。",
        deps: ["入库目录：quality/datasets/（唯一纳入 Git 的评测数据）", "当前 20 个初始案例均为 pending，待逐条人工审核"]
      },
      f7: {
        id: "f7", path: "quality/backend/qe/evaluation.py · herblens.py", title: "07 · 评测执行（调真实检索 + 双层判定）", layer: "回归评测",
        summary: "填写实验问题与假设后，通过受限本地 HTTP 逐案调用 HerbLens 真实检索服务。字面短语匹配先做初筛（标注「初筛结论」），可选启用 AI 语义评价并强制校验逐字引用（核对失败自动回退初筛）；基础设施异常单独计数。",
        deps: ["三档证据点：已交给模型（摘录）/ 仅在正文 / 缺失", "单案结论：通过 / 部分通过 / 失败（缺口类以空检为通过）"]
      },
      f8: {
        id: "f8", path: "quality/backend/qe/evaluation.py · RunCompare.vue", title: "08 · 基线与版本对比（可复核证据）", layer: "版本对照",
        summary: "将某次已完成运行设为基线，与任意新运行对比结论分布、改善与退化案例、必需证据点覆盖与命中变化，同时核对 Git 提交、检索代码指纹、知识库指纹、评测集哈希与判定规则版本，区分检索改动与评测变动。",
        deps: ["本地明细：quality/local/runs/（不入 Git）", "可视化：堆叠分布条 + 逐案例改善/退化清单"]
      },
      f9: {
        id: "f9", path: "docs/quality-engineering.md", title: "09 · 人工决定是否优化 RAG（第三道人工门禁）", layer: "人工把关",
        summary: "开发者基于基线对比与根因验证结果，人工决定是否调整 HerbLens 检索策略、摘录边界或知识库内容；修改并重启 HerbLens 后再次跑评测回归验证。Quality 绝不自动调参、绝不自动改代码或修改知识库。",
        deps: ["严守底线：无自动调参 · 无自动改库 · 无自动发布", "回归验证：修改检索代码并重启 HerbLens 后重跑对比"]
      }
    },
    baseline: {
      branch: "feat/quality-engineering",
      commit: "483c229",
      baselineCommit: "7bfbec4 / bce5133",
      kbFingerprint: "d4ee4cfda5915d30",
      datasetId: "stage3-evidence",
      totalCases: 20,
      passed: 15,
      partial: 5,
      failed: 0,
      infraErrors: 0,
      requiredPointsTotal: 36,
      pointsDelivered: 29,
      pointsBodyOnly: 7,
      pointsMissing: 0,
      tests: "HerbLens 60 · Quality 后端 67 · Quality 前端 13",
      disclaimer: "以上为「初始基线 · 字面初筛结论」，20 个合成案例当前均处于 pending 待人工逐条审核状态，仅反映当前试点检索与摘录现状，绝不能包装为系统整体准确率。",
      findingNote: "5 个部分通过案例均指向摘录仅截取单个段落（如版本差异只取到二级标题、组合条件位于相邻段、超出 360 字截断），为后续首次检索优化实验提供了明确切入点。"
    },
    roadmap: {
      done: [
        "双系统物理隔离（AST 双向测试零互导）与两条受控交换通道（JSONL + 受限回环 HTTP）",
        "检索观测与 11 类规则可疑信号、历史证据 SHA-256 指纹还原与耗时时间线",
        "AI 辅助结构化诊断（含 real 记录远端发送预览授权与每日限额）及纯手动记录",
        "人工审核与 Badcase 生命周期管理、规则生成合成案例草稿与审核入库",
        "检索模块评测（字面初筛 + 可选带逐字引用核对的 AI 语义评价）与基线版本对比",
        "独立 Vue 3 四页质量工作台（零依赖安全 Markdown 渲染与堆叠条可视化）"
      ],
      next: [
        "人工逐条审核 20 个初始合成评测案例并重跑确认基线",
        "围绕已暴露的摘录截断与跨段边界开展首次检索策略优化实验与回归对比",
        "按真实 Badcase 与新专题持续扩充高质量合成评测案例",
        "后续演进完整 Agent 端到端流程评测（覆盖「引用是否支持结论」回归验证）"
      ],
      notNow: [
        "向量库 / 分块 / Embedding / 重排空壳",
        "自动调参 / 自动修改知识库或提示词",
        "批量定时自动分析 / 消息队列 / 数据仓库"
      ]
    }
  }
};
