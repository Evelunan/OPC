# 文档目录

## 权威基线

以下四份文档固定放在 `docs/` 根目录，便于开发前查阅；有约束变更时直接更新对应文档，避免出现多个互相矛盾的“最新版”。

| 文件 | 用途 |
| --- | --- |
| [`requirements.md`](requirements.md) | 功能范围、V1/V2 边界与验收标准 |
| [`system_design.md`](system_design.md) | 架构、状态机与接口契约 |
| [`implementation_plan.md`](implementation_plan.md) | 实施顺序与验证计划 |
| [`development_standards.md`](development_standards.md) | 开发、安全与交付规范 |

## 后续文档放置规则

| 内容 | 位置 |
| --- | --- |
| 设计取舍及原因 | `docs/decisions/`，一项决策一份 Markdown |
| 部署、操作及排障指南 | `docs/guides/` |
| 手工验收记录与阶段总结 | `docs/verification/` |
| 外部验收与跨领域示例 PRD | `sample_prds/`，按其 README 分类 |
| 项目级需求摘要及按需生成的追溯矩阵、架构说明和验证报告 | 用户选择的项目文件夹中的明确项目文档目录；未经用户确认不得写入。临时验收产物可放 `generated_projects/<task_id>/`，不纳入 Git |

这些子目录在首次出现对应文档时再创建。根目录只放仓库入口、配置示例及启动脚本，不放新增的散落文档。
