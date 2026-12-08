# Changelog

## 3.1.2
- Viewer 模型页新增实体关系图（SVG，自动布局、关系方向/类型）与 CRUD 矩阵（流程节点 × 实体 × C/R/U/D）。
- Viewer 实测页改为运行用例时间线：通过/失败状态、命令、结果、耗时、Token、工具调用、run record 与证据。
- 报告页新增 `.md` 下载；标签页支持左右方向键/Home/End 切换；源码抽屉增加焦点恢复。
- README 增加 Viewer 总览截图；移动端表格/ER 图支持横向滚动并给出提示。

## 3.1.1
- Viewer 重做为产品级白盒工作台：深墨项目导航 + 浅色/深色双主题、总览 bento、机制/模型/审查/证据/实测/报告分栏、源码检查抽屉。
- Viewer 拆分为 `scripts/viewer/index.html` + `app.css` + `app.js` + `favicon.svg`；CSP 只允许 `'self'`，移除内联脚本、内联样式和内联事件处理器。
- Viewer 新增：项目搜索与领域筛选、审查 Issue 严重度过滤/搜索、证据 kind 过滤/搜索、证据 ID 跳转、报告 Markdown 渲染与下载、源码 Diff、运行状态与示例对比条形图。
- Viewer 模型页新增实体关系图（SVG）与 CRUD 矩阵；实测页改为运行时间线（通过/失败、命令、耗时、Token、工具调用、证据）。
- `cli.py viewer` 默认自动打开浏览器；新增 `--no-open` 只启动服务。
- Viewer API 增加工作区路径与快照完整性检查（`snapshot_intact`）；源码抽屉按行号定位并高亮。
- 文档补充 Viewer 位置与启动方式，明确它没有被删除，而是随 `scripts/` 一起安装。

## 3.1.0
- 证据链强制：机制、架构、数据模型、审查、实测、集成与生态产物必须引用已提交的 `evidence_ids`；引用不存在即拒绝提交。
- 运行时验证防伪造：新增 `runtime_eval` Schema；`runtime_verified` 必须绑定 `kind=runtime` 证据、运行记录和环境，模拟执行只能标 `simulated`。
- 阶段依赖与报告门禁：`evidence → mechanism → architecture/data_model/integrations → review → examples_eval/ecosystem → runtime_eval`；`report` 按 quick/standard/deep 必需产物清单校验，支持 `--draft`。
- 审查覆盖：`review` 新增 `coverage` 与逐 Issue `evidence_ids`；报告展示未验证维度，明确“空问题清单不等于无问题”。
- 导入卫生：本地导入排除 `.git`、`node_modules`、缓存与虚拟环境；ZIP 增加文件数/单文件/总大小限制并拒绝符号链接。
- 兼容 Windows：草稿 JSON 使用 `utf-8-sig` 读取，修复 PowerShell BOM 导致的提交失败。
- 安装包修复：方法论迁入 `references/`，Viewer 迁入 `scripts/viewer/`，安装后不再缺失核心文件。
- 静态扫描：支持 ZIP 顶层目录的 SKILL.md 定位、块标量 frontmatter、读取失败记录与文件角色标注。
- 统一 Schema 为 draft-07 子集并补充 integrations/runtime_eval Schema；state/workspace/产物版本统一到 3.x。
- 修复 `verify` 产物文件名不一致（06 → 11），Viewer 可展示回归结果。

## 3.0.0
- 将产品定位升级为 Skill 逆向解析与智能分析系统。
- 新增完整分析方法论与 v3 产品/工程规范。
- 新增数据模型、集成分析、运行评估、证据管理指南。
- 新增确定性文件/引用 inventory 产物与 CLI 命令。
- 新增 architecture、data_model、evidence Schema 草案。
- Viewer 增加项目路径边界校验、响应安全头；动态 HTML 安全渲染仍需前端逐处审计。
- 保留 v2 工作区/CLI 生命周期，作为兼容基础；v3 的完整分析能力仍由 Agent 按方法论生成结构化产物。
