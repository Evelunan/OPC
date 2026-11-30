# 项目工作区指令（AGENTS.md）

本文件为项目级常驻工程指引，所有在本工作区开启的新对话与编码 Agent 必须遵守以下约定。

## 1. 项目概览

本项目旨在构建一个**领域无关的「PRD 文档 → 可运行软件产物」通用 Agent Web 平台**（当前优先落地 **V1 Demo**，深度强化特性归入 V2）。

* **核心输入输出**：用户上传任意领域的 PRD（`.docx` / `.md` / `.txt` / `.pdf`），经过两阶段 **Human-in-the-Loop（HITL）** 确认（Gate A 范围裁剪 + 跨模块占位实体；Gate B 动态技术栈与架构 IR），调用现成 Coding Agent CLI 生成可运行工程并执行基础验证与修复，最终打包交付源码与追溯/验证文档。
* **验收测试文档**：`sample_prds/acceptance/实训室平台.docx` **仅作为外部验收测试输入**（在 Gate A 裁剪保留「基础架构与权限」与「组织与用户班级」两大核心域，自动合成班级关联所需的轻量课程/实验占位），同时需配合第二份独立领域 PRD（如 IT 工单系统）验证跨领域泛化能力。

## 2. 权威文档索引（动手前必读）

开展任何设计、编码或验收任务前，请按需读取 `docs/` 下的权威基线文档：

文档目录与新增文档的归档规则见 `docs/README.md`；测试 PRD 的存放规则见 `sample_prds/README.md`。

* **需求规格**：`docs/requirements.md`（功能范围、V1/V2 分期、双维度验收标准）
* **系统设计**：`docs/system_design.md`（LangGraph 状态机、HITL 机制、接口契约、Coding CLI 适配与复用栈）
* **实现计划**：`docs/implementation_plan.md`（工程目录结构、模块清单、V1 实施顺序与验证方案）
* **开发规范**：`docs/development_standards.md`（工具链、安全红线、编码风格、前后端约定与自检清单）

## 3. 核心技术栈与工具链约定

* **后端与 Agent 编排**：Python 3.12（**强制使用 `uv` 管理**，禁止混用系统 `pip` / `conda`）+ `FastAPI` + `sse-starlette` + `LangGraph` + `langgraph-checkpoint-sqlite` + `openai` SDK（`AsyncOpenAI`）+ `instructor` + `markitdown`。
* **编码与自修复执行器**：通过 `CodingAgentAdapter` 隔离调用现成 Coding Agent CLI（主选 `@openai/codex` CLI，备选 `aider`），禁止从零重复造复杂文件修错循环。
* **前端工作台**：`React 18` + `TypeScript`（`strict: true`）+ `Vite` + `TailwindCSS` + `Ant Design` / `shadcn/ui` + `@monaco-editor/react` + `react-markdown`。
* **大模型代理配置**：默认读取根目录 `.env` 中的 `BASE_URL` 与 `API_KEY`（兼容 OpenAI / Codex 代理），并通过 `/models` 接口动态拉取模型列表供前端用户选择。

## 4. 不可违背的工程红线

1. **严禁领域硬编码**：在代码、配置及 `backend/app/agent/prompts/` 中，**禁止出现**“实训室”“班级”“学员”“组织树”“弱口令”等特定测试文档业务词；所有业务模型与测试必须从输入 PRD 与 `ArchitectureIR` 动态推导。
2. **密钥与沙箱安全**：
   * 严禁提交 `.env`、`*.db`、`generated_projects/`；接口与日志严禁回显完整 `API_KEY`。
   * 目标工程读写必须严格校验在 `generated_projects/<task_id>/` 内（防路径穿越）；子进程禁用 `shell=True`，必须设置超时并在 Windows 下清理完整进程树。
3. **契约与编码规范**：
   * 前后端 JSON 字段统一使用 `snake_case`，核心数据模型统一使用 `Pydantic v2`，前端禁止使用 `any`。
   * HITL 暂停统一通过 `LangGraph` `interrupt()` + `SqliteSaver` 实现，阻塞 IO 必须放入 `asyncio.to_thread`。
4. **交付前检查（Definition of Done）**：
   * 后端：`uv run ruff check .` 与 `uv run pytest` 全部通过；
   * 前端：`npx tsc --noEmit` 与 `npm run build` 零报错。
