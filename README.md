# 对话式软件开发 Agent 平台

本项目正在从“一次性 PRD 生成流水线”调整为**以项目文件夹和多轮对话为中心的软件开发 Agent**。用户可直接开始独立对话，也可自行选择已有项目文件夹或选择位置创建项目；同一项目支持多个对话，共享当前工程。Agent 面向 PRD 开发，也能根据自然语言需求持续修改、构建和验证软件。

## 当前状态

仓库当前代码仍以旧版“上传 PRD → 两次固定确认 → 生成并打包”流程为主，尚未实现新版项目文件夹选择、项目多对话与持续开发。旧版验收情况见[历史验证记录](docs/verification/v1-2026-11-30.md)，不可视为新版 V1 验收结果。

## 项目文档

- [需求规格](docs/requirements.md)：产品定位、项目与对话模型、V1 验收
- [系统设计](docs/system_design.md)：目标架构、工作区授权、Agent 执行循环与接口草案
- [实现计划](docs/implementation_plan.md)：从现有流水线迁移到对话式项目 Agent 的里程碑
- [开发规范](docs/development_standards.md)：安全、代码约定与 Definition of Done
- [文档目录规则](docs/README.md)
- [验收 PRD 分类规则](sample_prds/README.md)

测试输入包括 [实训室平台.docx](sample_prds/acceptance/实训室平台.docx) 与 [IT 工单示例](sample_prds/examples/it_ticket_system.md)，只用于外部泛化验收。

## 本地开发

当前启动脚本和界面对应旧版流水线，不能代表新版交互已实现。后端依赖通过 backend/ 下的 uv 管理，前端依赖通过 frontend/ 下的 npm 管理；模型代理配置放在本地根目录 .env，不要提交密钥。
