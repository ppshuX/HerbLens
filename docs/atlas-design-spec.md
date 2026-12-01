# HerbLens Atlas · 设计规范与维护依据（v2.0）

> 归档自十轮 Redesign Discovery（Grill-me）及全局复杂度审查共识。
> 权威项目认知与设计决策正文见 [concept-baseline.md](concept-baseline.md)，交互图鉴入口见 [index.html](index.html)。

## 1. 产品定位与设计边界

HerbLens Atlas 是本科毕业设计《基于 LLM 的中医智能问诊系统的设计与实现》的**交互式项目工程蓝图与认知图鉴**，同时作为可附于开题报告与毕业论文的**交互式学术补充材料**。

- **产品定位与优先级**：**Desktop-First** 认知工作台，优先保障笔记本（`1280px`）与桌面显示器（`1440px` / `1920px`）的构图、图形信噪比与阅读舒适度；窄屏与手机端保留基本访问与阅读能力，并温和提示电脑端体验完整交互。
- **服务优先级**：P0 项目负责人本人（长期认知演进与研究沉淀）> P1 导师、答辩评委与外部读者（快速建立全局认知并按兴趣下钻）> P2 新接手 Agent（以 Markdown 正文为主，Atlas 作可视化辅助）。
- **核心边界**：不建设通用知识管理平台或后台管理系统，不修改 HerbLens 主系统研究目标与认知基线，严禁虚构文献、实验数据或空壳占位。

## 2. 信息架构与五视角独立构图

采用居中对齐的单行顶栏文字导航（`max-width: 1360px`，`全景 · 概念 · 架构 · 决策 · 研究` + 实体深链接 + `Ctrl+K / ⌘K` 全局搜索），内容高度完全由实际内容决定，取消强制撑满视口的等高容器与全高边缘侧栏。

| 视角 | 构图方式 | 主画布图形形态与详情机制 |
|---|---|---|
| **全景** (`#blueprint`) | 居中 70:30 双栏（主图 + 内嵌 Context Panel） | 无点阵清爽四列双轮架构图（任务 → 双模式入口与 Agent → 内置方法论 / 受控 Tool / 可信知识增强 → 产出）+ Safety 约束条 + 4 张关键构件卡；右侧默认展示系统总览，点击原位切换 |
| **概念** (`#concepts`) | 居中 70:30 双栏（图鉴 + 内嵌 Context Panel） | 四条语义坐标区（4 列齐排）+ 底部 Safety 约束 + 带几何避让与动态流向的 SVG 语义曲线 + 4 组易混辨析（含信息资产边界）；右侧默认展示概念导览，点击原位切换 |
| **架构** (`#architecture`) | 居中大画布单栏（低密度拆分 6 页签，严控单图复杂度） | 01 在线主链路（Main Graph）· 02 上下文与异步观察（L1–L7 与双模式双小图）· 03 Skill 运行逻辑（Inquire Tree 双图）· 04 知识与取证（含 `authorized_local` 防外发门禁）· 05 产物与复用边界 · 06 质量工程（Quality 双系统边界、9 步人工数据飞轮与初始基线）；点击节点仅在图下方展示聚焦条，不挤占画布 |
| **决策** (`#decisions`) | 居中 70:30 双栏（主干/QOC + 内嵌 MADR Panel） | Git 抽象收敛主干 + 聚焦 QOC 四态设计空间（支持点击标准 C 反查）+ `D01–D20` 全量索引；右侧原位呈现 MADR 收益、代价与验证方式 |
| **研究** (`#research`) | 居中自然高度学术排版（无常驻详情栏） | RQ1/RQ2 紧凑双栏总览（区分已就绪工程原型与待开展实证槽位）→ 单主线四承重块证据链 |

### 实体深链接约定（URL Hash）
- `#blueprint` / `#blueprint/<task|concept|Dxx>`
- `#concepts` / `#concepts/<concept-id>` / `#concepts/contrast/<contrast-id>`
- `#architecture/<routing|context|skills|evidence|outputs|quality>` / `#architecture/<mech>/<case>`
- `#decisions/<D01..D20>` / `#decisions/<cluster-id>`
- `#research` / `#research/rq1` / `#research/rq2`

## 3. 共享交互与视觉语言规范

- **统一视觉语言**：宣石微暖浅底（`#F7F7F2`）+ 深松柏青主墨水（`#1C4B39`）+ 瑞士学术无衬线与等宽工程编号；非纯颜色状态编码（实线 `✓` 支持 / 短虚线 `✕` 冲突 / 长虚线 `△` 高代价或暂缓 / 点线 `?` 待验证 / 红虚线医疗安全），并辅以克制的动态微流动画（遵循 `prefers-reduced-motion`）。
- **内嵌式 Context Panel 与块状关联**：全景、概念、决策三页将详情区直接内嵌于居中内容主体右侧（约 70:30 顶部对齐、默认非空、原位切换不改变页面布局）；关联入口统一采用分组块状选项（相关概念 / 关联决策 / 研究路径），取消列表右箭头与不断累积的长面包屑，仅保留必要返回与恢复总览操作；研究主线块直接进入对应研究页。点击「展开权威原文」时启用独立宽幅阅读层加载真实 `concept-baseline.md` 正文。
- **全局搜索（`Ctrl+K` / ⌘K）**：按标题优先排序并按类型分组；回车按实体归属直达主场（概念与决策直接呈现在内嵌 Context Panel，无重复弹窗），支持完整键盘操作与焦点恢复。

## 4. 轻量工程架构与长期维护契约

采用零构建、无重型框架的四文件静态结构：

```text
docs/
├── index.html             # 语义壳层与顶栏
├── concept-baseline.md    # 权威项目认知与决策正文（唯一事实来源）
├── atlas-design-spec.md   # 本设计规范与维护依据
└── atlas/
    ├── atlas.css          # 统一视觉 Token 与响应式规则
    ├── atlas-data.js      # 归一化实体注册表（window.ATLAS_DATA，兼容 file:// 与 GitHub Pages）
    └── atlas.js           # 五视图渲染、动态原文切片、Hash 路由、键盘无障碍与 ?check=1 自检
```

### 同步维护与发布前核查流程
1. **先改权威正文，再同步呈现层**：认知、架构或研究结论变化时，先更新 `docs/concept-baseline.md`（或未来取得首批真实资料后建立的 `docs/research.md`），再同步更新 `docs/atlas/atlas-data.js` 中的摘要、状态与锚点。
2. **运行 `?check=1` 自检**：通过本地 HTTP 打开 `docs/index.html?check=1`（或在控制台调用 `window.runAtlasCheck()`），核对全部实体标题、关系 ID 与 Markdown `<a id="...">` 真实锚点；离线 `file://` 下无法读取 Markdown 时会明确报告跳过，不将未核验项报为通过。
3. **跨端与公开合规检查**：核验 `1440px`、`1024px`、`768px`、`375px` 视口及键盘可访问性；推送与公开部署前确认不含个人隐私、未授权文献全文、敏感访谈材料与内部受限链接。
