# 阶段 4-5 手册：示例实证跑测与生态冲突

## 一、示例实证跑测 (`04_examples_eval.json`)
设计 3 类典型场景，对比 **Baseline（无 Skill）** 与 **Target（有 Skill）**：
1. `happy_path`：标准任务，对比质量、轮次与 Token 效率。
2. `ambiguous_input`：模糊/懒人输入，测 Skill 能否主动反问或补全专业维度。
3. `edge_failure`：缺漏数据或工具报错，测防呆与降级表现。
*重点*：在 `delta_analysis` 中明确记录过程价值差异，避免仅因最终结果一致就误判 Skill 无用。

## 二、同领域生态冲突检测 (`05_ecosystem.json`)
先运行 `python scripts/cli.py list --domain <domain>` 获取工作区同领域 Skill，排查：
- `trigger_overlap`：触发描述高度重合，易误触发或选错。
- `scope_overlap`：功能边界重叠，建议合并或拆分。
- `rule_contention`：全局输出格式或目录规范互斥。
