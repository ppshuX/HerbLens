# HerbLens Quality · 检索质量工作台

独立于 HerbLens 产品的本地质量工程系统：查看真实检索记录、运行检索评测、对比版本、审核问题记录。设计边界与取舍见 [`docs/quality-engineering.md`](../docs/quality-engineering.md)。

- 后端：Django（无数据库），`quality/backend`，默认 `127.0.0.1:8100`
- 前端：Vue 3 + Vite，`quality/frontend`，默认 `127.0.0.1:5174`，只代理 `/quality-api` 到 Quality 后端
- Quality 不导入 HerbLens 代码、不访问 HerbLens 数据库，只通过 HerbLens 本地内部接口与检索记录文件交互；HerbLens 不依赖 Quality

## 目录

| 路径 | 内容 | 是否纳入 Git |
|---|---|---|
| `quality/backend/` | Quality 后端（`qe` 应用） | 是 |
| `quality/frontend/` | Quality 工作台前端 | 是 |
| `quality/datasets/` | 合成评测案例（审核状态见各案例的 `review` 字段） | 是 |
| `quality/local/` | 问题记录、诊断报告、案例草稿、评测运行明细、调用计数 | 否（可能含健康信息） |
| `backend/var/retrieval-traces/` | HerbLens 写入的检索记录（只读） | 否 |

## 启动

以下命令均在仓库根目录执行，Python 环境与 HerbLens 共用即可（Quality 只需要 `quality/requirements.txt` 中的依赖）。

### 1. 配置令牌

两边令牌必须一致，且 HerbLens 以 `HERBLENS_DEBUG=1` 运行，内部接口才会响应（否则一律返回 404）。

```bash
cp quality/.env.example quality/.env
# 编辑 quality/.env：填写 QUALITY_HERBLENS_TOKEN；需要 AI 诊断与语义评价时填写 QUALITY_LLM_*
```

### 2. 启动 HerbLens（产品后端）

```powershell
cd backend
$env:HERBLENS_DEBUG = "1"
$env:HERBLENS_QUALITY_API_TOKEN = "<与 QUALITY_HERBLENS_TOKEN 相同>"
# 仅当确认当前环境只含模拟数据时才设为 synthetic；默认 real 不记录查询原文
$env:HERBLENS_TRACE_DATA_CLASS = "real"
python -m uvicorn herblens_backend.asgi:application --host 127.0.0.1 --port 8000
```

首次使用新数据库时先执行 `python manage.py migrate` 与 `python manage.py seed_piman_pilot`。HerbLens 是 ASGI 应用，用 `runserver` 也能产生检索记录，但对话流式输出会被整段缓冲。修改检索代码后需重启 HerbLens，否则评测运行的仍是旧代码（顶部状态栏会提示）。

### 3. 启动 Quality 后端

```bash
pip install -r quality/requirements.txt
cd quality/backend
python manage.py runserver 127.0.0.1:8100
```

### 4. 启动 Quality 前端

```bash
cd quality/frontend
npm install
npm run dev
```

打开 http://127.0.0.1:5174 。顶部状态栏显示 HerbLens 连接状态、检索后端、Embedding（当前无）、知识库指纹与提交号；HerbLens 检索代码修改后未重启时会给出提示。

## 测试

```bash
cd quality/backend && python manage.py test qe
cd quality/frontend && npm test && npm run build
```

HerbLens 侧的检索记录与内部接口测试：`cd backend && python manage.py test agent_runtime.tests_quality`。

## 页面

