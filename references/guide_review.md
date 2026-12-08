# 阶段 5 手册：多视角审查与分维度评价 (`03_review.json`)

1. **多视角独立审查**：根据 Skill 复杂度动态启用安全、流程、数据、成本、对抗视角；不同视角存在分歧时保留证据冲突，不做简单投票。
2. **结合静态预扫**：必须核查 `01_static.json` 中的 `security_alerts` 与 `dead_links`，确认是真漏洞还是误报。
3. **结论类型与严重度解耦**：
   - `confirmed_issue`：有明确源码/运行证据。
   - `high_risk`：高概率风险但尚未实测复现。
   - `hypothesis`：合理推测，待验证。
   - `suggestion`：优化建议，不虚增 Bug 数。
4. **分维度评分 (`dimension_scores`)**：按维度给出 `pass/partial/fail/unverified/not_applicable` 与 0-5 分及理由；未测试维度必须标 `unverified` 和 `0`，严禁默认及格。
5. **逐 Issue 证据**：每条 Issue 必须带 `evidence_ids`，指向已提交的证据；`evidence` 字段只写最小摘要，不能替代 ID。
6. **审查覆盖 (`coverage`)**：必须填写 `files_reviewed`（至少 1 个）、`limitations`，可选 `not_reviewed`。空 `issues` 不等于无问题；报告会同时展示未验证维度与覆盖范围。
