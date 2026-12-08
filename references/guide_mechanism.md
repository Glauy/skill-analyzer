# 阶段 3 手册：领域归类与白盒机制还原 (`02_mechanism.json`)

提交前先确认 `evidence` 已落盘；顶层 `evidence_ids` 至少 1 条，用于支撑领域归类、核心目标和核心流程结论。

1. **领域归类 (`domain` & `sub_domain`)**：从 8 大标准主领域择一归类，并用 `sub_domain` 标注细分场景，作为工作区分类与同领域生态比对索引。
2. **核心目标 (`goal`) 与价值象限 (`verdict_quadrant`)**：
   - `high_value_core`：显著提升质量与效率。
   - `stability_moat`：最终结果与裸模型相近，但显著降低方差、减少轮次或补齐异常防呆。
   - `over_engineered`：Token 开销大却无实质增量。
   - `high_risk`：存在严重安全、注入或逻辑死循环风险。
3. **专业方法论 (`methodology`)**：提炼其核心专业方法、渐进式加载水平（`good/partial/none`）以及隐含的未验证假设。
4. **流程、数据流与状态 (`workflow` / `data_flow` / `state_model`)**：
   - 还原 `nodes`（明确标出 `tool_call` 与 `human_gate`）和 `edges`。
   - 逐阶段梳理 `inputs -> transformation -> outputs` 与污染/丢失风险。
   - 指出状态持久化方式；若复杂任务仅靠 `llm_memory_only`，必须在 `risk_notes` 标明遗忘风险。
5. **工具兜底与关键位置 (`tools` / `key_locations`)**：检查每个工具是否有错误降级策略；标注入口、核心规则与门禁的精确文件行号。