- **检索记录**：按轮查看 HerbLens 正式会话中的知识工具调用与阶段 3 收束结果，包括候选去向（命中 / 截断 / 门控 / 过滤排除）、实际交给模型的摘录、引用校验、可疑信号，以及与当前知识库比对后的证据还原状态。可疑信号由规则计算，只提示需要人工查看的位置，不等于 Badcase。
- **问题审核**：问题记录（诊断与 Badcase 合一）的审核与处理。状态：待审核 → 已驳回；或 待审核 → Badcase · 待解决 → 已解决 / 不修复。只有人工采纳或修改后采纳才成为 Badcase；处理时可关联验证用的评测运行；已采纳的 Badcase 可生成评测案例草稿。
- **评测集**：查看案例并逐个人工审核（写入 Git 跟踪的案例文件，需随代码提交）；编辑由 Badcase 生成的草稿，确认已改写为合成内容后加入评测集。
- **评测实验**：填写实验问题与假设后运行评测集，记录版本信息与逐案例结论；可把一次运行设为基线，并与任意已完成运行对比（结论分布、改善与退化案例、证据点与命中变化）。

## AI 诊断与隐私

- 在检索记录详情中人工触发“AI 诊断”，或在未配置模型时“手动记录问题”。分析模型由 `QUALITY_LLM_*` 独立配置，诊断与评测语义评价共用每日调用上限（`QUALITY_LLM_DAILY_CALLS`，按本地日期计数，失败的调用同样计数）。推理模型（如 `deepseek-flash`）的推理过程也计入 `QUALITY_LLM_MAX_TOKENS`（默认 16384），输出被截断时会明确提示。
- 发送内容限于：该轮检索记录、可疑信号、知识条目目录（标题与摘要）、该轮涉及条目的当前正文。不含同一次问诊的其他轮次、聊天历史和文献本地全文。发送前可预览全部内容。
- 真实记录（`real`）发往远端模型前必须逐条勾选确认；确认绑定预览内容的哈希，内容变化后需重新预览。本机模型（`ollama` 或回环地址）与模拟数据不需要确认。
- 诊断输出为结构化结果（问题层级与类型、证据、根因假设及验证方法、优化建议与预期效果、不确定性、补充），不符合结构的输出会被拒绝，不生成记录。
- 案例草稿按规则从 Badcase 与检索记录快照生成（不调用模型）：真实记录不保存查询原文，草稿的查询为空，须人工补写为合成内容并补充证据点。

## 评测集

`quality/datasets/stage3-evidence/`：`dataset.json` 为元信息，`cases/<case_id>.json` 每个文件一个案例（文件名须与 `case_id` 一致）。字段：

| 字段 | 含义 |
|---|---|
| `request` | 检索请求（`query`、`topics`、`limit`），模拟阶段 3 模型发出的检索 |
| `expectation` | `evidence`：需要检出证据；`empty`：知识缺口，检索为空才算通过 |
| `acceptable_sources` | 可接受的知识条目 ID；只有来自这些条目的内容才算覆盖 |
| `evidence_points` | 关键证据点：`point_id`（小写字母、数字与连字符）为案例内唯一标识，`description` 供人工与 AI 语义评价，`phrases` 只用于字面初筛（任一出现即字面命中），`required` 区分必需与可选 |
| `review.status` | `pending` 待审核 / `approved` 已审核；结果中会统计未审核案例数 |

判定：每个证据点为“已交给模型”（出现在检索返回的摘录中）、“仅在条目正文中”或“缺失”。所有必需证据点已交给模型为通过；部分覆盖或仅在正文中为部分通过；没有可接受来源命中或必需证据点都未覆盖为失败。HerbLens 不可用等基础设施异常单独计数。

字面短语匹配只是初筛。配置质量分析模型并勾选“AI 语义评价”后，由模型逐点判定并给出逐字引用；引用无法在对应文本中核对到的证据点回退为初筛结果并标记，需人工复核。未使用 AI 时结论一律标为“初筛结论”。

辅助指标（耗时、命中数、非可接受来源占比、可接受来源排名）不参与结论。每次运行记录 Git 提交与工作区状态、检索代码指纹及服务是否已重启、知识库指纹、检索后端、Embedding（当前无）、检索配置、评测集版本与哈希（只覆盖影响评测的字段，标题、备注、来源与审核状态变化不改变哈希）、评价方式与判定规则版本。HerbLens 检索代码修改后未重启时默认拒绝运行，需明确选择“仍然运行”，结果会带上警告。
