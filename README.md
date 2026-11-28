# HerbLens（本草之镜）

以本草为镜，洞察身体。

HerbLens 是本科毕业设计《基于LLM的中医智能问诊系统的设计与实现》。项目面向普通用户，在统一对话界面中提供有据可查的中医学习与健康咨询。个人诊断、处方与用药调整由医生负责。

## 课题范围

课题覆盖中医问诊、中医药知识问答、医学文献问答和中药材识别。研究围绕专业方法论建模与可信知识增强展开。具体要求、内置 Skill 的边界和证据标准见[认知基线](docs/concept-baseline.md#requirements)。

## 工程方向

初步采用 Django 后端与 Vue 3 前端，在同一仓库中按业务模块组织为轻量化单体。模型、数据存储、检索实现和识别工具由后续调研与实验确定。

## 项目入口

- [在线访问 HerbLens Atlas · 认知图鉴](https://ppshux.github.io/HerbLens/) · 桌面端优先，下载仓库后也可打开[本地入口](docs/index.html)
- [问诊之树 · inquire-tree 第一版](skills/inquire-tree/SKILL.md) · [在图鉴中查看文件依赖与问诊流程](https://ppshux.github.io/HerbLens/#architecture/routing)
- [项目认知与设计决策基线 v0.2](docs/concept-baseline.md)
- [图鉴设计规范与维护依据](docs/atlas-design-spec.md)
- [当前状态与下一步](STATUS.md)
- [协作与交接约定](AGENTS.md)
- [阶段安排与验收产物](ROADMAP.md)
