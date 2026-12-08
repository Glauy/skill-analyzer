# Skill Analyzer v3.0

面向 AI Agent Skill 的逆向解析、工程审查、数据追踪、生态研究与实证验证系统。

## 核心文档

- [分析方法论](docs/ANALYSIS_METHODOLOGY.md)：八个分析视角、证据规则、实测验证和报告规范。
- [产品与工程规范](docs/V3_SPECIFICATION.md)：产品定位、核心对象、流水线、工作区、安全与交付标准。
- [架构说明](docs/ARCHITECTURE.md)
- [图形表达规范与示例](docs/DIAGRAMS.md)
- [使用说明](docs/USAGE.md)
- [变更记录](CHANGELOG.md)

## 快速开始

```bash
python scripts/cli.py init ./my-skill --level standard
python scripts/cli.py status <project_id>
python scripts/cli.py inventory <project_id>
python scripts/cli.py report <project_id>
python scripts/cli.py viewer
```

Python 3.10+，核心 CLI 使用 Python 标准库。语义分析由兼容 Agent 按 `SKILL.md` 和 references 执行，结构化草稿经 CLI Schema 校验后提交。

## 安全边界

默认静态只读分析。不要在宿主环境直接运行不可信 Skill 的脚本。真实运行必须在单独配置的临时隔离环境中进行。CLI 本身不提供容器沙箱或完整 JSON Schema 标准实现。
