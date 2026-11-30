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
| `quality/datasets/` | 经人工审核的合成评测案例 | 是 |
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
python manage.py runserver 127.0.0.1:8000
```

首次使用新数据库时先执行 `python manage.py migrate` 与 `python manage.py seed_piman_pilot`。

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
