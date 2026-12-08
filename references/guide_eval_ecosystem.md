# 阶段 6 手册：示例实证跑测与生态冲突

## 一、示例实证跑测 (`04_examples_eval.json`)
先声明 `evaluation_mode`：
- `simulated`：设计/模拟对比，不是真实运行；报告会明确标注。
- `executed`：真实执行，每个 case 必须有 `evidence_ids`，且至少一条 `kind=runtime` 证据；否则提交被拒绝。

设计 3 类典型场景，对比 **Baseline（无 Skill）** 与 **Target（有 Skill）**：
1. `happy_path`：标准任务，对比质量、轮次与 Token 效率。
2. `ambiguous_input`：模糊/懒人输入，测 Skill 能否主动反问或补全专业维度。
3. `edge_failure`：缺漏数据或工具报错，测防呆与降级表现。
*重点*：在 `delta_analysis` 中明确记录过程价值差异，避免仅因最终结果一致就误判 Skill 无用；但没有测量数据的“过程价值”必须标 `unverified`，不能当作加分项。

## 二、同领域生态冲突检测 (`05_ecosystem.json`)
先运行 `python scripts/cli.py list --domain <domain>` 获取工作区同领域 Skill，排查：
- `trigger_overlap`：触发描述高度重合，易误触发或选错。
- `scope_overlap`：功能边界重叠，建议合并或拆分。
- `rule_contention`：全局输出格式或目录规范互斥。

`compared_projects` 为空时必须说明工作区没有可比较项目；冲突结论要引用 `evidence_ids`（通常是对方 SKILL.md 的源码证据）。注意本 Skill 与 `skill-foundry`（审计/标准化）和 `skill-research-lab`（对比研究）的边界，避免把可交接的工作重复分析。
