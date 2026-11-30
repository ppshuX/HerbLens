---
skill: inquire-tree
role: skill_knowledge_router
retrieval_policy: local_first
local_knowledge_topics:
  - piman
  - functional-dyspepsia
  - tcm-terminology
external_escalation_enabled: true
---

# 问诊之树知识入口与路由规则（`sources.md`）

> **文件定位**：本文件是 `inquire-tree` 专属的知识入口与获取路由声明，不是完整知识库本体。项目共享的原始文献与整理后的专业知识统一维护于共享 `Knowledge`（由 Django ORM 管理元数据、Markdown 保存已核验整理知识），检索由 Agent Runtime 内部统一的 `Knowledge Retrieval` 能力执行，不绑定任何特定向量数据库或外部插件。

---

## 一、知识获取原则与分层路由

Agent 在 `inquire-tree` 的动态选问与收束判断阶段，按以下顺序获取专业知识：

1. **本地优先（调用统一 `Knowledge Retrieval`）**：
   - 当主诉涉及已有本地沉淀的主题（如痞满 / 胃痞 / 功能性消化不良证候鉴别）时，先通过 Runtime 统一检索接口（逻辑入口：`search_knowledge(query, topics=..., filters=..., limit=...)`、`get_knowledge(knowledge_id)`）读取已核验的整理知识。
   - **分级索引边界**：默认检索仅使用来源已核验、允许进入正式检索范围的知识条目；未核验资料、草稿或权限不明全文不得混入正式依据。
2. **按需回核原始文献**：
   - 当需要确认具体条文措辞、组合条件、版本差异、页码或代码属性时，按检索结果返回的 `document_id` 与章节/页码定位调用 `get_document(document_id)`，核查原始文献元数据、版本、权限状态及已授权本地原文（若有）。
3. **本地不足时升级外部权威来源**：
   - 若本地检索返回空结果、覆盖不足（例如不寐等尚未建立本地条目的主诉），或需核查标准/指南现行有效状态时，再依据下方分领域权威入口查证官方学会、正式期刊或国家标准平台。
   - 不以百科、健康问答、无版本科普页或未经原刊核对的转载替代权威原文。
4. **证据不足时诚实保留局限**：
   - 本地与外部权威来源均不足、或仅取得题录/摘要而未获正文时，必须如实说明资料缺口并保留不确定性，不得拼凑证据或强行形成确定性倾向。
5. **对话优先，隐藏内部检索细节**：
   - 检索返回的片段、文献 ID、页码与核验状态属于 Agent 内部工作材料；默认不向用户暴露检索日志、得分、片段数量或技术实现细节，仅在需要时用自然语言呈现简洁、可追溯的专业出处。

---

## 二、可用知识领域与共享 Knowledge 路由总览

| 知识领域 | 适用阶段 | 获取路由 | 当前本地覆盖状态 |
|---|---|---|---|
| **证候鉴别与病名/安全边界**（`#syndrome-sources`） | 动态选问、收束判断 | **优先调用 `Knowledge Retrieval`**（`topics=["piman"]` / `["functional-dyspepsia"]`），必要时回核 `document_id`；本地无覆盖时走外部权威查证 | **痞满试点已接入**（4 条来源已核验整理知识：`kn-piman-overview-safety`、`kn-piman-s1-syndromes`、`kn-piman-diff-pairs`、`kn-piman-fd-version-diff`）；不寐等其他主诉暂未沉淀，须外部查证 |
| **四诊采集与选问基础**（`#teaching`、`#ten`） | 动态选问 | 方法规则已内嵌于 `tcm-methodology.md`；需核对原始表述时按下方入口回查 | 保持轻量引用，不重复复制教材或古籍全文 |
| **问诊记录与报告规范**（`#report-sources`） | 生成报告 | 模板已固化于 `report-template.md`；核对国标现行状态时查阅官方标准入口 | 仅保留条款定位与官方入口，不批量复制国标全文 |
| **医疗安全与法规边界**（`#safety`） | 全过程优先 | 硬规则直接执行 `safety-and-limits.md`（不靠运行时外搜触发安全中断）；法规依据见下方索引 | 本地硬规则常驻，外部链接仅作合规溯源 |

---

<a id="syndrome-sources"></a>

## 三、证候鉴别资料入口

### 1. 共享 Knowledge 本地试点（优先检索）

- **适用主题**：`piman`（痞满 / 胃痞 / 饭后胃胀）、`functional-dyspepsia`（功能性消化不良 FD-PDS/EPS）、`tcm-terminology`（中医病证术语与代码边界）。
- **核心条目入口**（通过 `search_knowledge` / `get_knowledge` 获取，不在本文件重复抄录正文）：
  - `kn-piman-overview-safety`：痞满定义、胃痞/胃痛与 FD 亚型边界、报警征象先安全分流。
  - `kn-piman-s1-syndromes`：S1《痞满中医诊疗专家共识（2023）》7 证主次症、舌脉、原文代码及组合条件。
  - `kn-piman-diff-pairs`：高混淆证候对鉴别维度与反向证据语义（标明“研究归纳 · 待临床审核”）。
  - `kn-piman-fd-version-diff`：S2（2025）FD 5 证、复合兼证、S3/S2 版本差异与国标术语边界。
- **关联原始文献 ID**（通过 `get_document` 核对版本、页码与权限）：
  - `doc-piman-consensus-2023`（2024，32(5):363–369，§1.1、§2.2.2、§3.1–3.7）
  - `doc-fd-caim-2025`（T/CAIM 003—2025 / 2025，33(11):1004–1015，§3.2.1、§6.1–6.5）
  - `doc-fd-tcm-consensus-2023`（2024，39(3):1372–1378，pp.1372–1373）
  - `doc-gbt-15657-2021`、`doc-gbt-16751-2-2021`（仅作术语与代码边界参考，不替代病种诊断标准）

