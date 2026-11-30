# HerbLens Vue 3 轻量对话与问诊工作台 (`frontend/`)

对接 HerbLens PR #4A Agent Runtime 后端的轻量 Vue 3 + TypeScript + Vite 前端工作台。

## 核心能力（第一版）

1. **普通 AI 聊天与原生 SSE 流式渲染**：支持流式文本增量显示、工具阶段提示（如「正在核对专业资料……」）、安全 Markdown 渲染与中途停止生成。
2. **问诊 Skill 提议与确认切换**：识别 `pending_skill_offer === "inquire-tree"`，展示确认条支持一键确认进入或暂不进入四阶段中医问诊。
3. **真实问诊生命周期状态卡片**：实时展示「进行中（阶段 1–3）」「已暂停（支持后续补出报告）」「已完成」「医疗安全中断（120/急诊提示）」四种状态。
4. **结构化问诊报告阅读与导出**：支持同一会话多次独立问诊报告切换、分栏结构化视图与 Markdown 视图切换、一键复制 Markdown、下载 `.md` 与 `.json` 文件。
5. **无状态临时模式完整体验**：切换至「无痕临时」后走 `POST /api/chat/temporary/stream/`，仅在前端内存维护服务端 HMAC 签名 `ephemeral_token`，后端零落库、零 Observer。
6. **开发期正式账户模式（Django Session Auth）**：通过 Vite 同源代理（`/api` -> `http://127.0.0.1:8000`）携带 `sessionid` Cookie，本地 `DEBUG=1` 下支持一键连接本地开发体验账户并持久化会话历史与 L2 个人回复偏好。

## 本地启动与构建

```bash
cd frontend
npm install
npm run dev      # 启动开发服务：http://127.0.0.1:5173
npm run test     # 运行前端单元测试（Vitest）
npm run build    # 执行 vue-tsc 类型检查与生产构建
```
