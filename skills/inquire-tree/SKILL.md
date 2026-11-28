---
name: inquire-tree
description: "仅在收到明确要求时进行中医问诊。负责开展多轮动态问诊，采集、核实和整理用户的症状及相关健康信息，生成中医问诊报告。"
description_en: "Conduct Traditional Chinese Medicine (TCM) consultations only when explicitly requested. Perform multi-turn, adaptive inquiries to collect, verify, and organize the user's symptoms and relevant health information, then generate a structured TCM consultation report. Triggers: explicitly requesting a TCM consultation, starting a TCM inquiry, or generating a TCM consultation report."
---

## 执行流程

| 阶段 | 执行路径 |
|---|---|
| 引导开始 | 阅读 [interaction](references/interaction.md) |
| 动态问诊 | 阅读 [inquiry-method](references/inquiry-method.md) |
| 收束判断 | 阅读 [diagnosis-method](references/diagnosis-method.md) |
| 生成问诊报告 | 阅读 [report-template](references/report-template.md) |
---