# 实现计划：PRD 驱动通用软件生成 Agent 平台（V1 Demo 优先）

> 配套需求文档：[requirements.md](file:///d:/code/OPC/docs/requirements.md) ｜ 详细系统设计：[system_design.md](file:///d:/code/OPC/docs/system_design.md) ｜ 开发规范：[development_standards.md](file:///d:/code/OPC/docs/development_standards.md)

## 目标概述

构建一个领域无关的 **「PRD 文档 → 可运行软件产物」多阶段智能体（Agent）Web 平台 V1 Demo**。优先复用成熟开源技术（`LangGraph` + `langgraph-checkpoint-sqlite`、`openai` SDK + `instructor`、`markitdown`、`OpenAI Codex CLI` / `Aider`、`Ant Design` + `Monaco Editor`），以最小自研胶水代码实现“能跑通、能演示、可泛化”的闭环产品；深度强化特性留待 V2 演进。

**通用性核心约束**：Agent 内部不包含任何针对具体业务（如“实训室平台”）的硬编码模板。[实训室平台.docx](file:///d:/code/OPC/实训室平台.docx) 仅作为外部验收测试输入（在 HITL Gate A 裁剪保留「基础架构与权限」与「组织与用户班级」两大核心域），同时配合第二份无关领域 PRD 验证通用性。

---

## 已确认的技术底座与外部依赖

1. **Agent 后端与环境管理**：Python 3.12（使用 **`uv`** 管理虚拟环境与依赖）+ `FastAPI` + `sse-starlette` + `LangGraph` + `langgraph-checkpoint-sqlite` + `openai` + `instructor` + `markitdown`。
2. **模型代理与动态选型**：读取根目录 [.env](file:///d:/code/OPC/.env) 的 `BASE_URL` 与 `API_KEY`；后端通过 `openai` SDK `/models` 接口动态拉取可用模型列表，由用户在 Web UI 下拉选择。
3. **代码生成与自修复执行器**：通过可插拔 `CodingAgentAdapter` 子进程调用现成 Coding Agent CLI（主选 **`@openai/codex` CLI**，备选 **`aider-chat`**），在隔离目录 `generated_projects/<task_id>/` 中根据 `SPEC.md` 和 `architecture_ir.json` 完成编码与报错修复。
4. **Web UI 前端工作台**：React 18 + TypeScript + Vite + TailwindCSS + `Ant Design`（或 `shadcn/ui`）+ `@monaco-editor/react` + `react-markdown`（`npm` 命令支持非沙箱执行）。

---

## 工程目录与模块清单（V1 Demo）

当前工作区 `d:\code\OPC\` 已有 [实训室平台.docx](file:///d:/code/OPC/实训室平台.docx)、[.env](file:///d:/code/OPC/.env) 与 `docs/` 目录。以下为后续实施时的拟建结构：

### 1. 后端服务与 LangGraph 编排 (`d:\code\OPC\backend\`)

#### [NEW] `backend/pyproject.toml`
- 通过 `uv` 声明依赖：`fastapi`、`uvicorn[standard]`、`sse-starlette`、`pydantic>=2`、`python-dotenv`、`langgraph`、`langgraph-checkpoint-sqlite`、`openai`、`instructor`、`markitdown`、`python-docx`、`httpx`、`pytest`。

#### [NEW] `backend/app/core/config.py` & `backend/app/core/db.py`
- 加载根目录 `.env`（`BASE_URL`、`API_KEY`），管理 `generated_projects/` 路径与 SQLite（`app.db` 存任务与 SSE 事件，`checkpoints.db` 供 LangGraph `SqliteSaver` 使用）。

#### [NEW] `backend/app/llm/gateway.py`
- 封装 `AsyncOpenAI(base_url=..., api_key=...)`（带 `BASE_URL` 路径规范化）：
  - `list_models()`：动态拉取代理端可用模型列表；
  - `structured_client()`：基于 `instructor` 提供强类型 Pydantic 输出能力。

#### [NEW] `backend/app/agent/state.py` & `backend/app/agent/graph.py`
- 定义 `PipelineState` 及 LangGraph `StateGraph`：
  - 节点串联：`parse_prd` → `analyze_requirements` → `gate_a_scope`（`interrupt`）→ `design_architecture` → `gate_b_architecture`（`interrupt`）→ `code_and_build` → `verify_smoke` ⇄ `heal_code` → `package_deliverables`。

#### [NEW] `backend/app/agent/nodes/` 各业务节点
- `parser_node.py`：调用 `markitdown` 转换上传文档，并对 `.docx` 表格做完整性兜底校验。
- `analyzer_node.py`：调用结构化 LLM 分块抽取并合并去重模块/角色/规则，在 Gate A `resume` 后计算跨模块引用所需的 `StubEntitySpec`。
- `env_probe.py` & `architect_node.py`：探测本机运行时（`uv`/`python`/`node`/`npm`/`dotnet`/`git`），动态生成技术栈对比方案并在 Gate B `resume` 后写入 `architecture_ir.json` 与 `.agent_spec/SPEC.md`。
- `coding_adapter.py`：封装 `CodexCliAdapter`（`codex exec`）与备用 `AiderAdapter`，向子进程注入选定模型与 `.env` 代理变量，实时捕获 stdout/stderr 写入 SSE 事件流。
- `verifier_node.py`：按 `architecture_ir.json` 执行构建命令、在随机端口拉起服务做健康检查与基础 `httpx` 接口冒烟测试；失败则传回日志进入 `heal_code`（V1 最多 2 轮）。
- `packager_node.py`：输出 `TRACEABILITY.md`、`ARCHITECTURE.md`、`VERIFICATION_REPORT.md` 与 `.zip` 下载包。

#### [NEW] `backend/app/api/routes.py` & `backend/app/main.py`
- 暴露模型接口（`/api/llm/status`、`/api/llm/models`）、环境接口（`/api/env`）、任务生命周期与 SSE 流接口（`/api/tasks/*`）、HITL 恢复接口（`approve-scope` / `approve-architecture`）以及文件浏览与下载接口。

---

### 2. Web UI 工作台 (`d:\code\OPC\frontend\`)

#### [NEW] `frontend/package.json`、`vite.config.ts`、`tsconfig.json`
- 基于 `create-vite` 初始化 React + TypeScript，集成 `antd`、`@monaco-editor/react`、`react-markdown`、`lucide-react`。

#### [NEW] `frontend/src/components/ModelSelector.tsx` & `frontend/src/pages/DashboardPage.tsx`
- 顶部模型选择器（自动加载 `/api/llm/models` 供用户选模型、支持刷新与状态指示）、PRD 拖拽上传卡片、历史任务列表。

#### [NEW] `frontend/src/pages/WorkspacePage.tsx`
- 阶段步进条 + 实时 SSE 日志流；
- **Gate A 面板**：复用树形勾选组件展示合并后的模块与功能，高亮提示自动生成的跨模块占位实体；
- **Gate B 面板**：展示环境兼容的推荐技术栈卡片对比、数据实体与 API 契约审阅确认；
- **交付与文件抽屉**：右侧文件树 + Monaco 代码在线预览，完成页展示追溯矩阵、验证摘要及 `.zip` 一键下载。

---

### 3. 测试输入与启动脚本 (`d:\code\OPC\`)

#### [NEW] `sample_prds/it_ticket_system.md`
- 独立领域示例 PRD（IT 工单与资产管理系统），用于跨领域泛化对照测试。

#### [NEW] `start_platform.ps1`
- 一键使用 `uv` 启动 FastAPI 后端与 `npm run dev` 启动 Vite 前端的脚本。

---

## V1 Demo 实施顺序（供后续开发参考）

1. **阶段 1（底座与连通性）**：`uv` 初始化后端、`AsyncOpenAI` 对接 `.env` 与 `/models` 查询、验证 `Codex CLI` 非交互调用可正常访问代理。
2. **阶段 2（解析与 LangGraph HITL 骨架）**：集成 `markitdown` + `LangGraph` + `SqliteSaver`，跑通 `parse → analyze → Gate A → design → Gate B` 断点挂起与恢复测试。
3. **阶段 3（Coding CLI 接入与验证闭环）**：实现 `CodingAgentAdapter`、`verifier_node` 与 `packager_node`，跑通后端自动化冒烟测试。
4. **阶段 4（Web UI 工作台联调）**：搭建 React + AntD + Monaco 前端，接通 SSE 实时日志、模型下拉框、Gate A/B 确认面板与文件预览下载。
5. **阶段 5（双用例验收）**：分别使用 [实训室平台.docx](file:///d:/code/OPC/实训室平台.docx)（Gate A 裁剪 2 个核心域）与 `sample_prds/it_ticket_system.md` 完成端到端验证。

---

## V2 后续优化路线（V1 验收后再迭代）

* 后端导出 `/openapi.json` + `openapi-typescript` 自动生成前端强类型 API Client；
* 引入 `schemathesis` 自动 API 模糊测试与 `Playwright` 前端页面无头渲染/业务断言测试；
* 基于 `git` 的自修复微步快照回滚与 `ruff`/AST 防占位符守卫；
* 扩展多语言 Stack Adapter 注册表（支持更复杂微服务/多端工程）。

---

## 验证计划

### 离线单元测试（`pytest`）
1. `test_parser.py`：验证 `markitdown` + `.docx` 兜底能完整解析 [实训室平台.docx](file:///d:/code/OPC/实训室平台.docx) 的 22 个模块表格。
2. `test_stub_synthesis.py`：模拟 Gate A 仅保留「基础架构与权限」与「组织与用户班级」，验证自动合成「课程」「实验」轻量占位实体。
3. `test_langgraph_hitl.py`：Mock LLM 模式下测试 `LangGraph` 在 Gate A/B `interrupt()` 后重启服务仍能通过 `SqliteSaver` 恢复完成。
4. 前端构建验证：`tsc --noEmit && npm run build`。

### 端到端验收测试（真实代理 + 真实生成工程）
1. **用例 1（[实训室平台.docx](file:///d:/code/OPC/实训室平台.docx)）**：Web UI 选定模型 → 上传 PRD → Gate A 仅勾选「基础架构与权限」与「组织与用户班级」→ Gate B 确认推荐技术栈 → Codex CLI 生成代码并通过 `verify_smoke` → 启动生成工程，实测三角色登录、弱口令拦截、5 级组织树、批量导入/重置密码及班级管理。
2. **用例 2（`sample_prds/it_ticket_system.md`）**：不改 Agent 代码直接运行，验证跨领域模型推导、技术栈选择与可运行产物输出。
