# HerbLens（本草之镜）

以本草为镜，洞察身体。

HerbLens 是本科毕业设计《基于LLM的中医智能问诊系统的设计与实现》。项目面向普通用户，在统一对话界面中提供有据可查的中医学习与健康咨询。个人诊断、处方与用药调整由医生负责。

## 课题范围

课题覆盖中医问诊、中医药知识问答、医学文献问答和中药材识别。研究围绕专业方法论建模与可信知识增强展开。具体要求、内置 Skill 的边界和证据标准见[认知基线](docs/concept-baseline.md#requirements)。

## 工程方向

采用 Django 6（ASGI）后端与 Vue 3 前端（待开发），在同一仓库中按业务模块组织为轻量化单体。Agent Runtime 已引入 `pydantic-ai-slim[openai]==2.77.0` 承接模型调用、工具编排、流式 SSE 与结构化报告校验，共享知识治理基于 Django ORM + SQLite + Curated Markdown。模型供应商通过环境变量切换（见 [`.env.example`](.env.example)），架构与接口细节见 [Agent Runtime & Shared Knowledge 架构说明](docs/shared-knowledge-foundation.md)。

## 项目入口

- [在线访问 HerbLens Atlas · 认知图鉴](https://ppshux.github.io/HerbLens/) · 桌面端优先，下载仓库后也可打开[本地入口](docs/index.html)
- [问诊之树 · inquire-tree 第一版](skills/inquire-tree/SKILL.md) · [在图鉴中查看文件依赖与问诊流程](https://ppshux.github.io/HerbLens/#architecture/routing)
- [项目认知与设计决策基线 v0.2](docs/concept-baseline.md)
- [图鉴设计规范与维护依据](docs/atlas-design-spec.md)
- [检索质量工程（Quality）设计与边界](docs/quality-engineering.md)
- [当前状态与下一步](STATUS.md)
- [协作与交接约定](AGENTS.md)
- [阶段安排与验收产物](ROADMAP.md)
