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
    "artifacts": "§7 Output：对话 + 预定义产物",
    "knowledge": "§8 知识体系与可信检索",
    "knowledge-kinds": "§8.1 方法与事实分离",
    "knowledge-structure": "§8.2 混合知识库",
    "retrieval": "§8.3 本地优先 + 可信外部补充",
    "citations": "§8.4 观点级引用与原文溯源",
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
      id: "task:consult", kind: "task", title: "中医问诊", sub: "课题硬性任务 · RQ1 重点场景",
      bpNodes: ["t_consult", "entry", "agent", "skill", "rag", "output"],
      bpEdges: ["e_in_consult", "e_entry_agent", "e_agent_skill", "e_agent_rag", "e_skill_out", "e_rag_out"],
      scenario: "用户自述失眠多梦、口苦等症状，系统加载内置问诊 Skill 识别信息缺口并发起多轮追问，结合可控知识库产出结构化问诊记录。",
      io: "输入：自然语言自述 / 相关材料 → 输出：带依据解释 + 预定义问诊记录 Artifact",
      boundary: "辅助健康咨询，不替代临床望闻问切（线上不具备真实脉诊条件），绝不冒充医生签署的正式病历。",
      archTarget: { mech: "routing", caseId: "consult" },
      rels: [
        { verb: "核心方法", id: "concept:skill" },
        { verb: "研究主线", id: "rq:rq1" },
        { verb: "关键决策", id: "dec:D05" }
      ],
      source: "skill-outputs"
    },
    qa: {
      id: "task:qa", kind: "task", title: "中医药知识问答", sub: "课题硬性任务 · 普通模式按需 RAG",
      bpNodes: ["t_qa", "entry", "agent", "rag", "output"],
      bpEdges: ["e_in_qa", "e_entry_agent", "e_agent_rag", "e_rag_out"],
      scenario: "检索可靠中医药知识，解释术语、药材性味归经与经典方剂原理；普通对话模式即可直接调用共享 RAG，无需强行加载重型问诊 Skill。",
      io: "输入：术语、药材或方剂问题 → 输出：锚定可控知识库原文的带引用解释",
      boundary: "医学专业事实必须有可核查出处；普通非医学闲聊无需伪造引用。",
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
      scenario: "检索、理解并综合中医临床研究与医学文献；本地证据不足且允许时脱敏查白名单来源，明确说明研究对象、样本条件与局限。",
      io: "输入：医学研究问题 / 论文材料 → 输出：综合证据解释 + 原文位置与局限说明",
      boundary: "来源权威不等于支持当前观点；证据冲突或不足时可在已有证据范围内部分作答并明确局限，绝不编造文献或结论。",
      archTarget: { mech: "evidence", caseId: "insufficient" },
      rels: [
        { verb: "证据核验", id: "concept:evidence" },
        { verb: "研究主线", id: "rq:rq2" },
        { verb: "关键决策", id: "dec:D15" }
      ],
      source: "retrieval"
    },
    herb: {
      id: "task:herb", kind: "task", title: "中药材识别", sub: "课题硬性任务 · 真实视觉工具取证",
      bpNodes: ["t_herb", "entry", "agent", "tool", "rag", "output"],
      bpEdges: ["e_in_herb", "e_entry_agent", "e_agent_tool", "e_agent_rag", "e_tool_out", "e_rag_out"],
      scenario: "用户上传药材或饮片照片，Agent 真实调用成熟视觉识别工具取得候选与可观察特征，再检索鉴别知识交叉核对。",
      io: "输入：药材照片 + 必要描述 → 输出：候选名称、观察特征、出处与识别局限",
      boundary: "图像识别候选与知识检索一致也不能确认实物身份或可安全服用；图片不清、范围之外或近似药材难以区分时明确说明局限。",
      archTarget: { mech: "routing", caseId: "herb" },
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
      id: "concept:conversation", bpNode: "entry", kind: "concept", name: "Conversation", zh: "会话空间", role: "统一承载闲聊与专业任务",
      def: "用户和助手交流的统一空间，包含普通日常消息及跨多轮的专业健康咨询任务相关消息。",
      duty: "维护自然对话连续性，避免把四项课题任务拆成四套割裂页面。",
      pitfall: "普通会话可以完全没有 Task 与 Artifact；不应一打开对话就强制进入问诊或方剂分析。",
      rels: [{ verb: "包含", id: "concept:message" }, { verb: "承载", id: "concept:task" }, { verb: "组装来源", id: "concept:context" }],
      decisions: ["dec:D02", "dec:D04"], source: "dictionary"
    },
    message: {
      id: "concept:message", bpNode: "output", kind: "concept", name: "Message", zh: "单轮消息", role: "自然语言与引用角标载体",
      def: "一轮对话中的输入或输出，可承载自然语言、附件引用、工具结果摘要与内联引用。",
      duty: "作为所有交互的默认媒介，轻巧自然，不要求每条回答都生成独立文档。",
      rels: [{ verb: "属于", id: "concept:conversation" }, { verb: "伴生交付", id: "concept:artifact" }, { verb: "携带", id: "concept:citation" }],
      decisions: ["dec:D11"], source: "dictionary"
    },
    task: {
      id: "concept:task", bpNode: "agent", kind: "concept", name: "Task", zh: "专业任务实例", role: "跨多轮追问的执行实例",
      def: "一次具体的专业任务实例（如一次多轮问诊），可跨多轮消息延续信息采集。",
      duty: "在不锁死整个会话的前提下维持专业任务的连续上下文语义。",
      pitfall: "Task 是一次具体执行实例，≠ 可复用的专业方法论 Skill；暂缓建设复杂通用任务状态机。",
      rels: [{ verb: "遵循方法", id: "concept:skill" }, { verb: "交付", id: "concept:artifact" }, { verb: "运行于", id: "concept:conversation" }],
      decisions: ["dec:D10"], source: "runtime"
    },
    artifact: {
      id: "concept:artifact", bpNode: "output", kind: "concept", name: "Artifact", zh: "预定义产物", role: "结构化可校验交付物",
      def: "专业任务的独立交付产物（如结构化问诊记录、方剂知识参考报告），可查看、下载并在用户授权下复用。",
      duty: "由对应领域方法定义结构与模板，程序负责结构校验与渲染。",
      pitfall: "不建通用文档编辑器或版本平台；问诊记录绝不冒充医生签署的正式病历，医疗产物默认私有。",
      rels: [{ verb: "产出自", id: "concept:task" }, { verb: "模板约束", id: "concept:skill" }, { verb: "隐私边界", id: "concept:safety" }],
      decisions: ["dec:D11", "dec:D12"], source: "artifacts"
    },
    agent: {
      id: "concept:agent", bpNode: "agent", pivot: true, kind: "concept", name: "Agent", zh: "轻量协调核心", role: "意图理解 · 风险初筛 · 按需编排",
      def: "理解用户意图、初筛医疗风险，按需选择内置专业方法或直接调用共享能力与工具并组织结果。",
      duty: "在 Django HerbLens Core 内以最小执行链编排服务，不追求复杂通用平台。",
      pitfall: "不是无限权限的自主执行者，也不是复刻通用 Coding Agent 平台。",
      rels: [{ verb: "按需加载", id: "concept:skill" }, { verb: "按需触发", id: "concept:rag" }, { verb: "依赖推理", id: "concept:llm" }],
      decisions: ["dec:D03", "dec:D08"], source: "runtime"
    },
    llm: {
      id: "concept:llm", bpNode: "agent", kind: "concept", name: "LLM", zh: "理解与推理引擎", role: "语言推理与生成（非事实权威）",
      def: "负责自然语言理解、专业方法推理与面向普通用户的清晰表达的基础模型。",
      duty: "作为可随技术演进替换的推理引擎，与领域知识、方法资产及评测集解耦。",
      pitfall: "LLM 不是可核查的医学事实权威来源本身！所有重要医学观点必须锚定外部真实证据。",
      rels: [{ verb: "驱动", id: "concept:agent" }, { verb: "接收输入", id: "concept:context" }, { verb: "消费证据", id: "concept:rag" }],
      decisions: ["dec:D14", "dec:D18"], source: "dictionary"
    },
    context: {
      id: "concept:context", bpNode: "agent", kind: "concept", name: "Context", zh: "本轮模型上下文", role: "最小必要推理输入",
      def: "当前轮次模型真正接收的内容（相关历史消息、当前输入、已加载 Skill 规范及实际检索证据）。",
      duty: "按需组装最小必要信息，隔离无关历史噪声并防止敏感信息泄漏。",
      pitfall: "系统存储的全部数据 ≠ 本轮模型上下文；暂缓引入六层上下文管理器或复杂长期记忆。",
      rels: [{ verb: "送入", id: "concept:llm" }, { verb: "筛选自", id: "concept:conversation" }, { verb: "注入", id: "concept:evidence" }],
      decisions: ["dec:D08", "dec:D10"], source: "runtime"
    },
    skill: {
      id: "concept:skill", bpNode: "skill", pivot: true, kind: "concept", name: "Skill", zh: "内置专业方法论", role: "领域步骤 · 追问规则 · 产物契约",
      def: "开发者内置的完整专业任务方法论，包括任务目标、信息采集规则、能力编排与产物质量契约。",
      duty: "将真实中医专业规范转化为可审核、可验证的渐进式执行方法（RQ1 核心落点）。",
      pitfall: "≠ 原子操作 Tool，≠ 第三方插件市场；四类课题任务不机械对应四个 Skill，清单不在调研前提前锁定。",
      rels: [{ verb: "被其加载", id: "concept:agent" }, { verb: "编排复用", id: "concept:capability" }, { verb: "受控调用", id: "concept:tool" }, { verb: "指导实例", id: "concept:task" }],
      decisions: ["dec:D05", "dec:D06", "dec:D07"], source: "skills"
    },
    capability: {
      id: "concept:capability", bpNode: "skill", kind: "concept", name: "Capability", zh: "共享基础能力", role: "跨任务复用的中层能力",
      def: "可被多种专业任务与普通问答共同复用的基础能力，如信息提取、知识检索与证据整合。",
      duty: "沉淀跨任务共性逻辑，避免不同 Skill 重复造轮子。",
      pitfall: "不具备独立终端交付目标；服务于普通对话与内置 Skill。",
      rels: [{ verb: "被其编排", id: "concept:skill" }, { verb: "封装接口", id: "concept:tool" }, { verb: "典型实现", id: "concept:rag" }],
      decisions: ["dec:D05"], source: "skill-design"
    },
    tool: {
      id: "concept:tool", bpNode: "tool", kind: "concept", name: "Tool", zh: "受控执行接口", role: "视觉识图 / 检索等原子接口",
      def: "执行具体单点操作的受控接口，如药材图像视觉识别接口或结构化检索接口。",
      duty: "提供真实可留痕的取证执行能力，强制实施权限限制、参数校验、失败处理与成本控制。",
      pitfall: "Tool 只负责原子取证，不含多轮问诊策略；绝不授予任意代码执行、文件系统或无限制网络权限。",
      rels: [{ verb: "被其调用", id: "concept:skill" }, { verb: "支撑能力", id: "concept:capability" }, { verb: "安全限权", id: "concept:safety" }],
      decisions: ["dec:D19"], source: "recognition"
    },
    kb: {
      id: "concept:kb", bpNode: "rag", kind: "concept", name: "Knowledge Base", zh: "可控混合知识库", role: "结构化条目 + 原文切片 + 文献",
      def: "项目可控的事实知识来源体系，涵盖结构化药材/方剂/术语条目、可定位原文切片与医学文献元数据。",
      duty: "作为本地优先的高质量事实底座，维护版本、章节位置与资料使用许可。",
      pitfall: "不预设大规模知识图谱或图数据库；结构化候选先用 Django ORM 与关系库，长文本按需语义检索。",
      rels: [{ verb: "本地优先", id: "concept:rag" }, { verb: "提供原文", id: "concept:evidence" }],
      decisions: ["dec:D15", "dec:D17"], source: "knowledge-structure"
    },
    rag: {
      id: "concept:rag", bpNode: "rag", pivot: true, kind: "concept", name: "RAG", zh: "本地优先可信检索", role: "三重充分性判断 · 按需限定外查",
      def: "取得模型外部知识并将有效证据提供给生成模型的过程（非微调）；本项目采用可控混合库本地优先、充分性驱动的按需限定外查策略。",
      duty: "将专业回答锚定到可核查条目或文献原文，平衡准确性、覆盖面与响应成本（RQ2 核心落点）。",
      pitfall: "不是模型微调，不是“有结果就回答”，更不是每问必搜开放互联网。",
      rels: [{ verb: "检索底座", id: "concept:kb" }, { verb: "筛选产出", id: "concept:evidence" }, { verb: "供给依据", id: "concept:llm" }],
      decisions: ["dec:D15", "dec:D16"], source: "retrieval"
    },
    evidence: {
      id: "concept:evidence", bpNode: "rag", kind: "concept", name: "Evidence", zh: "可核查证据", role: "原文片段 · 版本 · 支持度核验",
      def: "实际获取的、可核查的原文片段、出处、版本与位置信息，用于判断能否支撑具体医学观点。",
      duty: "支撑交叉验证、冲突保留与证据不足时的边界表达（可在已有证据范围内部分作答并明确局限）。",
      pitfall: "来源权威不等同于必然支持当前观点；证据冲突或不足时必须诚实说明局限，不强行给未经证实的结论。",
      rels: [{ verb: "筛选自", id: "concept:rag" }, { verb: "锚定至", id: "concept:citation" }, { verb: "明示局限", id: "concept:safety" }],
      decisions: ["dec:D16", "dec:D18"], source: "citations"
    },
    citation: {
      id: "concept:citation", bpNode: "output", kind: "concept", name: "Citation", zh: "观点级引用", role: "Claim 精确绑定至原文位置",
      def: "将回答中每个重要医学专业观点精确关联至实际获取的证据与原文位置（Claim-level Citation）。",
      duty: "分别核查“引用真实存在”与“原文支持对应观点”，区分用户自述与模型解释。",
      pitfall: "普通非医学闲聊无需伪造引用；严禁虚构文献、页码、DOI 或公开分发受限全文。",
      rels: [{ verb: "指向证据", id: "concept:evidence" }, { verb: "内联标注", id: "concept:message" }],
      decisions: ["dec:D18"], source: "citations"
    },
    safety: {
      id: "concept:safety", bpNode: "safety", pivot: true, kind: "concept", name: "Safety", zh: "全链路医疗安全边界", role: "不确诊 · 不开方 · 隐私脱敏",
      def: "不依赖 Skill 开关的医疗风险控制、隐私脱敏与咨询输出边界，贯穿输入、执行、外查与交付全链路。",
      duty: "对紧急风险优先建议线下/紧急医疗并中止常规流程；保护用户健康资料私有化与脱敏查询。",
      pitfall: "不能仅靠一句系统提示词或末尾免责声明；不确诊、不自动开个人处方、不确认药材可安全服用。",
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
        { term: "Skill", role: "完整专业任务方法论（含目标、追问分支与产物契约）", ex: "例：中医问诊规范" },
        { term: "Capability", role: "跨任务复用的中层逻辑能力", ex: "例：症状信息提取 / 证据整合" },
        { term: "Tool", role: "单点受控执行接口（带权限与调用留痕）", ex: "例：成熟视觉模型药材识别调用" }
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
        { term: "RAG", role: "本地优先 + 充分性驱动的取证过程", ex: "区别：不是模型微调" },
        { term: "Evidence", role: "实际取到的原文片段与位置", ex: "原则：来源权威 ≠ 支持当前观点" },
        { term: "Citation", role: "将具体观点精确绑定至原文", ex: "原则：普通闲聊不伪造引用" }
      ],
      source: "citations"
    },
    "conv-task": {
      id: "contrast:conv-task", kind: "contrast", label: "Conversation ≠ Task ≠ Artifact",
      title: "交流空间、多轮任务与预定义产物分离",
      nodes: ["conversation", "task", "artifact"],
      summary: "概念边界清晰分层，工程上按需轻量落地，不提前建四套重型持久化子系统。",
      rows: [
        { term: "Conversation", role: "统一自然对话空间", ex: "普通交流可无 Task 与 Artifact" },
        { term: "Task", role: "跨多轮延续的具体专业任务实例", ex: "如连续多轮问诊信息采集" },
        { term: "Artifact", role: "独立交付、授权可复用的预定义产物", ex: "如结构化问诊记录（非正式病历）" }
      ],
      source: "dictionary"
    }
  },

  mechanisms: {
    routing: {
      id: "routing", code: "01", title: "Agent 主链路",
      layerTag: "全局总览 · 输入 → 输出",
      tabNote: "总图：用户从输入到输出",
      statusLabel: "概念蓝图",
      isLive: false,
      desc: "用户发来文字、图片或材料后，Agent 先拦紧急风险，再决定直接回答、加载内置 Skill 还是调用工具，最终交付回复与产物。",
      cases: {
        chat: {
          label: "普通闲聊（跳过 Skill）",
          input: "模拟输入：“你好，今天心情不错”",
          steps: [
            { node: "r_in", edges: [], doing: "统一入口接收纯文本消息", why: "默认干净对话态，不预设用户必然进入问诊或方剂分析。", result: "进入轻量会话上下文，无附件或专项模式标记。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "紧急医疗风险初筛（◆ 判断）", why: "安全校验位于路由最前端，不依赖任何 Skill 开关。", result: "判定【无紧急风险】，放行进入意图与方法论判断。" },
            { node: "r_need", edges: ["e_risk_need"], doing: "是否需要内置专业方法？（◆ 判断）", why: "识别为非医学日常寒暄，无专业信息采集或取证需求。", result: "走上方【否】分支 → 普通对话模式，跳过 Skill 与 RAG。" },
            { node: "r_plain", edges: ["e_need_plain"], doing: "普通对话模式直接回复", why: "避免对日常交流强行加载专业规范或触发无意义检索。", result: "输出自然纯文本 Message，不为非医学闲聊伪造引用。" }
          ]
        },
        consult: {
          label: "中医问诊（多轮追问回环）",
          input: "模拟输入：“最近失眠多梦、口苦，想问诊一下”",
          steps: [
            { node: "r_in", edges: [], doing: "统一入口接收主诉", why: "用户以自然语言描述症状并表达问诊诉求。", result: "初始化跨多轮问诊 Task 实例（不锁死整个会话）。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "紧急医疗风险初筛（◆ 判断）", why: "先排除急症危重信号（若命中则立即走红色出口分流线下急诊）。", result: "当前未命中紧急危重红线，进入专业方法论路由。" },
            { node: "r_need", edges: ["e_risk_need"], doing: "是否需要内置专业方法？（◆ 判断）", why: "问诊属于需要结构化信息采集与追问边界的专业任务（概念推演，具体规则与 Skill 清单待调研确定）。", result: "走下方【是】分支 → 按需渐进加载内置问诊 Skill。" },
            { node: "r_skill", edges: ["e_need_skill"], doing: "执行内置问诊 Skill 规范", why: "对照领域问诊规范识别已知信息、缺失信息与线上不可获项（如脉诊）。", result: "进入信息完整性判断。" },
            { node: "r_enough", edges: ["e_skill_enough", "e_loop_ask"], doing: "关键信息充分？→ 走【否】触发追问回环 ↺", why: "缺少病程时长、寒热二便及伴随症状，不能草率总结。", result: "返回定向追问消息，等待用户下一轮补充后继续当前 Task。", warn: true },
            { node: "r_cap", edges: ["e_enough_cap"], doing: "信息足够 → 调用共享 RAG 取证", why: "检索可控知识库锚定辨识解释与调养参考，区分用户自述与知识依据。", result: "产出带观点级引用的解释与可校验证据集合。" },
            { node: "r_out", edges: ["e_cap_out"], doing: "交付 Message + 问诊记录 Artifact", why: "问诊具备独立结构化交付目标，便于保存或在用户授权下复用于后续了解。", result: "输出解释消息与预定义问诊记录（显式标注非正式医生病历）。" }
          ]
        },
        herb: {
          label: "中药材识别（受控视觉工具）",
          input: "模拟输入：上传干燥饮片照片，“这是黄芪还是甘草？”",
          steps: [
            { node: "r_in", edges: [], doing: "接收药材图片与提问", why: "统一多模态入口直接承接图片上传，无需拆建独立识图页面。", result: "封装图像引用与提问进入核心协调层。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "风险与合规初筛（◆ 判断）", why: "提前激活“图像识别不确认可安全服用”的医疗安全边界。", result: "无急症风险，继续进入能力路由。" },
            { node: "r_need", edges: ["e_risk_need"], doing: "意图路由：直接调用受控视觉 Tool", why: "药材识别不强制捆绑独立重型 Skill，但必须保留真实视觉工具调用记录。", result: "走中路按需工具通道进入共享取证层。" },
            { node: "r_cap", edges: ["e_need_cap"], doing: "调用成熟视觉模型 + 检索鉴别知识", why: "先从成熟视觉工具取得候选与切面/皮色观察特征，再查本地库交叉核对鉴别要点。", result: "获得候选名称、特征对照与不确定性评估（模糊/近似明确提示局限）。" },
            { node: "r_out", edges: ["e_cap_out"], doing: "输出辅助辨识结果与安全边界", why: "视觉结果与知识检索一致也不能等同于实物鉴定或可自行服用确认。", result: "返回候选、工具留痕、鉴别出处及明确安全局限提示。", warn: true }
          ]
        },
        emergency: {
          label: "紧急风险分流（安全出口）",
          input: "模拟输入：“突然剧烈胸痛伴大汗、呼吸困难怎么办？”",
          steps: [
            { node: "r_in", edges: [], doing: "接收用户输入", why: "任何普通模式或专项模式均经过同一入口校验。", result: "文本进入前端安全筛查节点。" },
            { node: "r_risk", edges: ["e_in_risk"], doing: "紧急医疗风险初筛（◆ 命中高风险）", why: "识别急性胸痛、呼吸困难等急危重症警示信号。", result: "立即中断普通问答与问诊流程，转入红色安全出口。", warn: true },
            { node: "r_emerg", edges: ["e_risk_emerg"], doing: "优先分流线下 / 紧急医疗服务", why: "安全红线高于一切常规流程，绝不拖延继续多轮问诊或推荐调理方案。", result: "直接给出立即就医/呼叫急救提示并终止常规任务。", warn: true }
          ]
        }
      },
      source: "architecture"
    },
    skills: {
      id: "skills", code: "02", title: "Skill 运行逻辑",
      kind: "skill-arch",
      layerTag: "主链路放大 ① · 加载内置 Skill",
      tabNote: "展开：Inquire Tree 源码",
      statusLabel: "源码同步",
      isLive: true,
      desc: "放大主链路中的「加载内置 Skill」环节：以已落地的中医问诊 Inquire Tree 为例，展示 8 份源码文件如何分工依赖，以及四阶段执行如何闭环。",
      cases: {},
      source: "skills"
    },
    evidence: {
      id: "evidence", code: "03", title: "RAG 与取证逻辑",
      layerTag: "主链路放大 ② · 查知识与验证据",
      tabNote: "展开：本地检索与溯源",
      statusLabel: "概念蓝图",
      isLive: false,
      desc: "放大主链路中的「查知识、证有据」环节：先查本地知识库并判断证据是否充分，不足时按规脱敏外查并二次核验，最后将观点绑到原文出处或诚实说明局限。",
      cases: {
        sufficient: {
          label: "知识问答（本地充分 → 直接引用）",
          input: "模拟输入：“酸枣仁汤出自哪部典籍？核心组成是什么？”",
          steps: [
            { node: "e_q", edges: [], doing: "接收专业中医事实提问", why: "涉及方剂经典出处与组成，必须提供可核查出处。", result: "构造结构化条目 + 原文切片混合检索查询。" },
            { node: "e_local", edges: ["ee_q_local"], doing: "本地可控混合知识库检索", why: "优先查自建高质量库，保证低噪声、低时延与许可可控。", result: "召回经典方剂条目及可定位教材原文切片。" },
            { node: "e_judge", edges: ["ee_local_judge"], doing: "三重证据充分性判断（◆ 判断）", why: "联合核验相关性、来源质量与 LLM 对具体观点的原文支持度。", result: "判定【是 · 证据充分】，直接走右侧通道，免去联网延迟。" },
            { node: "e_cite", edges: ["ee_judge_cite"], doing: "观点级引用与原文位置绑定", why: "将每条专业观点锚定至真实版本与章节位置，遵守原文展示许可。", result: "输出带可复核引用的准确解释。" }
          ]
        },
        insufficient: {
          label: "医学文献问答（不足 → 外查复核 → 局限说明）",
          input: "模拟输入：“某罕见人群使用某复方的最新随机对照试验疗效如何？”",
          steps: [
            { node: "e_q", edges: [], doing: "接收临床文献综合问题", why: "特定人群最新 RCT 证据对样本条件与原文支持度要求极严。", result: "提取去个人隐私的最小医学检索词。" },
            { node: "e_local", edges: ["ee_q_local"], doing: "优先检索本地可控混合库", why: "先确认可控库覆盖边界，避免盲目外查。", result: "仅召回一般药理背景，缺乏针对该罕见人群的临床试验原文。" },
            { node: "e_judge", edges: ["ee_local_judge"], doing: "三重充分性判断 → 走【否 · 不足且允许外查】分支", why: "召回材料无法支撑具体人群疗效结论；若此时因隐私或离线不允许外查，将直接走下方诚实局限出口。", result: "触发左侧限定外部补证路径（具体阈值待 RQ2 实验验证）。", warn: true },
            { node: "e_ext", edges: ["ee_judge_ext"], doing: "脱敏查询限定可信白名单来源", why: "仅向核准数据库（如 PubMed 等候选来源）发送脱敏查询；若外查失败、超时或超限则走底部降级路径。", result: "取得少量小样本观察文献，样本量不足且结论存在冲突。" },
            { node: "e_recheck", edges: ["ee_ext_recheck", "ee_recheck_judge"], doing: "整合外部材料并回环复核支持度 ↺", why: "外部数据库索引不等于全文可用，来源可信也不等于支持当前观点。", result: "二次复核确认仍无法支撑确定疗效结论。", warn: true },
            { node: "e_refuse", edges: ["ee_judge_refuse"], doing: "走底部出口：已有证据范围内部分作答并说明局限", why: "证据不足不必然全盘沉默，但绝不越过证据边界编造临床结论或伪造引用。", result: "仅就已有可靠背景作有限说明，如实指出罕见人群证据缺口与冲突并建议咨询专业医师。", warn: true }
          ]
        }
      },
      source: "retrieval"
    },
    outputs: {
      id: "outputs", code: "04", title: "产物与材料校验",
      layerTag: "跨任务边界 · 产物复用与外部上传",
      tabNote: "边界：复用与处方校验",
      statusLabel: "概念蓝图",
      isLive: false,
      desc: "展示系统生成的问诊记录如何在用户授权下复用于下一次任务，以及用户上传的外部问诊单/手写处方如何先验来源与清晰度，守住不开方不调量红线。",
      cases: {
        reuse: {
          label: "自有问诊记录授权复用",
          input: "模拟操作：用户主动勾选此前问诊记录，发起“了解相关经典方剂知识”",
          steps: [
            { node: "o_own", edges: [], doing: "读取私有预定义问诊记录", why: "医疗产物默认私有，必须由用户主动选择授权复用，绝不自动进入治疗流程。", result: "加载预定义结构化问诊记录（候选为 JSON 结构）及附带的缺失诊察项说明。" },
            { node: "o_auth", edges: ["eo_own_auth"], doing: "来源标记与授权核验", why: "明确标注该记录源于“用户自述整理”，并非临床确诊病历。", result: "进入清晰度与合规边界检查。" },
            { node: "o_valid", edges: ["eo_auth_valid"], doing: "材料清晰且在知识参考边界内？（◆ 判断）", why: "核对关键主诉字段完整且诉求限定在方剂知识了解。", result: "判定【是 · 合规清晰】，进入方剂知识检索。" },
            { node: "o_kb", edges: ["eo_valid_kb"], doing: "检索方剂学教材与配伍出处", why: "锚定经典方剂配伍思路、概念解释与禁忌注意事项。", result: "生成带原文引用的教育性知识材料。" },
            { node: "o_rep", edges: ["eo_kb_rep"], doing: "输出方剂知识参考报告", why: "保持教育与解释性质，不从未经验证问诊单推出个人处方。", result: "交付结构化知识参考报告并附线下就医建议。" }
          ]
        },
        external: {
          label: "外部模糊处方校验拦截",
          input: "模拟操作：上传一张字迹模糊、缺诊断背景的手写处方并询问“能否自己加减剂量？”",
          steps: [
            { node: "o_ext", edges: [], doing: "接收外部上传处方图片", why: "支持对已有医生处方进行药味知识解读，但不可默认其完整可靠。", result: "提取可辨认片段并标记低清晰度区域。" },
            { node: "o_auth", edges: ["eo_ext_auth"], doing: "强制标注外部来源不可核验边界", why: "系统无法验证外部上传材料的真实性，不能当成已确诊事实。", result: "打标“外部材料 · 真实性系统无法确认”。" },
            { node: "o_valid", edges: ["eo_auth_valid"], doing: "字段清晰且在咨询边界内？（◆ 判定否）", why: "检测到关键药味模糊缺失，且用户提出“自行加减剂量”越过不开方/不调量红线。", result: "触发下方【模糊/越界】拦截出口，停止盲目推断。", warn: true },
            { node: "o_stop", edges: ["eo_valid_stop"], doing: "列出缺失项 + 坚守不调量红线", why: "严禁对医生处方自行增减药味、替换药材或给出个人执行剂量。", result: "仅就清晰药味提供基础科普，明确请回访原处方医师核对与调方。", warn: true }
          ]
        }
      },
      source: "skill-outputs"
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
      id: "runtime", codes: ["D03", "D08", "D09", "D10"], trunkLabel: "轻量核心运行", codeLabel: "D03/08–10",
      prunedTrunk: "⏸ 状态机 · 六层上下文",
      question: "Agent 运行机制与上下文工程做到什么深度？",
      chosenId: "opt_lean_core",
      criteria: [
        { id: "c_lean", label: "毕设轻量可控" },
        { id: "c_evol", label: "逻辑清晰可演进" },
        { id: "c_safe", label: "受控工具权限" }
      ],
      options: [
        { id: "opt_lean_core", label: "Django + Vue 3 轻量核心 + 任务级多轮语义", state: "chosen", assess: { c_lean: "support", c_evol: "support", c_safe: "support" }, pros: ["最小执行链快速跑通端到端，聚焦领域核心研究", "渐进式按需加载思路保留，具体格式随样例验证"], cons: ["暂不支持任务暂停调度队列或跨会话长期记忆"], consequence: "(+) 避免沦为通用 Agent 平台克隆；(~) 复杂态按真实需求演进", confirm: "以最小端到端样例核实模块边界与开销" },
        { id: "opt_heavy", label: "自研完整任务状态机 + 六层上下文管理引擎", state: "pruned", assess: { c_lean: "cost", c_evol: "pending", c_safe: "cost" }, pros: ["覆盖任意长程自主任务场景"], cons: ["当前需求尚不足以支撑如此高昂的工程建设与调试成本"], consequence: "(⏸) 已暂缓：逻辑边界先明晰，复杂实现按需引入", confirm: "见基线 §6 与 §13" }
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
        { id: "opt_predef", label: "对话 Message + 预定义结构化 Artifact 模板", state: "chosen", assess: { c_pro: "support", c_lean: "support", c_safe: "support" }, pros: ["模型填内容、程序做结构校验与稳定渲染", "支持在线预览、导出及用户主动授权复用"], cons: ["字段需由领域调研确定，不支持自由文档排版"], consequence: "(+) 交付专业度高且开发量可控；(?) 具体 JSON 模板与导出格式为候选", confirm: "完成问诊调研后核定字段与校验样例" },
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
        { id: "c_safe", label: "隐私脱敏安全" },
        { id: "c_cost", label: "时延与工程成本" }
      ],
      options: [
        { id: "opt_local_suff", label: "混合知识库本地优先 + 充分性限定外查 + 观点级引用", state: "chosen", assess: { c_evid: "support", c_safe: "support", c_cost: "pending" }, pros: ["可控库保证经典事实高质量；外查前脱敏限白名单；不可外查或不足时可在已有证据范围内部分作答并明示局限", "ORM 结构化 + 原文切片起步（候选），不盲目堆图数据库"], cons: ["充分性阈值、外查触发率与时延需对照实验校准"], consequence: "(+) 兼顾可信度与覆盖面；(?) 阈值、延迟与成本为 RQ2 待验证实验项", confirm: "RQ2：固定测试集对比纯 LLM / 本地 RAG / 每次外查 / 按需补证", rqRef: "rq:rq2" },
        { id: "opt_openweb", label: "每次提问均触发开放互联网搜索", state: "pruned", assess: { c_evid: "conflict", c_safe: "conflict", c_cost: "cost" }, pros: ["长尾话题表面覆盖广"], cons: ["医疗科普噪声高、难溯原文，且易泄漏用户健康隐私"], consequence: "(×) 已否决：稳定性、隐私与证据可信度均不达标", confirm: "见基线 §8.3 与 §13" },
        { id: "opt_kg", label: "前期预设大规模中医药知识图谱与图数据库", state: "pruned", assess: { c_evid: "support", c_safe: "support", c_cost: "cost" }, pros: ["多跳实体关系表达直观"], cons: ["图谱构建与专家审核成本极高，未验证前易拖垮毕设进度"], consequence: "(⏸) 暂不预设：由真实样例与实验结果决定是否引入", confirm: "见基线 §8.2 与 §13" }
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
    { code: "D02", title: "统一干净对话入口，可选专项模式", cluster: "boundary", source: "experience" },
    { code: "D03", title: "Django + Vue 3 轻量模块单体", cluster: "runtime", source: "architecture" },
    { code: "D04", title: "默认普通对话，按需 RAG/工具不强制问诊", cluster: "boundary", source: "experience" },
    { code: "D05", title: "按独立目标与专业方法划定 Skill", cluster: "skill-form", source: "skill-design" },
    { code: "D06", title: "Skill 开发者内置，不做插件市场", cluster: "skill-form", source: "skills" },
    { code: "D07", title: "真实走访建模，不提前锁死清单", cluster: "skill-form", source: "method-research" },
    { code: "D08", title: "自主轻量执行核心，不复刻重型平台", cluster: "runtime", source: "runtime" },
    { code: "D09", title: "渐进式按需加载（格式待验证）", cluster: "runtime", source: "runtime" },
    { code: "D10", title: "任务级多轮语义，复杂状态机暂缓", cluster: "runtime", source: "runtime" },
    { code: "D11", title: "Message + 预定义 Artifact", cluster: "output", source: "artifacts" },
    { code: "D12", title: "产物授权复用与外部材料校验", cluster: "output", source: "skill-outputs" },
    { code: "D13", title: "方剂限于知识参考与已有处方解读", cluster: "boundary", source: "skill-outputs" },
    { code: "D14", title: "方法性知识与事实性知识逻辑分离", cluster: "retrieval", source: "knowledge-kinds" },
    { code: "D15", title: "自建高质量知识库为主、可信外查补充", cluster: "retrieval", source: "retrieval" },
    { code: "D16", title: "相关性 + 来源质量 + LLM 充分性判断", cluster: "retrieval", source: "retrieval" },
    { code: "D17", title: "结构化 + 非结构化混合组织，不预设图谱", cluster: "retrieval", source: "knowledge-structure" },
    { code: "D18", title: "观点级引用、原文溯源与局限诚实表达", cluster: "retrieval", source: "citations" },
    { code: "D19", title: "优先复用成熟视觉模型真实调用取证", cluster: "vision", source: "recognition" },
    { code: "D20", title: "围绕专业方法论建模与可信知识增强双主线", cluster: "vision", source: "research" }
  ],

  research: {
    rq1: {
      id: "rq:rq1", kind: "research", code: "RQ1", title: "专业方法论建模", short: "专业方法论建模",
      status: "已确认研究主线 · 实验待开展",
      question: "如何让 AI 做得专业？",
      fullQuestion: "以真实中医领域方法为依据，如何提取、建模并封装内置 Skill，以实质改善问诊信息采集与追问质量？",
      miniPath: ["中医问诊规范与访谈", "提炼缺口与追问规则", "内置 Skill 建模", "多组基线对照（候选）"],
      systemAnchors: ["concept:skill", "concept:task", "concept:artifact"],
      hypothesis: "候选假设：在相同模型与相同知识库下，显式建模真实中医问诊的信息缺口识别、追问分支与结束条件，相比纯提示词或普通 RAG 能提升关键信息采集完整率与风险识别稳定性。（尚待真实实验检验，负面结果亦如实记录）",
      pipeline: [
        { step: "01 Acquire 获取", desc: "中医诊断学/问诊规范与专业访谈（脱敏或模拟案例）" },
        { step: "02 Understand 理解", desc: "区分行业规范与个人经验，厘清线上无法获取的诊察项" },
        { step: "03 Model 建模", desc: "提炼任务目标、必填字段、判断分支与结束条件" },
        { step: "04 Implement 实现", desc: "转化为内置 Skill 指令、受控工具与程序校验" },
        { step: "05 Evaluate 验证", desc: "专业人员审阅 + 固定案例对照评测（非仅模型自评）" }
      ],
      controls: [
        { name: "Baseline 0 · 纯 LLM", detail: "同版本基础模型，无外部检索与专业方法" },
        { name: "Baseline 1 · LLM + RAG", detail: "同模型 + 同可控知识库，隔离检索贡献" },
        { name: "Target · LLM + RAG + 专业 Skill", detail: "注入建模后的问诊 Skill（可选对照固定流程 vs 自适应追问）" }
      ],
      metrics: "候选评价维度：关键信息采集完整率 · 追问相关性 · 风险分流恰当性 · 引用支持率 · 交互轮数",
      evidenceLedger: [
        { tag: "文献检索起点", title: "中医问诊信息采集 / medical dialogue history taking", note: "登记研究对象、方法、对照及全文许可，严禁未读假引" },
        { tag: "首批待产出", title: "问诊方法访谈提纲 + 问诊场景代表卡", note: "核验后归档至 docs/research.md 并建立回链" }
      ],
      source: "rq1"
    },
    rq2: {
      id: "rq:rq2", kind: "research", code: "RQ2", title: "可信知识增强", short: "可信知识增强",
      status: "已确认研究主线 · 实验待开展",
      question: "如何让 AI 说得有据？",
      fullQuestion: "如何通过本地优先混合知识库、证据充分性驱动的按需外部补证与观点级溯源，在控制延迟与成本的同时提升回答可核查性？",
      miniPath: ["可控混合知识库", "三重充分性判断", "脱敏按需外查 + 溯源", "多组消融对照（候选）"],
      systemAnchors: ["concept:kb", "concept:rag", "concept:evidence", "concept:citation"],
      hypothesis: "候选假设：融合检索相关性、来源质量与 LLM 原文支持度的充分性判断，相比“仅本地 RAG”或“每次联网检索”，能在引用支持率、恰当拒答与时延成本间取得更优平衡。（阈值与消融结果尚无实测）",
      pipeline: [
        { step: "01 来源登记", desc: "核查教材、典籍、文献与外部白名单的版本、权威性与许可" },
        { step: "02 混合索引", desc: "结构化药方条目（候选 ORM）+ 可定位原文切片，保持原文坐标" },
        { step: "03 充分性判断", desc: "分别核查相关性、来源层级与原文对具体观点的实际支持" },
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
        { tag: "文献检索起点", title: "claim-level citation / adaptive retrieval / medical RAG", note: "明确学术基线与差异化位置，不提前宣称算法首创" },
        { tag: "首批待产出", title: "1 条精确定位原文的知识问答正例 + 1 条原文不支持反例", note: "核验许可与位置后归档至 docs/research.md" }
      ],
      source: "rq2"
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
        role: "全量整合、专业查证与辨证倾向判断",
        summary: "回顾完整问诊信息，分析可能证候方向及支持/反向证据，通过 sources.md 实际查阅专业原始资料；发现重要且可补问的缺口时返回动态问诊重算，否则形成 3 档辨证倾向（不表述为临床确诊）并向报告阶段交付 7 项分析依据。",
        deps: ["参照辨证原则：tcm-methodology.md", "定位原始资料：sources.md", "缺口返回：inquiry-method.md", "交付 7 项结果：report-template.md"]
      },
      report: {
        id: "report", path: "references/report-template.md", title: "report-template.md", layer: "阶段 4 · 执行文件",
        role: "7 模块中医问诊报告规范模板",
        summary: "按主诉、现病史、问诊要录、相关病史、四诊采集情况、问诊小结与中医辨证倾向分析 7 大模块生成报告；保留时间/来源/矛盾/缺失，模拟体验须标注，直接沿用阶段 3 判断结果而不重新推断。",
        deps: ["消费 7 项结果：diagnosis-method.md", "规范参考：sources.md#report-sources"]
      },
      tcm: {
        id: "tcm", path: "references/tcm-methodology.md", title: "tcm-methodology.md", layer: "共享专业依据",
        role: "中医专业问诊方法与十问歌框架",
        summary: "提供边问边辨、线上四诊采集边界（仅问诊、不凭文字推测舌脉）、#coverage 十问歌动态查漏框架、鉴别性提问与证据/反证原则，由动态问诊与收束判断两阶段共同引用。",
        deps: ["被引用自：inquiry-method.md / diagnosis-method.md", "指向索引：sources.md（#teaching / #ten / #cases）"]
      },
      sources: {
        id: "sources", path: "references/sources.md", title: "sources.md", layer: "共享专业依据",
        role: "外部专业资料与规范锚点索引",
        summary: "作为资料索引（而非原始资料本体），按锚点组织教材讲义（#teaching）、十问歌古籍（#ten）、医案（#cases）、国标与病历规范（#report-sources）、法规与急救指引（#safety）、工程方法及项目研究依据（#review）。",
        deps: ["被引用自：inquiry-method / diagnosis-method / report-template / tcm-methodology / safety-and-limits"]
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
  }
};
