# v3.0 实现状态与边界

## 已实现并测试
- v2 CLI 工作区生命周期保留。
- 初始化时生成静态扫描和确定性 inventory。
- inventory 文件列表、文本行数、Markdown 本地引用及断链识别。
- architecture / data_model / evidence 等产物提交入口和 Schema 草案。
- 报告纳入架构、数据、集成、运行验证和证据章节（缺失时明确标记未提交）。
- Viewer 项目 ID/源码路径边界校验、响应安全头、常见动态文本 HTML 转义。
- 单元/端到端测试。

## 仍需后续迭代
- 当前 Viewer 仍是 v2 风格页面，尚未完整呈现 v3 新增实体、架构、CRUD、时序和运行轨迹图。
- `integrations` 与 `runtime_eval` 目前提供 Agent 产物提交接口，尚无通用 MCP/API 自动发现器或 Agent 运行时驱动器。
- JSON Schema 校验器仍是项目内轻量子集，不应宣称完整支持 JSON Schema Draft 2020-12。
- 外部社区研究需要 Agent/联网研究能力；CLI 不负责抓取 GitHub 指标。
- 真实 Skill 执行隔离由外部沙箱提供；CLI 不提供 Docker/容器沙箱。
- Viewer 的安全仍需持续审计；不应将其暴露到公网或用于不可信多租户环境。
- 目录结构和命名质量属于语义判断，静态 inventory 只提供证据底座，不自动给出专业结论。

以上边界必须在产品说明和报告中保留，避免把规划能力误认为已经实现。
