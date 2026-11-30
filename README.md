# PRD 驱动通用软件生成 Agent 平台

本项目正在建设 V1 Demo：上传任意领域的 PRD，经需求范围与架构方案两次人工确认后，调用现成 Coding Agent CLI 生成可运行工程，并完成基础验证与打包交付。

## 当前状态

目前已完成需求与设计基线，应用代码尚未实现。开发顺序见 [`docs/implementation_plan.md`](docs/implementation_plan.md)。

## 项目资料

- [`docs/requirements.md`](docs/requirements.md)：需求范围与验收标准
- [`docs/system_design.md`](docs/system_design.md)：系统架构与接口设计
- [`docs/implementation_plan.md`](docs/implementation_plan.md)：V1 实施顺序
- [`docs/development_standards.md`](docs/development_standards.md)：开发与安全规范
- [`docs/README.md`](docs/README.md)：文档目录与归档规则
- [`sample_prds/README.md`](sample_prds/README.md)：测试 PRD 分类
- [`sample_prds/acceptance/实训室平台.docx`](sample_prds/acceptance/实训室平台.docx)：外部验收测试输入，仅作为 PRD 上传测试材料

## 本地配置

复制 `.env.example` 为 `.env`，在本机填写 `BASE_URL` 与 `API_KEY`。`.env`、运行期数据库及 `generated_projects/` 已被 Git 忽略。
