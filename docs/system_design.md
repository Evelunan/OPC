# PRD 驱动通用软件生成 Agent 平台 — 系统架构与详细设计说明书

## 1. 引言与设计原则

本文档为 [requirements.md](file:///d:/code/OPC/docs/requirements.md) 的配套技术设计说明书，定义 **「PRD → 可运行软件产物」通用 Agent 平台** 的系统架构、成熟技术复用选型、核心状态机、接口契约以及 **V1 Demo（先能用）与 V2（后续深度优化）** 的边界划分。

### 1.1 核心选型策略：最大化复用成熟基础设施
本平台不重复造轮子，各核心层均优先采用社区成熟组件，将自研工作聚焦在 **PRD 结构化分析、跨模块占位推导、动态技术栈决策及 Web UI 交互编排**：

| 系统分层 | 选用的成熟技术 / 工具 | 解决的问题（不再从零手写） |
| :--- | :--- | :--- |
| **Web 服务与实时流** | Python 3.12 (`uv`) + `FastAPI` + `sse-starlette` + `SQLite` | REST 接口、异步任务调度、SSE 实时日志推送 |
| **Agent 编排与 HITL 断点** | **`LangGraph`** + **`langgraph-checkpoint-sqlite`** | 有向图流程控制、Gate A/B `interrupt()/resume` 挂起恢复、循环修复边、状态持久化 |
| **大模型与结构化输出** | 官方 **`openai` Python SDK** (`AsyncOpenAI`) + **`instructor`** (或原生 `.parse()`) | 兼容 `.env` Codex 代理、`/models` 动态模型拉取、Pydantic 强类型 JSON 校验与自动纠错重试 |
| **多格式文档解析** | **`markitdown`**（Microsoft 开源）+ `python-docx`（复杂表格兜底） | `.docx` / `.pdf` / `.md` / `.txt` 转结构化 Markdown |
| **代码生成与自修复引擎** | **`CodingAgentAdapter`** 调用现成 Coding Agent CLI（主选 **`OpenAI Codex CLI`**，备选 **`Aider`**） | 成熟的文件读写、代码编辑、终端命令执行、报错自修复与工程组装闭环 |
| **Web UI 工作台** | `React 18` + `TypeScript` + `Vite` + **`Ant Design` / `shadcn/ui`** + **`@monaco-editor/react`** + `react-markdown` | 模块勾选树、对比卡片、实时代码预览器、Markdown 报告渲染 |
| **基础验证工具链** | **`uv`** / **`ruff`** / **`tsc --noEmit`** / **`pytest`** + **`httpx`** | 依赖安装、语法静态检查、端口健康检查与基础 API 冒烟测试 |

### 1.2 运行环境与模型配置约定
* **Python 环境**：统一采用 `uv` 管理 Python 3.12 虚拟环境与依赖。
* **大模型代理配置**：
  * 自动读取根目录 [.env](file:///d:/code/OPC/.env) 中的 `BASE_URL` 与 `API_KEY`（敏感凭证仅驻留服务端，前端只展示掩码状态）。
  * 通过 `AsyncOpenAI(base_url=..., api_key=...).models.list()` 动态拉取可用模型列表，由用户在 Web UI 下拉选择。

---

## 2. 系统总体架构

```mermaid
flowchart TB
    subgraph Client["Web UI 工作台 (React + TS + Vite + AntD/shadcn + Monaco)"]
        UI_Model["顶部模型选择器 (动态拉取 /models)"]
        UI_Dash["PRD 上传与任务列表"]
        UI_GateA["Gate A: 模块勾选树 & 自动占位预览"]
        UI_GateB["Gate B: 动态技术栈 & 架构 IR 审阅"]
        UI_Live["SSE 实时执行日志 / 文件树 / 产物预览"]
    end

    subgraph Server["FastAPI 网关 & LangGraph 编排层 (Python 3.12 + uv)"]
        API["FastAPI REST + sse-starlette"]
        Graph["LangGraph StateGraph (interrupt / resume)"]
        Checkpointer[("SqliteSaver\n(断点状态持久化)")]
        TaskDB[("app.db\n(任务列表 & SSE 事件历史)")]
    end

    subgraph StageNodes["LangGraph 核心节点 (Domain-Agnostic)"]
        N1["parse_prd\n(markitdown + docx 表格增强)"]
        N2["analyze_requirements\n(openai+instructor 提取/去重/依赖图)"]
        N3["gate_a_scope\n(interrupt 等待裁剪 + 计算 StubEntitySpec)"]
        N4["design_architecture\n(env_probe + 动态选型 + ArchitectureIR)"]
        N5["gate_b_architecture\n(interrupt 等待确认技术栈与 IR)"]
        N6["code_and_build\n(CodingAgentAdapter -> Codex CLI / Aider)"]
        N7["verify_smoke\n(静态检查 + 启动健康探测 + 基础冒烟)"]
        N8["heal_code\n(回传失败日志给 Coding Agent CLI 修复)"]
        N9["package_deliverables\n(生成追溯矩阵/报告 + Zip)"]
    end

    subgraph Sandbox["隔离执行区 & 外部代理"]
        LLM["Codex / OpenAI 代理 (.env: BASE_URL + API_KEY)"]
        WS["generated_projects/<task_id>/\n(SPEC.md + ir.json + 目标源码)"]
    end

    Client <-->|"HTTP + SSE"| API
    API <--> Graph
    Graph <--> Checkpointer
    API <--> TaskDB
    N1 --> N2 --> N3 --> N4 --> N5 --> N6 --> N7
    N7 -->|"失败且重试 < max_retries"| N8 --> N7
    N7 -->|"通过或达上限"| N9
    N2 <--> LLM
    N4 <--> LLM
    N6 <-->|"子进程 + 环境变量注入"| WS
    N8 <-->|"子进程续修"| WS
    WS <-->|"CLI 直连"| LLM
```

---

## 3. LangGraph 状态机与 HITL 断点设计

### 3.1 图状态定义（`PipelineState`）

```python
class PipelineState(TypedDict):
    task_id: str
    selected_model: str
    prd_path: str
    prd_filename: str
    workspace_dir: str

    # 阶段产物
    parsed_markdown: str
    analyzed_roles: list[dict]
    analyzed_modules: list[dict]
    approved_modules: list[dict]
    stub_entities: list[dict]
    user_notes: str

    env_capabilities: dict
    tech_options: list[dict]
    architecture_ir: dict

    # 验证与修复状态
    coding_attempts: int
    heal_round: int
    max_heal_rounds: int          # V1 Demo 默认设为 2
    verification_passed: bool
    verification_summary: dict
    last_error_log: str

    deliverable_zip_path: str
```

### 3.2 断点挂起与恢复流程
1. 任务创建后，FastAPI 通过后台异步任务启动 `graph.ainvoke(initial_state, config={"configurable": {"thread_id": task_id}})`。
2. 流程执行完 `analyze_requirements` 进入 `gate_a_scope` 节点时调用 `langgraph.types.interrupt(payload)`：
   * `SqliteSaver` 自动持久化此刻全部 `PipelineState`；
   * 网关向前端 SSE 推送 `gate_waiting` 事件（`gate="A"`）。
3. 用户在前端勾选裁剪后的模块并提交 `POST /api/tasks/{id}/approve-scope`：
   * FastAPI 唤醒执行 `graph.ainvoke(Command(resume=approved_payload), config=...)`，节点计算 `stub_entities` 后无缝流转到 `design_architecture`。
4. 到达 `gate_b_architecture` 同理挂起与唤醒，之后自动进入 `code_and_build` → `verify_smoke` 闭环直至 `package_deliverables`。

---

## 4. 核心模块详细设计

### 4.1 LLM 网关与动态模型选择（`app/llm/client.py`）
* **基础配置**：启动加载 [.env](file:///d:/code/OPC/.env) 的 `BASE_URL` 与 `API_KEY`。对 `BASE_URL` 做路径规范化（若无 `/v1` 后缀，自动兼容探测 `/v1` 与根路径）。
* **动态模型查询**：调用 `AsyncOpenAI(...).models.list()` 获取可用模型 ID 列表并返回前端。用户选中的 `model_id` 保存在当前任务中，同时透传给下游 Coding Agent CLI。
* **结构化输出**：使用 `instructor.from_openai(client)`（或 `client.beta.chat.completions.parse`），直接将 `AnalyzedPRD`、`TechStackOptions`、`ArchitectureIR` 等 Pydantic 模型交给库完成 Schema 约束与自动校验重试。

### 4.2 通用文档解析与需求分析（`app/agent/parser.py` & `analyzer.py`）
1. **文档转 Markdown**：优先使用 `markitdown` 将 `.docx` / `.pdf` / `.md` / `.txt` 转换为保留标题和表格的 Markdown 文本。针对 `.docx` 中可能存在超宽/合并单元格的招标表格（如 [实训室平台.docx](file:///d:/code/OPC/实训室平台.docx)），补充 `python-docx` 单元格抽取校验，确保无正文丢失。
2. **分块抽取与去重归并**：
   * 若 Markdown 过长，按章节块分段调用 `Analyzer` 提取角色、模块、功能点（保留原条款中的字段要求、`★`/`▲` 重点标记、数量约束如“最多 5 级”、外部硬件/第三方集成标志 `external_mock`）及引用的实体名 `referenced_entities`。
   * 全局归并阶段合并语义重叠模块（如合并“用户管理”与“学员管理”），并记录 `merged_from`。
3. **跨模块自动占位算法（Gate A 提交时执行）**：
   * 设用户保留的模块集合为 $S_{selected}$。
   * 遍历所有已选模块中功能点引用的实体 $E$，若 $E$ 的归属模块不在 $S_{selected}$ 中，则自动生成 `StubEntitySpec`（含最小主键、名称/编码/状态字段、基础列表查询接口与 3~5 条预置演示数据），随需求范围一起传入下一阶段。

### 4.3 环境探测与动态技术栈顾问（`app/agent/env_probe.py` & `architect.py`）
1. **`EnvironmentProbe`**：检测本机实际可用的命令行工具及版本（`uv` / Python 3.12、`node` / `npm`、`dotnet`、`git` 等），形成 `EnvCapabilities`。
2. **`TechStackAdvisor`**：结合裁剪后需求的特征（是否 B/S 管理后台、是否需复杂表单树、是否含 AI/文档处理、PRD 显式架构要求等）以及 `EnvCapabilities`，推荐 **1 个主方案 + 1~2 个备选方案**（均附带推荐理由与本地可运行状态）。
3. **契约落盘（`SPEC.md` + `architecture_ir.json`）**：
   用户在 Gate B 确认技术栈与核心实体/API 概览后，节点在隔离目录 `generated_projects/<task_id>/` 中写入两份核心输入文件，供下游 Coding Agent CLI 消费：
   * `architecture_ir.json`：机器可读的权威契约（技术栈、实体表结构及 Stub 标记、RBAC 角色权限、API 端点、前端页面路由、预置账号、构建/启动/健康检查命令）；
   * `.agent_spec/SPEC.md`：清晰的人类/Agent 可读工程规格书（含每条已选功能的具体字段与业务规则约束、跨模块占位说明、以及严格要求使用预置脚手架而非手搓配置）。

### 4.4 编码与自修复执行器（`CodingAgentAdapter`）

核心思想：**不自己重造文件编辑与修错循环，直接封装并调用成熟的 Coding Agent CLI**。

```python
class CodingAgentAdapter(Protocol):
    async def run_task(
        self,
        workspace_dir: Path,
        prompt: str,
        model: str,
        base_url: str,
        api_key: str,
        on_log: Callable[[str], Awaitable[None]],
    ) -> CodingRunResult: ...
```

1. **主实现 `CodexCliAdapter`**：
   * 在独立子目录 `generated_projects/<task_id>/` 下启动非交互式 **`codex exec`**（通过子进程环境变量注入从 `.env` 读取的 `OPENAI_API_KEY`、`OPENAI_BASE_URL` 及用户选择的 `--model`）。
   * 指示 Coding Agent CLI 严格阅读 `.agent_spec/SPEC.md` 与 `architecture_ir.json`，优先使用现成脚手架（如 `uv init`、`npm create vite@latest`）初始化工程，按契约完成前后端代码、数据库初始化与预置测试账号，并写入 `start.ps1` / `README.md`。
   * 通过 `asyncio.create_subprocess_exec` 实时读取 stdout/stderr 流，转发至前端 SSE 日志流，并周期性刷新目录树通知前端文件变化。
2. **备用实现 `AiderAdapter`**：
   * 相同接口下支持切换至 `aider --message ... --yes`（Python 生态直接可用 `uv` 安装），避免单家 CLI 出现本地环境兼容问题时卡死整个平台。

### 4.5 验证器与闭环自修复（`verify_smoke` & `heal_code`）
* **V1 Demo 验证流程**：
  1. 依据 `architecture_ir.json` 中的 `build_commands` 在目标工作区执行依赖安装与静态/构建检查（如 `uv sync` / `ruff check` / `tsc --noEmit` / `npm run build`）；
  2. 分配空闲本地端口启动生成的后端服务，轮询 `healthcheck_url` 确认进程存活；
  3. 使用 `httpx` 执行基础冒烟测试（健康检查 `200`、预置角色账号登录获取 Token、核心资源接口连通性）。
* **失败自修复**：若上述任一步失败，截取关键错误输出与命令上下文，整理成修复 Prompt 再次调用 `CodingAgentAdapter` 在原工作区进行修复（V1 默认 `max_heal_rounds = 2`），修复后重新验证。

### 4.6 产物打包（`package_deliverables`）
在工作区生成标准交付文档并打包为 `<task_id>_deliverable.zip`：
* `TRACEABILITY.md`：原 PRD 模块 → 本次状态（`已实现` / `轻量占位` / `已裁剪`）对照表；
* `ARCHITECTURE.md`：选定技术栈及理由、表结构与 API 说明；
* `VERIFICATION_REPORT.md`：构建命令、冒烟测试结果与修复记录；
* 完整可运行工程源码 + `README.md`（含预置测试账号和一键启动指令）。

---

## 5. V1 Demo 与 V2 后续优化分期规划

为了确保最快交付一个**真实可用、能通过演示与基础验收的 V1 Demo**，明确区分 V1 与 V2 范围：

| 维度 | V1 Demo（当前阶段实现） | V2 后续优化（预留扩展，当前不做） |
| :--- | :--- | :--- |
| **编码与修错内核** | 调用现成 `Codex CLI`（`Aider` 备用）单次主生成 + 最多 2 轮基础修复 | 大型项目多 Agent 分模块并发编码 + Git 微步快照与自动回滚 |
| **前后端契约对齐** | 通过共享 `architecture_ir.json` + `SPEC.md` 约束 | 后端生成后自动导出 `/openapi.json`，用 `openapi-typescript` 自动生成前端 SDK |
| **验证深度** | 静态检查（`ruff`/`tsc`/`build`）+ 服务启动探测 + 基础接口冒烟 | `schemathesis` 全接口模糊测试 + `Playwright` 无头浏览器页面渲染与业务规则断言 |
| **动态技术栈覆盖** | 在本地可验证的 2~3 套主流组合中按 PRD 动态选择（如 FastAPI+React、Express+React、FastAPI+轻前端） | 扩展全量 Stack Adapter Registry（Go/Java/.NET 等复杂容器化多服务栈） |
| **防偷懒质量守卫** | 由 Coding Agent CLI 提示词约束完整实现 | 独立 AST/正则静态扫描阻断 `TODO` / 省略号占位 |

---

## 6. 数据库与 API 契约（精简清晰版）

### 6.1 SQLite 元数据表（`backend/data/app.db`）
* `tasks`：`id`, `title`, `status`, `prd_filename`, `selected_model`, `workspace_dir`, `created_at`, `updated_at`
* `task_events`：`id`, `task_id`, `seq`, `event_type`, `stage`, `message`, `payload_json`, `created_at`（用于 SSE 断线重连回放）
* *(注：LangGraph 的图状态与 Gate A/B 断点快照直接由 `langgraph-checkpoint-sqlite` 托管于 `checkpoints.db`，无需重复建表。)*

### 6.2 核心 REST + SSE 接口
* `GET /api/llm/status`：返回 `.env` 加载状态（`BASE_URL`、掩码后 `API_KEY`）。
* `GET /api/llm/models`（支持 `?refresh=true`）：调用代理端 `/models` 返回可选模型清单。
* `GET /api/env`：返回 `EnvironmentProbe` 探测结果。
* `POST /api/tasks`：上传 PRD 文件或文本 + `selected_model`，启动 LangGraph 流水线。
* `GET /api/tasks` / `GET /api/tasks/{id}`：查询任务列表与当前状态/快照。
* `GET /api/tasks/{id}/events`：基于 `sse-starlette` 的实时事件流（`stage_changed`、`log`、`gate_waiting`、`file_written`、`completed`、`failed`）。
* `POST /api/tasks/{id}/approve-scope`：提交 Gate A 确认，调用 LangGraph `Command(resume=...)` 继续。
* `POST /api/tasks/{id}/approve-architecture`：提交 Gate B 确认，唤醒 Coding Agent CLI 执行。
* `GET /api/tasks/{id}/files` & `GET /api/tasks/{id}/files/content`：浏览生成工程目录与源码。
* `GET /api/tasks/{id}/download`：下载交付 `.zip`。

---

## 7. 通用性红线与验收测试设计

1. **零领域硬编码约束**：`parser`、`analyzer`、`architect`、`CodingAgentAdapter` 的所有提示词与代码逻辑**严禁出现**“实训室”“班级”“学员”“组织树”“弱口令”等具体业务词，确保任意领域 PRD 输入均等对待。
2. **双用例验收**：
   * **主验收用例（[实训室平台.docx](file:///d:/code/OPC/实训室平台.docx)）**：上传后在 Gate A 裁剪保留「基础架构与权限（一、三、四）」与「组织与用户班级（二、六、七）」，确认系统自动补全班级关联的轻量课程/实验占位；经过 Gate B 与 Codex CLI 生成验证后，启动生成系统实测 RBAC 三角色登录、弱口令校验、最多 5 级组织树、学员批量导入/改密与班级管理闭环。
   * **泛化对照用例（第二份独立 PRD，如 IT 工单系统）**：不修改 Agent 代码直接跑通，验证不同领域模型推导、技术栈决策与可运行交付。
