# AutoOS Config 规范知识入口

> PLAN-107 / document-source-v1；产品定位依据仓库 README 与既有设计，不新增业务要求。

AutoOS Config 是统一配置中心：以配置数据形状驱动通用编辑器，前端通过后端访问 AutoOS 配置。既有 README 描述统一 daemon、通用编辑器和模块注册三部分；具体实现及现有设计以各自原源为准。

- [项目入口与当前运行说明](../../README.md)。
- [配置插件架构设计](../designs/config-plugin-architecture.md)。
- [全部旧账本逐条对账](history/legacy-ledger/README.md)：38 条旧记录保留原文、字段和状态，关联实际 archive 目录；过去的验证结果不表示本次已重跑。

当前持久知识维护在 docs/specs，历史过程保留在归档 Plan。应用派生索引，agent 不再写 specs.json 或补条目配额。原 JSON 不改写不删除；冲突、后续编辑与回滚边界见迁移报告。
