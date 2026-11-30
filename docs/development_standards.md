# PRD 驱动通用软件生成 Agent 平台 — 开发规范说明书

> 配套文档：[requirements.md](file:///d:/code/OPC/docs/requirements.md) ｜ [system_design.md](file:///d:/code/OPC/docs/system_design.md) ｜ [implementation_plan.md](file:///d:/code/OPC/docs/implementation_plan.md)

本规范适用于「PRD 驱动通用软件生成 Agent 平台（V1 Demo 及后续迭代）」的全部研发工作，旨在保证代码质量、运行安全、前后端契约一致性以及 **Agent 的领域通用性**。

---

## 1. 仓库目录与 Git 管理规范

### 1.1 标准目录边界
```text
OPC/
├── docs/                      # 需求、系统设计、实现计划与开发规范（仅文档）
├── sample_prds/               # 泛化测试用的公开示例 PRD（不含敏感数据）
├── backend/                   # FastAPI + LangGraph 后端工程（uv 管理）
│   ├── app/
│   │   ├── agent/prompts/     # 独立管理的 Prompt 模板文件（禁止散落硬编码）
│   │   └── ...
│   └── tests/                 # pytest 自动化测试
├── frontend/                  # React + TypeScript + Vite 前端工程（npm 管理）
├── generated_projects/        # [运行期产物] Agent 生成的目标工程隔离目录
├── .env                       # [本地密钥] BASE_URL 与 API_KEY（严禁提交）
└── .gitignore
```

### 1.2 `.gitignore` 强制忽略清单
以下目录与文件**严禁提交到版本库**：
- `.env`、`*.env.local`
- `backend/.venv/`、`__pycache__/`、`.pytest_cache/`、`.ruff_cache/`
- `backend/data/*.db`、`backend/data/*.db-*`
- `generated_projects/`
- `frontend/node_modules/`、`frontend/dist/`

### 1.3 提交信息规范（Conventional Commits）
格式：`<type>(<scope>): <简短中文或英文说明>`
- `feat(agent): ...`（新功能，如新增 LangGraph 节点或适配器）
- `fix(verifier): ...`（缺陷修复）
- `docs(design): ...`（文档更新）
- `refactor(ui): ...`（重构）
- `test(parser): ...`（补充测试）

---

## 2. 环境、依赖与密钥安全规范

### 2.1 Python 工具链（强制 `uv` + Python 3.12）
- 后端环境统一在 `backend/` 下通过 `uv` 管理，**禁止混用系统全局 `pip` 或 `conda`**。
- 新增依赖必须使用 `uv add <pkg>`（开发依赖用 `uv add --dev <pkg>`），确保 `pyproject.toml` 与 `uv.lock` 同步更新。
- 所有 Python 命令统一通过 `uv run` 执行（例如 `uv run uvicorn app.main:app`、`uv run pytest`、`uv run ruff check .`）。

### 2.2 前端工具链（Node.js + `npm`）
- 前端依赖统一在 `frontend/` 下通过 `npm install` 管理，提交代码时须保留 `package-lock.json`。
- 代码变更后必须通过 `npx tsc --noEmit` 与 `npm run build` 检查。

### 2.3 密钥与凭证安全（红线）
1. `.env` 中的 `API_KEY` 与 `BASE_URL` 仅由后端服务端读取。
2. **禁止泄露给前端**：`/api/llm/status` 等接口仅允许返回布尔状态与脱敏掩码（如 `sk-****1234`），禁止返回完整 `API_KEY`。
3. **禁止落盘到目标工程**：调用 `CodingAgentAdapter`（如 `Codex CLI` / `Aider`）时，仅通过**子进程内存环境变量**传入凭证，**严禁**将 `API_KEY` 写入 `SPEC.md`、`architecture_ir.json`、`task_events` 日志或生成的源码中。

---

## 3. 后端开发规范（Python 3.12 + FastAPI + LangGraph）

### 3.1 代码风格与类型安全
- **静态检查与格式化**：统一使用 **`ruff`**（行宽 `100`，目标版本 `py312`）。禁止出现未使用的导入、未捕获宽泛 `except:`（至少捕获 `Exception` 并记录上下文日志）。
- **类型注解**：所有公开函数、FastAPI 路由参数/返回值、Agent 节点入参必须具备完整类型注解。
- **数据契约**：模块间、前后端间及 Agent 阶段间传递的核心数据结构一律使用 **`Pydantic v2` `BaseModel`**（如 `ModuleSpec`、`StubEntitySpec`、`ArchitectureIR`），禁止长期传递无 Schema 约束的自由 `dict`。

### 3.2 异步非阻塞规范
- FastAPI 路由与 LangGraph 节点默认使用 `async def`。
- 任何同步阻塞操作（如 `markitdown` 解析大文档、压缩生成 `.zip` 包、同步磁盘大文件遍历）必须包裹在 `await asyncio.to_thread(...)` 中执行，避免阻塞主事件循环导致 SSE 日志卡顿。

### 3.3 LangGraph 与 HITL 状态管理规范
1. **节点职责单一与幂等**：每个 Graph 节点只负责一个清晰阶段，中间产出写入 `PipelineState`，禁止把业务状态存放在模块级全局 Python 变量中。
2. **标准断点暂停**：Gate A 与 Gate B 必须通过 `langgraph.types.interrupt(...)` 触发暂停，配合 `SqliteSaver` 自动落盘，**禁止**在节点内部写 `while True: await asyncio.sleep(...)` 轮询等待前端确认。
3. **日志可观测**：禁止在业务代码中使用 `print()` 输出运行过程；统一使用 Python `logging` + 结构化事件发射器写入 `task_events` 并推送 SSE。

### 3.4 子进程、沙箱路径与进程回收规范（安全核心）
调用 `CodingAgentAdapter`、`EnvironmentProbe` 与 `AdaptiveVerifier` 时必须遵守：
1. **禁止 `shell=True`**：启动子进程一律使用 `asyncio.create_subprocess_exec(*args, cwd=...)` 传参列表，杜绝命令注入。
2. **路径穿越防护**：所有读写生成工程文件的路径必须经过统一校验函数：
   ```python
   target = (workspace_dir / rel_path).resolve()
   if not target.is_relative_to(workspace_dir.resolve()):
       raise ValueError("Illegal path outside workspace")
   ```
3. **强制超时与进程树清理**：
   - Coding CLI 执行（建议上限 `600s`）、构建命令（建议 `180s`）、服务健康探测（建议 `30s`）必须带 `asyncio.wait_for` 超时控制。
   - 冒烟测试结束或超时发生时，必须在 `finally` 块中彻底终止整个子进程树（Windows 下注意通过 `taskkill /F /T /PID <pid>` 清理衍生子进程），防止残留进程占用测试端口。

---

## 4. 前端开发规范（React 18 + TypeScript + Vite）

### 4.1 TypeScript 与目录分层
- `tsconfig.json` 必须开启 `"strict": true`，业务代码**禁止使用 `any`**（极特殊第三方库类型缺失需显式注释原因并使用 `unknown` 收窄）。
- 分层清晰：
  - `src/types/`：与后端 Pydantic 模型一一对应的接口类型定义；
  - `src/services/`：统一封装 HTTP 请求与 SSE 订阅客户端，组件内禁止散落裸 `fetch`；
  - `src/components/`：通用与各阶段业务组件（如 `ScopeReviewPanel`、`ArchitectureReviewPanel`）；
  - `src/pages/`：页面级容器组件。

### 4.2 交互与 SSE 健壮性规范
1. **SSE 生命周期清理**：组件卸载或切换任务时必须关闭 SSE 连接，防止内存泄漏与串流污染。
2. **防重复提交**：HITL 确认按钮（Gate A / Gate B 提交）与任务创建按钮在请求进行中必须置为禁用 Loading 状态，防止重复唤醒 LangGraph 线程导致 `409 Conflict`。
3. **大文件预览保护**：右侧文件树预览单文件超过设定阈值（如 `500KB`）或二进制文件时，给出截断提示或仅提供下载，避免浏览器 Monaco Editor 卡死。

---

## 5. Agent 通用性与 Prompt 工程规范（核心红线）

> [!CAUTION]
> **防硬编码红线（验收否决项）**
> 本系统的核心考察点是 **通用性**。任何违反以下条款的代码均视为严重缺陷：

1. **禁止出现领域特定词汇**：在 `backend/`、`frontend/` 的代码与 `prompts/` 模板中，**严禁硬编码**任何针对特定验收用例的业务名词（例如“实训室”“学员”“教师”“班级”“组织树”“弱口令”“实验手册”等）。
2. **Prompt 模板集中管理**：所有 LLM 提示词统一存放在 `backend/app/agent/prompts/*.md`（或 `.j2`），按模板变量动态注入 PRD 文本、环境能力与 `ArchitectureIR`。
3. **Coding Agent CLI 指令约束**：向 `Codex CLI` / `Aider` 下发 `.agent_spec/SPEC.md` 时，Prompt 必须明确要求：
   - 优先使用目标栈标准脚手架初始化工程；
   - 严格实现 `architecture_ir.json` 中定义的全部角色、接口、Stub 占位实体与业务规则；
   - **禁止**输出 `TODO`、`pass`、`NotImplementedError` 或 `// ... 其余省略` 等占位代码；
   - 必须提供预置测试账号（Seed Data）及可一键启动脚本与 `README.md`。

---

## 6. 前后端接口与错误处理规范

1. **字段命名统一**：前后端 JSON 交互统一采用 **`snake_case`**（与 FastAPI / Pydantic 默认序列化保持一致），避免前后端来回转换出错。
2. **统一错误响应格式**：
   ```json
   {
     "code": "INVALID_STATE_TRANSITION",
     "message": "当前任务不在等待范围确认状态，无法执行 Gate A 提交",
     "detail": null
   }
   ```
3. **标准状态码约定**：
   - `400`：上传格式不支持、参数校验失败；
   - `404`：任务或生成文件不存在；
   - `409`：任务状态冲突（如任务未停在 `WAITING_SCOPE_APPROVAL` 却请求 `approve-scope`）；
   - `502`：上游 `.env` 模型代理连接失败或异常响应。

---

## 7. 交付前自检清单（Definition of Done）

每次完成一个开发里程碑或准备提交前，开发者必须逐项确认以下检查全部通过：

- [ ] **后端代码规范与单测**：在 `backend/` 执行 `uv run ruff check .` 与 `uv run pytest` 全部通过；
- [ ] **前端类型与打包**：在 `frontend/` 执行 `npx tsc --noEmit` 与 `npm run build` 零错误通过；
- [ ] **安全核查**：确认 `.env` 未入库，接口响应与日志中无完整 `API_KEY` 泄露；
- [ ] **通用性核查**：检索 `backend/` 与 `frontend/` 源码及 Prompt，确认无任何针对测试 PRD 的硬编码分支或业务词汇；
- [ ] **双用例回归**：至少使用 [实训室平台.docx](file:///d:/code/OPC/实训室平台.docx)（裁剪 2 个域）与 `sample_prds/it_ticket_system.md` 完成冒烟或全流程验证。
