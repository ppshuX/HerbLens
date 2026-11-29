# HerbLens Shared Knowledge Foundation（MVP 架构与接口说明）

本文记录 HerbLens 共享知识体系 MVP 的实际目录结构、数据模型、统一检索接口、`inquire-tree` 路由改造及未来 RAG 扩展边界。

## 1. 现状与实际落盘结构

```text
herblens/
├── backend/
│   ├── manage.py
│   ├── herblens_backend/            # 轻量 Django 6 + SQLite 单体配置
│   ├── knowledge/                   # 共享知识元数据与资产服务
│   │   ├── models.py                # Topic / Document / KnowledgeEntry / KnowledgeSourceLink
│   │   ├── migrations/              # Django 迁移
│   │   ├── services/                # 原始文献存储去重 + Curated Markdown 加载同步
│   │   └── management/commands/     # seed_piman_pilot（幂等导入痞满试点）
│   └── agent_runtime/               # Agent Runtime 内部共享能力（不依赖 WorkBuddy / MCP）
│       ├── skill_loader.py          # 读取内嵌 Skill 的 SKILL.md 与 references/sources.md
│       ├── consultation_pipeline.py # 最小端到端调用验证适配器（无外部 LLM 假调用）
│       └── knowledge_retrieval/     # 统一检索接口 + 可替换 Backend（MVP 为关键词检索）
├── knowledge/
│   └── curated/
│       └── piman/                   # 首批已核验痞满 Markdown 知识（4 篇）
└── skills/
    └── inquire-tree/
        └── references/sources.md    # Inquire Tree 专属知识入口与分级路由规则
```

原始文献二进制/全文文件仅在确认合法本地保存权限后写入 Django `MEDIA_ROOT/knowledge/documents/`（已在 `.gitignore` 中排除，不随代码提交未授权原文）。

## 2. 数据模型与分级索引规则

- **`Topic`**：主题标签（`slug`、`name`、`aliases`），支持一份文献通过多对多关联多个主题，避免重复拷贝。
- **`Document`**：独立保存的原始文献元数据（`doc_id`、题名、作者/机构、类型、年份、版本、DOI/标准号、官方 URL、可选 `local_file`、`sha256` 唯一去重约束），并正交管理 `fulltext_status`、`license_status`、`verification_status`、`index_status`。
- **`KnowledgeEntry`**：整理后的 Markdown 专业知识元数据（`entry_id`、`markdown_path`、`content_sha256`、`version`、`review_status`、`clinical_review_note`、`index_status`），正文保留在 Markdown 文件中，不在数据库重复存大段正文。
- **`KnowledgeSourceLink`**：轻量出处关联表，将 `KnowledgeEntry` 绑定至 `Document` 并记录 `section`、`page_range`、`locator_note` 与 `evidence_role`。

**分级索引强约束**：
- 默认正式检索仅纳入 `review_status in (source_verified, expert_reviewed)` 且 `index_status in (priority_indexed, indexed)` 的条目，其中 `priority_indexed` 优先排序。
- `draft`、`pending_review`、`unverified`、`stored_only`、`deferred_license`、`not_indexed` 及 `deprecated` 均默认隔离，不混入正式检索结果。

## 3. Agent Runtime 统一检索接口

入口位于 `agent_runtime.knowledge_retrieval`：

- `search_knowledge(query, topics=None, filters=None, limit=5) -> RetrievalResult`
- `get_knowledge(knowledge_id, include_unverified=False) -> KnowledgeDetail | None`
- `get_document(document_id, load_local_text=False) -> DocumentDetail | None`

`KnowledgeRetrievalService` 内部通过 `RetrievalBackend` 抽象隔离检索实现：
- **MVP 实现**：`MvpKeywordBackend`（中英文分词 + 通用词门控防误召回 + 元数据/主题过滤 + 分级索引加权）。
- **无结果行为**：明确返回空 `hits=[]` 与 `empty_reason`，绝不编造知识，并触发 `sources.md` 定义的外部权威查证提示。

## 4. 未来 RAG 演进路径（不改 Skill 契约）

`Knowledge`（原始文献 + Curated Markdown + Django 元数据）是唯一可信知识源，未来所有切片、Embedding 与向量索引均为可重建派生数据：

1. 新增 `HybridRagBackend(RetrievalBackend)`，在内部完成 Document Processing → Chunking → Embedding → Vector/BM25 Hybrid Retrieval → Reranker；
2. 索引键始终绑定 `entry_id` / `doc_id` / `section` / `page_range` 与 `content_sha256`，修改 Markdown 或更换 Embedding 模型时可直接增量重建；
3. `KnowledgeRetrievalService` 对外签名与 `skills/*/references/sources.md` 声明方式保持稳定，无需重写任何 Skill。

## 5. 当前已知限制

- 尚未接入真实 LLM API 与 Vue 3 对话界面；`consultation_pipeline.py` 使用确定性合成逻辑验证 Skill → `sources.md` → Runtime Retrieval → 回答/外查升级的真实程序链路。
- 首批痞满 4 条整理知识已完成官方共识原文核对（`source_verified`），但尚未经过中医临床专家最终审阅（`expert_reviewed`），不可直接作为临床诊断规则。
- S1/S2/S3/S7/S13 均未见开放再分发许可，因此当前仅登记官方书目、DOI、URL 与精确章节页码定位，未将版权 PDF 纳入仓库。
