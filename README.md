# PRD 驱动通用软件生成 Agent 平台

本项目正在建设 V1 Demo：上传任意领域的 PRD，经需求范围与架构方案两次人工确认后，调用现成 Coding Agent CLI 生成可运行工程，并完成基础验证与打包交付。

## 当前状态

V1 工作台包含 PRD 上传、动态模型选择、需求范围与架构两次人工确认、Coding Agent CLI 调用、基础验证和源码打包。实施背景见 [`docs/implementation_plan.md`](docs/implementation_plan.md)。

**验收状态**：两份真实 PRD 均已运行至 Gate B。当前环境拒绝 Coding Agent CLI 写入生成目录，完整代码生成与目标工程验收尚未通过。详见 [`docs/verification/v1-2026-11-30.md`](docs/verification/v1-2026-11-30.md)。

## 本地启动

1. 安装 `uv`（Python 3.12）、Node.js/npm 与 Codex CLI。
2. 复制 `.env.example` 为根目录 `.env`，填写 `BASE_URL` 和 `API_KEY`。
3. 在 `backend/` 执行 `uv sync --python 3.12`；在 `frontend/` 执行 `npm install`；在 `backend/cli/` 执行 `npm install` 安装项目内的 Codex CLI。
4. 在项目根目录运行 `./start_platform.ps1`，打开 `http://127.0.0.1:5173`。


后端接口文档位于 `http://127.0.0.1:8000/docs`。生成工程放在 `generated_projects/<task_id>/`，每次任务完成后可从工作台下载源码包。

## 项目资料

- [`docs/requirements.md`](docs/requirements.md)：需求范围与验收标准
- [`docs/system_design.md`](docs/system_design.md)：系统架构与接口设计
- [`docs/implementation_plan.md`](docs/implementation_plan.md)：V1 实施顺序
- [`docs/development_standards.md`](docs/development_standards.md)：开发与安全规范
- [`docs/README.md`](docs/README.md)：文档目录与归档规则
- [`sample_prds/README.md`](sample_prds/README.md)：测试 PRD 分类
- [`sample_prds/acceptance/实训室平台.docx`](sample_prds/acceptance/实训室平台.docx)：外部验收测试输入，仅作为 PRD 上传测试材料
- [`sample_prds/examples/it_ticket_system.md`](sample_prds/examples/it_ticket_system.md)：跨领域泛化对照输入

## 本地配置

复制 `.env.example` 为 `.env`，在本机填写 `BASE_URL` 与 `API_KEY`。`.env`、运行期数据库及 `generated_projects/` 已被 Git 忽略。