### 2. 外部权威查证入口（本地为空或需核验现行版本时使用）

| 权威入口 | 适用情形 | 使用限制 |
|---|---|---|
| [《痞满中医诊疗专家共识（2023）》期刊页](https://www.whuhzzs.com/article/doi/10.3969/j.issn.1671-038X.2024.05.01) | 复核痞满共识官方原刊页码与条文 | 面向临床的专家共识，非自动诊断规则；未见开放再许可，不打包 PDF 再分发 |
| [《功能性消化不良中西医结合诊疗专家共识》期刊 PDF](https://www.whuhzzs.com/data/article/zxyxh/preview/pdf/zgzxyjhxhzz-33-11-1004.pdf) | 复核 FD 五证、复合兼证及报警征象原文 | 公开可读不等于开放再许可；不与 2024 版静默混拼 |
| [国家标准全文公开系统](https://openstd.samr.gov.cn/) / 中华中医药学会 / 中国中西医结合学会官方发布页 | 查证不寐等尚未本地化主诉的现行指南、共识与国标 | 题录页不含正文，未取得正文不得以摘要冒充原文；当前尚无已核验的不寐本地条目 |

---

<a id="teaching"></a>

## 四、教材与讲义（选问方法依据）

| 来源 | 支撑内容 | 局限 |
|---|---|---|
| [《中医诊断学》绪论](https://s.zhangyue.com/read?bid=12853260&cid=7) | 四诊合参、信息互补 | 仅为绪论，不含具体病证鉴别条文 |
| [中医学课程讲义](https://mooc1.chaoxing.com/mooc-ans/nodedetailcontroller/visitnodedetail?courseId=227483697&knowledgeId=628262890) | 问辨结合、依据缺失证据追问 | 教学资料，不能替代正式指南或指定版教材证候章 |

---

<a id="ten"></a>

## 五、十问歌（查漏框架依据）

- 来源：[《景岳全书·十问篇》转录](https://gushiwen.wanjuanguoxue.com/guji/book-071ef7f48457.html)
- 支撑内容：中医问诊覆盖维度与鉴别性提问思路（已在 `tcm-methodology.md#coverage` 转化为动态查漏框架）。
- 局限：古籍存在版本差异，十问歌用于覆盖查漏而非固定问卷，不能直接替代具体病种的证候鉴别依据。

---

<a id="cases"></a>

## 六、临床经验与医案

| 来源 | 支撑内容 | 局限 |
|---|---|---|
| [《得心集医案》相关案例](https://rwzyzs.ipmph.com/gdsdetail/618837-293435) | 个案的病程与诊疗记录 | 为真假寒热个案，不能直接支持其他病证的鉴别；访问与具体内容需核验 |
| 领域调研 K3 / K6 记录 | 核实既往用药前提与阴性信息记录价值 | 未核查原刊 / 缺逐字记录，不作通用诊断规则 |

---

<a id="report-sources"></a>

## 七、国家标准与病历规范（报告组织参考）

| 来源 | 参考位置 | 支撑内容与局限 |
|---|---|---|
| [《中医病历书写基本规范》](https://hospital.seu.edu.cn/2023/0304/c29923a435974/page.htm) | 第十四、十九条 | 主诉、现病史、既往史、四诊资料及陈述来源组织方式；本 Skill 报告不等同正式医疗病历 |
| [GB/T 40665.3—2021 题录页](https://std.samr.gov.cn/gb/search/gbDetailedCNF?id=D1E86BE73A85430EE05397BE0A0A206B) · [全文公开系统详情页](https://openstd.samr.gov.cn/bzgk/gb/newGbInfo?hcno=F7AF912FA574074FA78A0223A00F1200) | 第 4 章、第 5.2–5.4 节、附录 A.2、A.5 | 问诊要求与表达方式；题录页不含条款正文，运行时未取得正文时不得虚构条款 |

---

<a id="safety"></a>

## 八、法规与安全依据

- [《互联网诊疗监管细则（试行）》](https://wjw.wuxi.gov.cn/doc/2023/02/13/3881875.shtml)：第 13、18、21 条。
- [NHS 紧急求助指引示例](https://www.nhs.uk/symptoms/shortness-of-breath/)。
- 适用局限：安全急危重中断直接由 `safety-and-limits.md` 触发，不依赖联网查阅；上述来源仅作合规边界参考，不构成完整临床风险识别规则。

---

<a id="review"></a>

## 九、工程方法与项目依据

- 工程参考：[Grill-me](https://github.com/mattpocock/skills/blob/main/skills/productivity/grill-me/SKILL.md) / [Grilling](https://github.com/mattpocock/skills/blob/main/skills/productivity/grilling/SKILL.md)（动态依赖问询思路）、[MediQ](https://arxiv.org/abs/2406.00922)（仅借鉴主动追问与信息不足思想，未引入其代码）。
- 项目基线：[HerbLens Concept Baseline v0.2](https://github.com/ppshuX/HerbLens/blob/baseline-v0.2/docs/concept-baseline.md#skill-contract) 与 Shared Knowledge Foundation MVP（Django ORM + Markdown 共享知识底座）。
- 边界声明：动态选问、覆盖复核、证候鉴别归纳与检索排序均属项目研究实现，尚未经中医临床专业人员最终验证。
