# Skill Analyzer v3.1

面向 AI Agent Skill 的逆向解析、工程审查、数据追踪、生态研究与实证验证系统。

核心目标：回答三个问题——**能不能用、安不安全、值不值得改**。每条重要结论必须关联证据 ID；没有证据就标未知。

## 核心文档

- [分析方法论](references/methodology.md)：分析视角、证据规则、实测验证和报告规范。
- [产品与工程规范](docs/V3_SPECIFICATION.md)：产品定位、核心对象、流水线、工作区、安全与交付标准。
- [架构说明](docs/ARCHITECTURE.md)
- [图形表达规范与示例](docs/DIAGRAMS.md)
- [使用说明](docs/USAGE.md)
- [变更记录](CHANGELOG.md)
- [实现状态与边界](docs/IMPLEMENTATION_STATUS.md)

## 快速开始

```bash
python scripts/cli.py init ./my-skill --level standard
python scripts/cli.py status <project_id>
python scripts/cli.py inventory <project_id>
python scripts/cli.py report <project_id>
python scripts/cli.py viewer
```

Python 3.10+，核心 CLI 使用 Python 标准库。语义分析由兼容 Agent 按 `SKILL.md` 和 references 执行；结构化草稿经 CLI 补齐公共字段、校验 Schema、校验证据引用后提交。

## 质量门禁

- **证据链**：机制、架构、数据模型、审查、实测与集成产物引用的 `evidence_ids` 必须已存在于已提交的 evidence 索引。
- **阶段依赖**：`evidence → mechanism → architecture/data_model/integrations → review → examples_eval/ecosystem → runtime_eval`；跳步提交会被拒绝。
- **运行时声明**：`runtime_verified` 必须绑定 `kind=runtime` 证据、运行记录和环境；模拟执行只能标 `simulated`。
- **报告完整性**：`quick/standard/deep` 各有必需产物清单；未完成阶段必须 `skip --reason`，否则 `report` 拒绝生成（`--draft` 可生成带警告草稿）。
- **空问题清单**：报告会同时展示审查覆盖与未验证维度；`P0=0` 不代表“审查通过”。

## 安全边界

默认静态只读分析。不要在宿主环境直接运行不可信 Skill 的脚本。真实运行必须在单独配置的临时隔离环境中进行，并显式启用。CLI 本身不提供容器沙箱。

## Schema 校验范围

内置校验器是零依赖的 **draft-07 子集**，只实现 `type`、`required`、`properties`、`items`、`enum`、`minItems`、`minimum`、`maximum`。它不宣称完整支持 JSON Schema Draft 2020-12；需要完整校验时请使用成熟校验器。
