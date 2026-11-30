# 测试 PRD

| 目录 | 用途 |
| --- | --- |
| `acceptance/` | 外部提供的验收输入，原件保留；当前为 [`实训室平台.docx`](acceptance/实训室平台.docx) |
| `examples/` | 项目自编的独立领域 PRD，用于验证平台泛化能力；计划加入 `it_ticket_system.md` |

测试 PRD 只能作为对话附件、项目资料或测试夹具，不能嵌入平台代码、配置或 Prompt 中形成领域硬编码。用户选择项目文件夹后，项目工程在该目录内创建或修改；用于自动验收的临时副本和隔离产物可放在 `generated_projects/<task_id>/`，不纳入 Git。
