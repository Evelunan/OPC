# 项目工作区指令（AGENTS.md）

本文件是项目级常驻工程指引。开展设计、编码与验收前，按需阅读 `docs/requirements.md`、`docs/system_design.md`、`docs/implementation_plan.md` 和 `docs/development_standards.md`；目录规则见 `docs/README.md`。

## 1. 项目目标

建设**领域无关的对话式软件开发 Agent 平台**。用户可直接开始独立对话；也可自行选择已有项目文件夹或选择位置创建项目，并在一个项目下开启多个对话。项目对话共享当前工程，Agent 能基于 PRD 或自然语言需求持续编写、验证和修改软件。

PRD 是重点能力，不是唯一入口。范围与架构审阅按任务需要触发，不再把固定 Gate A/B 流水线视为所有对话必经路径。当前仓库的旧流水线可复用解析、CLI 和验证能力，但新版 V1 以“用户选目录 + 项目多对话 + 可执行开发”为优先验收对象。

`sample_prds/acceptance/实训室平台.docx` 仅作外部验收输入，配合 `sample_prds/examples/it_ticket_system.md` 验证跨领域泛化。不可把测试文档的业务内容写入平台逻辑或提示词。

## 2. 技术栈

- 后端：Python 3.12，强制使用 `uv`；FastAPI、SSE、Pydantic v2、LangGraph 与 SQLite checkpoint、`AsyncOpenAI`、`markitdown`。
- 编码执行：通过 `CodingAgentAdapter` 调用成熟 Coding Agent CLI；平台负责对话、授权、上下文与事件，不重复造复杂编码循环。
- 前端：React 18、TypeScript strict、Vite、TailwindCSS、Ant Design 或 shadcn/ui、Monaco、react-markdown。
- 模型代理：服务端读取根目录 `.env` 的 `BASE_URL` 与 `API_KEY`，通过 `/models` 动态提供模型列表。

## 3. 工程红线

1. **用户决定项目位置**：不得静默为用户选择 `generated_projects/` 或其他目录。文件夹选择应通过受信任的本地选择机制，不能把前端提交的任意路径当作授权。所有目标文件访问须限制在用户已授权的规范化项目根目录内，校验路径穿越、符号链接和 Windows 联接点。旧 `generated_projects/<task_id>/` 规则只适用于旧任务产物或明确选择的测试工作区。
2. **领域无关**：平台代码、配置和 `backend/app/agent/prompts/` 禁止硬编码验收文档的特定业务词及业务分支；业务模型和测试须从当前 PRD、对话要求与项目代码推导。
3. **密钥与进程安全**：不得提交 `.env`、`*.db`、`generated_projects/`；接口、日志、提示词和目标工程不得泄露完整 `API_KEY`。子进程禁用 `shell=True`，设置超时，中断时清理 Windows 进程树。
4. **项目与对话隔离**：一个项目可有多个对话，但同项目写入型执行须互斥或显式解决冲突；保留已有 Git 改动。不同项目的文件、上下文和事件不得串用。
5. **契约与异步**：前后端 JSON 使用 `snake_case`，核心模型使用 Pydantic v2，前端禁止 `any`。需要用户确认时可用 LangGraph `interrupt()` 与 SQLite checkpoint；同步阻塞 IO 放入 `asyncio.to_thread`。
6. **验收诚实**：文件存在、源码映射、构建成功或健康检查均不能单独证明业务实现。需验证真实操作、权限和持久化；不得将旧版流水线成果标为新版 V1 完成。

## 4. 提交与交付检查

- 代码注释和文档字符串使用中文。
- 遵循开闭原则，新增能力优先复用既有接口或通过独立模块扩展，避免为新场景反复修改稳定逻辑。
- 按里程碑提交 Git，不长期积压未提交改动。提交标题使用中文，保留 Conventional Commit 类型前缀，例如 `fix(workspace): 修复中文路径文件浏览`。

代码交付前后端分别通过 `uv run ruff check .`、`uv run pytest`、`npx tsc --noEmit` 和 `npm run build`。文档修改需检查链接与基线一致性；不因纯文档修改伪称代码测试已运行。详细规范见 `docs/development_standards.md`。
