# 阶段 6 手册：安全优化与回归验证

1. **先方案，后门禁**：基于已确认的 P0/P1 问题向用户提出精简、可验证的优化方案，明确修改范围与潜在风险。
2. **严格隔离修改**：用户确认后运行 `cli.py approve <project_id>`，仅在生成的 `source/working-copy/` 中修改，绝不触碰 `original/` 与 `snapshot/`。
3. **生成补丁与回归**：修改完成后依次执行 `cli.py diff <project_id>` 和 `cli.py verify <project_id>`，确认无新增死链、无新增安全预警且 Token 未异常膨胀。
