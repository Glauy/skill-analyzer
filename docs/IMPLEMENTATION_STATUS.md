# v3.1.2 实现状态与边界

## 已实现并测试
- 工作区生命周期：init / status / inventory / commit / skip / approve / diff / verify / report / list / viewer。
- 不可变快照与哈希校验；导入时排除 `.git`、`node_modules`、缓存与虚拟环境。
- ZIP 导入限制文件数、单文件大小、总解压大小，拒绝路径穿越与符号链接。
- 静态扫描：文件树、Token 估算、frontmatter（含块标量）、死链、安全预扫（带文件角色）、读取失败记录；支持 ZIP 顶层目录定位 `SKILL.md`。
- 结构化产物公共字段由 CLI 注入 `project_id` / `generated_at` / `analysis_scope`，草稿不能伪造项目绑定。
- 证据链：`evidence_ids` 必须存在于已提交的 `08_evidence.json`；Issue/证据 ID 去重；悬空引用拒绝提交。
- 阶段依赖：evidence → mechanism → architecture/data_model/integrations → review → examples_eval/ecosystem → runtime_eval；跳步提交拒绝。
- 运行时验证：新增 `runtime_eval` Schema；`runtime_verified` 必须绑定 `kind=runtime` 证据、运行记录和环境；`examples_eval` 区分 `simulated` / `executed`。
- 报告门禁：按 quick/standard/deep 检查必需产物；展示审查覆盖、未验证维度、证据 ID 与限制；`--draft` 生成带警告草稿。
- 兼容 Windows：草稿 JSON 使用 `utf-8-sig` 读取，PowerShell BOM 不再阻塞提交。
- 安装布局：方法论位于 `references/methodology.md`，Viewer 位于 `scripts/viewer/`（`index.html` / `app.css` / `app.js` / `favicon.svg`），均属于安装清单范围。
- Viewer 安全：CSP 只允许 `'self'` 资源，无内联脚本/样式/事件处理器；动态内容文本转义；源码读取做快照边界校验。
- 单元/端到端测试覆盖：生命周期、证据链、阶段顺序、runtime 伪造、BOM、报告门禁、VCS/依赖排除、嵌套根目录、Zip Slip/符号链接。

## 仍需后续迭代
- Viewer 已升级为工作台：项目导航、总览/机制/模型/审查/证据/实测/报告、源码检查抽屉、浅色/深色主题、响应式布局。
- 模型页已渲染实体关系图（SVG）与 CRUD 矩阵；实测页提供运行用例时间线。逐工具调用的完整运行轨迹仍需从 `runs/` 读取，尚未在 Viewer 中展开。
- `integrations` 与 `runtime_eval` 提供 Agent 产物提交接口，尚无通用 MCP/API 自动发现器或 Agent 运行时驱动器。
- JSON Schema 校验器仍是 draft-07 子集的零依赖实现，不宣称完整支持 Draft 2020-12；需要完整校验时使用成熟校验器。
- 外部社区研究需要 Agent/联网研究能力；CLI 不负责抓取 GitHub 指标。
- 真实 Skill 执行隔离由外部沙箱提供；CLI 不提供 Docker/容器沙箱。
- Viewer 的安全仍需持续审计；不应将其暴露到公网或用于不可信多租户环境。
- 目录结构、机制还原质量和问题定级仍属于语义判断，静态 inventory 只提供证据底座，不自动给出专业结论。

以上边界必须在产品说明和报告中保留，避免把规划能力误认为已经实现。
