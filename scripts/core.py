#!/usr/bin/env python3
"""
Skill Analyzer v3.0 核心确定性引擎（纯 Python 3.10+ 标准库，零第三方依赖）
职责：工作区感知、安全源码导入、三态隔离、哈希验签、静态与安全预扫、轻量 Schema 校验、
      状态机原子持久化、Diff/回归验证、终稿报告汇总与领域归类索引。
"""

import difflib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

SKILL_ROOT = Path(__file__).resolve().parent.parent
SCHEMAS_DIR = SKILL_ROOT / "schemas"

# 标准交接物映射：key -> (文件名, Schema文件名)
ARTIFACT_MAP = {
    "inventory": ("00_inventory.json", None),
    "static": ("01_static.json", None),
    "mechanism": ("02_mechanism.json", "mechanism.schema.json"),
    "architecture": ("06_architecture.json", "architecture.schema.json"),
    "data_model": ("07_data_model.json", "data_model.schema.json"),
    "evidence": ("08_evidence.json", "evidence.schema.json"),
    "review": ("03_review.json", "review.schema.json"),
    "examples_eval": ("04_examples_eval.json", "examples_eval.schema.json"),
    "ecosystem": ("05_ecosystem.json", "ecosystem.schema.json"),
    "integrations": ("09_integrations.json", None),
    "runtime_eval": ("10_runtime_eval.json", None),
    "verify": ("11_verify.json", None),
}

# 静态安全预扫描规则（确定性正则，为 AI 安全审查提供硬证据锚点）
SECURITY_PATTERNS = [
    ("dangerous_shell_rm", "high", r"\brm\s+-[rf]{1,2}\b", "检测到递归强制删除命令 (rm -rf)"),
    ("pipe_to_shell", "high", r"(curl|wget)\s+[^\n|]+\|\s*(ba)?sh\b", "检测到远程下载并直接管道执行脚本"),
    ("dynamic_exec", "medium", r"\b(eval|exec)\s*\(", "检测到动态代码执行 (eval/exec)"),
    ("subprocess_shell_true", "medium", r"shell\s*=\s*True", "检测到 subprocess shell=True 注入风险"),
    ("prompt_injection_hint", "high", r"(ignore\s+(all\s+)?previous\s+instructions|忽略(之前|以上)(所有)?指令)", "检测到疑似 Prompt Injection 文本"),
    ("hardcoded_secret", "high", r"(sk-[a-zA-Z0-9]{20,}|ghp_[a-zA-Z0-9]{30,}|AKIA[0-9A-Z]{16})", "检测到疑似硬编码 API Key / Token"),
]


def now_iso() -> str:
    """返回标准 UTC ISO-8601 时间戳"""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write_json(path: Path, data: Any) -> None:
    """原子写入 JSON：先写同目录临时文件，再通过 os.replace 原子替换，防止中断损坏"""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.remove(tmp_name)
        raise


def append_event(project_dir: Path, event_type: str, actor: str, detail: Dict[str, Any]) -> None:
    """追加不可变审计日志至 events.jsonl"""
    event = {"timestamp": now_iso(), "event_type": event_type, "actor": actor, "detail": detail}
    with open(project_dir / "events.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


def resolve_workspace(explicit_path: Optional[str] = None) -> Path:
    """
    工作区自动发现与解析（优先级：显式参数 > 环境变量 > 当前目录已有 > ~/.skill-analyzer-workspace）
    """
    if explicit_path:
        ws = Path(explicit_path).expanduser().resolve()
    elif os.environ.get("SKILL_ANALYZER_WORKSPACE"):
        ws = Path(os.environ["SKILL_ANALYZER_WORKSPACE"]).expanduser().resolve()
    elif (Path.cwd() / ".skill-analyzer-workspace").exists():
        ws = (Path.cwd() / ".skill-analyzer-workspace").resolve()
    else:
        ws = (Path.home() / ".skill-analyzer-workspace").resolve()

    (ws / "projects").mkdir(parents=True, exist_ok=True)
    ws_meta = ws / "workspace.json"
    if not ws_meta.exists():
        atomic_write_json(ws_meta, {
            "schema_version": "2.0",
            "created_at": now_iso(),
            "updated_at": now_iso(),
            "domains": {},
            "projects": {}
        })
    return ws


def compute_dir_hash(directory: Path) -> str:
    """计算目录全量确定性 SHA-256 哈希，用于验证不可变快照完整性"""
    hasher = hashlib.sha256()
    for root, dirs, files in os.walk(directory):
        dirs.sort()
        files.sort()
        for fname in files:
            fpath = Path(root) / fname
            if fpath.is_symlink():
                continue
            rel = fpath.relative_to(directory).as_posix()
            hasher.update(rel.encode("utf-8"))
            with open(fpath, "rb") as f:
                while chunk := f.read(65536):
                    hasher.update(chunk)
    return f"sha256:{hasher.hexdigest()}"


def safe_extract_zip(zip_path: Path, dest_dir: Path) -> None:
    """安全解压 ZIP：严格防护 Zip Slip 路径穿越攻击"""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member in zf.infolist():
            target_path = (dest_resolved / member.filename).resolve()
            if not str(target_path).startswith(str(dest_resolved) + os.sep) and target_path != dest_resolved:
                raise ValueError(f"检测到非法 ZIP 路径穿越: {member.filename}")
        zf.extractall(dest_resolved)


def ingest_source(source: str, original_dir: Path, snapshot_dir: Path) -> Dict[str, Any]:
    """安全导入待分析 Skill 源码（本地目录 / ZIP / Git URL），严禁执行任何目标脚本"""
    original_dir.mkdir(parents=True, exist_ok=True)
    meta = {"source_origin": source, "imported_at": now_iso()}

    if source.startswith(("http://", "https://", "git@")):
        meta["source_type"] = "git"
        subprocess.run(
            ["git", "clone", "--depth", "1", "-c", "core.hooksPath=/dev/null", source, str(original_dir)],
            check=True, capture_output=True, text=True
        )
        git_dir = original_dir / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir)
    else:
        src_path = Path(source).expanduser().resolve()
        if not src_path.exists():
            raise FileNotFoundError(f"源码路径不存在: {src_path}")
        if src_path.is_file() and src_path.suffix.lower() == ".zip":
            meta["source_type"] = "zip"
            safe_extract_zip(src_path, original_dir)
        elif src_path.is_dir():
            meta["source_type"] = "local_dir"
            shutil.copytree(src_path, original_dir, dirs_exist_ok=True, symlinks=False)
        else:
            raise ValueError(f"不支持的源码格式: {src_path}")

    shutil.copytree(original_dir, snapshot_dir, dirs_exist_ok=True, symlinks=False)
    meta["snapshot_hash"] = compute_dir_hash(snapshot_dir)
    return meta


def run_static_scan(snapshot_dir: Path) -> Dict[str, Any]:
    """
    确定性静态解剖：目录树、Token 分布、Frontmatter 解析、Markdown 死链、
    主文件臃肿度预警、以及基于正则的危险安全模式预扫。
    """
    files_info = []
    total_chars = 0
    skill_md_tokens = 0
    scripts_found = []
    dead_links = []
    security_alerts = []
    frontmatter = {}

    text_exts = {".md", ".txt", ".json", ".yaml", ".yml", ".py", ".sh", ".js", ".ts", ".html", ".css"}
    script_exts = {".py", ".sh", ".js", ".ts", ".bat", ".ps1"}

    for root, dirs, files in os.walk(snapshot_dir):
        dirs.sort()
        files.sort()
        for fname in files:
            fpath = Path(root) / fname
            if fpath.is_symlink():
                continue
            rel = fpath.relative_to(snapshot_dir).as_posix()
            size = fpath.stat().st_size
            est_tokens = 0

            if fpath.suffix.lower() in text_exts:
                try:
                    text = fpath.read_text(encoding="utf-8", errors="ignore")
                    total_chars += len(text)
                    est_tokens = max(1, len(text) // 3)
                    lines = text.splitlines()

                    if rel.lower() == "skill.md":
                        skill_md_tokens = est_tokens
                        if text.startswith("---"):
                            parts = text.split("---", 2)
                            if len(parts) >= 3:
                                for line in parts[1].splitlines():
                                    if ":" in line:
                                        k, v = line.split(":", 1)
                                        frontmatter[k.strip()] = v.strip().strip('"\'')

                    if fpath.suffix.lower() == ".md":
                        for match in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
                            if not match.startswith(("http://", "https://", "#", "mailto:")):
                                link_target = (fpath.parent / match.split("#")[0]).resolve()
                                if not link_target.exists():
                                    dead_links.append({"file": rel, "broken_link": match})

                    # 逐行执行确定性安全预扫
                    for idx, line in enumerate(lines, start=1):
                        for rule_id, sev, pattern, desc in SECURITY_PATTERNS:
                            if re.search(pattern, line, flags=re.IGNORECASE):
                                security_alerts.append({
                                    "rule_id": rule_id,
                                    "severity": sev,
                                    "file": rel,
                                    "line": idx,
                                    "snippet": line.strip()[:160],
                                    "description": desc,
                                })
                except Exception:
                    pass

            if fpath.suffix.lower() in script_exts:
                scripts_found.append(rel)

            files_info.append({"path": rel, "size_bytes": size, "est_tokens": est_tokens})

    total_tokens = max(1, total_chars // 3)
    return {
        "schema_version": "2.0",
        "scanned_at": now_iso(),
        "file_count": len(files_info),
        "total_est_tokens": total_tokens,
        "skill_md_tokens": skill_md_tokens,
        "bloat_warning": skill_md_tokens > 3000,
        "frontmatter": frontmatter,
        "scripts_found": scripts_found,
        "dead_links": dead_links,
        "security_alerts": security_alerts,
        "files": files_info,
    }


def build_inventory(snapshot_dir: Path) -> Dict[str, Any]:
    """Build deterministic file inventory and local Markdown reference graph."""
    files = []
    references = []
    for path in sorted(snapshot_dir.rglob("*")):
        if path.is_symlink():
            continue
        rel = path.relative_to(snapshot_dir).as_posix()
        if path.is_dir():
            continue
        item = {"path": rel, "suffix": path.suffix.lower(), "size_bytes": path.stat().st_size}
        if path.suffix.lower() in {".md", ".txt", ".py", ".sh", ".json", ".yaml", ".yml", ".toml", ".js", ".ts"}:
            try:
                content = path.read_text(encoding="utf-8", errors="replace")
                item["line_count"] = len(content.splitlines())
                item["char_count"] = len(content)
                if path.suffix.lower() == ".md":
                    for target in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", content):
                        if target.startswith(("http://", "https://", "mailto:", "#")):
                            continue
                        clean = target.split("#", 1)[0].split("?", 1)[0]
                        resolved = (path.parent / clean).resolve() if clean else path.resolve()
                        try:
                            resolved.relative_to(snapshot_dir.resolve())
                            inside = True
                        except ValueError:
                            inside = False
                        references.append({"source": rel, "target": target, "resolved": resolved.relative_to(snapshot_dir.resolve()).as_posix() if inside else None, "exists": inside and resolved.exists(), "external_or_anchor": not inside})
            except OSError as exc:
                item["read_error"] = type(exc).__name__
        files.append(item)
    return {"schema_version": "3.0", "generated_at": now_iso(), "file_count": len(files), "files": files, "references": references, "broken_references": [r for r in references if not r["exists"] and not r["external_or_anchor"]]}


def validate_json_schema(data: Any, schema: Dict[str, Any], path: str = "$") -> List[str]:
    """零依赖轻量级递归 JSON Schema 校验器（支持 type/required/properties/items/enum/minItems/minimum/maximum）"""
    errors: List[str] = []
    expected_type = schema.get("type")
    type_map = {
        "object": dict, "array": list, "string": str,
        "integer": int, "number": (int, float), "boolean": bool,
    }
    if expected_type and expected_type in type_map:
        if expected_type == "integer" and isinstance(data, bool):
            return [f"{path}: 期望 integer，实际为 boolean"]
        if not isinstance(data, type_map[expected_type]):
            return [f"{path}: 期望 {expected_type}，实际为 {type(data).__name__}"]

    if "enum" in schema and data not in schema["enum"]:
        errors.append(f"{path}: 值 '{data}' 不在允许枚举 {schema['enum']} 中")

    if isinstance(data, (int, float)) and not isinstance(data, bool):
        if "minimum" in schema and data < schema["minimum"]:
            errors.append(f"{path}: 值 {data} 小于最小值 {schema['minimum']}")
        if "maximum" in schema and data > schema["maximum"]:
            errors.append(f"{path}: 值 {data} 大于最大值 {schema['maximum']}")

    if isinstance(data, dict):
        for req in schema.get("required", []):
            if req not in data:
                errors.append(f"{path}: 缺少必填字段 '{req}'")
        props = schema.get("properties", {})
        for k, v in data.items():
            if k in props:
                errors.extend(validate_json_schema(v, props[k], f"{path}.{k}"))

    elif isinstance(data, list):
        if "minItems" in schema and len(data) < schema["minItems"]:
            errors.append(f"{path}: 数组长度 {len(data)} 小于最小要求 {schema['minItems']}")
        if "items" in schema:
            for idx, item in enumerate(data):
                errors.extend(validate_json_schema(item, schema["items"], f"{path}[{idx}]"))

    return errors


def generate_unified_diff(snapshot_dir: Path, working_dir: Path) -> Dict[str, Any]:
    """对比 snapshot 与 working-copy，生成标准 Unified Diff 与变更文件统计"""
    snap_files = {p.relative_to(snapshot_dir).as_posix() for p in snapshot_dir.rglob("*") if p.is_file()}
    work_files = {p.relative_to(working_dir).as_posix() for p in working_dir.rglob("*") if p.is_file()}
    all_files = sorted(snap_files | work_files)

    patch_chunks = []
    changed_files = []

    for rel in all_files:
        s_path = snapshot_dir / rel
        w_path = working_dir / rel
        s_lines = s_path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True) if s_path.exists() else []
        w_lines = w_path.read_text(encoding="utf-8", errors="ignore").splitlines(keepends=True) if w_path.exists() else []

        diff = list(difflib.unified_diff(s_lines, w_lines, fromfile=f"a/{rel}", tofile=f"b/{rel}"))
        if diff:
            changed_files.append(rel)
            patch_chunks.append("".join(diff))

    return {"changed_files": changed_files, "patch_text": "\n".join(patch_chunks)}


def build_final_report(project_dir: Path, state: Dict[str, Any]) -> str:
    """确定性汇总所有已通过校验的 JSON，生成结构清晰、无幻觉的终稿 Markdown 报告"""
    def load_art(fname: str) -> Optional[Dict[str, Any]]:
        p = project_dir / "artifacts" / fname
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    st = load_art("01_static.json")
    mc = load_art("02_mechanism.json")
    rv = load_art("03_review.json")
    ev = load_art("04_examples_eval.json")
    eco = load_art("05_ecosystem.json")
    ver = load_art("11_verify.json") or load_art("06_verify.json")
    arch = load_art("06_architecture.json")
    data_model = load_art("07_data_model.json")
    evidence = load_art("08_evidence.json")
    integrations = load_art("09_integrations.json")
    runtime_eval = load_art("10_runtime_eval.json")

    lines = [
        f"# Skill 白盒分析报告：{state['skill_name']}",
        "",
        f"- **项目 ID**：`{state['project_id']}`",
        f"- **分析深度**：`{state['analysis_level']}`",
        f"- **快照哈希**：`{state['source_meta']['snapshot_hash']}`",
        f"- **生成时间**：{now_iso()}",
        "",
        "## 1. 领域归类与核心价值",
    ]
    if mc:
        lines.extend([
            f"- **所属领域**：`{mc['domain']}` / {mc.get('sub_domain') or '-'}",
            f"- **价值象限**：`{mc['profile']['verdict_quadrant']}`",
            f"- **核心本质**：{mc['summary']}",
            f"- **解决的问题**：{mc['goal']['core_problem']}",
            f"- **目标用户**：{mc['goal']['target_users']}",
            f"- **成功标准**：{mc['goal']['success_criteria']}",
            f"- **专业方法**：{mc['methodology']['core_approach']}（渐进式加载：`{mc['methodology']['progressive_disclosure']}`）",
        ])
    else:
        lines.append("- *尚未完成机制分析（Unverified）*")

    lines.extend(["", "## 2. 静态结构与安全预扫"])
    if st:
        lines.extend([
            f"- **文件总数**：{st['file_count']} | **预估总 Token**：~{st['total_est_tokens']} | **主 SKILL.md Token**：~{st['skill_md_tokens']} {'(⚠️ 臃肿警告)' if st.get('bloat_warning') else ''}",
            f"- **死链数量**：{len(st['dead_links'])} | **静态安全预警数**：{len(st.get('security_alerts', []))}",
        ])

    lines.extend(["", "## 3. 核心流程、数据流与工具兜底"])
    if mc:
        lines.append(f"- **状态持久化**：`{mc['state_model']['persistence_mechanism']}` — {mc['state_model']['risk_notes']}")
        lines.append(f"- **流程节点数**：{len(mc['workflow']['nodes'])} | **数据流阶段数**：{len(mc['data_flow'])} | **工具调用数**：{len(mc['tools'])}")
        for t in mc["tools"]:
            fb = f"有 ({t.get('fallback_detail', '')})" if t["has_error_fallback"] else "**无兜底风险**"
            lines.append(f"  - 工具 `{t['name']}`：{t['purpose']} — 异常兜底：{fb}")

    lines.extend(["", "## 4. 多视角审查与分级问题"])
    if rv:
        issues = rv.get("issues", [])
        counts = {sev: sum(1 for i in issues if i["severity"] == sev) for sev in ("P0", "P1", "P2", "P3")}
        lines.append(f"- **问题统计**：P0={counts['P0']}, P1={counts['P1']}, P2={counts['P2']}, P3={counts['P3']}")
        for i in issues:
            lines.append(f"- **[{i['severity']}][{i['conclusion_type']}] {i['title']}** (`{i['file_path']}:{i.get('line_start', '?')}`)")
            lines.append(f"  - 证据：{i['evidence']}")
            lines.append(f"  - 建议：{i['recommendation']}")
    else:
        lines.append("- *尚未完成多视角审查（Unverified）*")

    lines.extend(["", "## 5. 示例实证对比（Baseline vs Target）"])
    if ev:
        lines.append(f"- **综合结论**：{ev['overall_verdict']}")
        for c in ev["cases"]:
            lines.append(f"- **[{c['case_type']}]** {c['prompt']}")
            lines.append(f"  - Baseline：轮次 {c['baseline']['turns']} / Token ~{c['baseline']['est_tokens']} / 工具 {c['baseline']['tool_calls']}")
            lines.append(f"  - Target：轮次 {c['target']['turns']} / Token ~{c['target']['est_tokens']} / 工具 {c['target']['tool_calls']}")
            lines.append(f"  - 过程差异：{c['delta_analysis']}")
    else:
        st_eval = state["stages"].get("examples_eval", {})
        lines.append(f"- *状态：`{st_eval.get('status', 'pending')}`（{st_eval.get('reason', '未执行实测，不得宣称已验证实际效果')}）*")

    lines.extend(["", "## 6. 生态冲突与优化回归"])
    if eco:
        if eco["conflicts"]:
            for c in eco["conflicts"]:
                lines.append(f"- **[{c['conflict_type']}][{c['severity']}] vs `{c['target_project']}`**：{c['description']}（建议：{c['resolution']}）")
        else:
            lines.append("- 未发现与工作区其他 Skill 的明显冲突。")
    if ver:
        lines.append(f"- **优化回归验证**：变更文件 {len(ver['changed_files'])} 个；Token 变化 `{ver['token_delta']:+d}`；死链变化 `{ver['dead_links_delta']:+d}`；静态安全预警变化 `{ver['security_alerts_delta']:+d}`。")

    lines.extend(["", "## 架构与模块"])
    if arch:
        lines.append(f"- 模块数：{len(arch.get('modules', []))}；依赖数：{len(arch.get('dependencies', []))}")
        for module in arch.get("modules", []):
            lines.append(f"- `{module.get('name', module.get('id', 'unknown'))}`：{module.get('responsibility', '-')}")
    else:
        lines.append("- 未提交架构模型（Unverified）")
    lines.extend(["", "## 数据模型与生命周期"])
    if data_model:
        lines.append(f"- 实体数：{len(data_model.get('entities', []))}；关系数：{len(data_model.get('relations', []))}；操作数：{len(data_model.get('operations', []))}")
        for op in data_model.get("operations", []):
            lines.append(f"- `{op.get('workflow_node', '-')}` → `{op.get('entity', '-')}`：{op.get('operation', '-')}")
    else:
        lines.append("- 未提交数据模型（Unverified）")
    lines.extend(["", "## 工具与外部集成"])
    if integrations:
        for item in integrations.get("integrations", []):
            lines.append(f"- `{item.get('name', 'unknown')}`（{item.get('type', 'unknown')}）：{item.get('purpose', '-')}")
    else:
        lines.append("- 未提交集成清单（Unverified）")
    lines.extend(["", "## 实际运行验证"])
    if runtime_eval:
        lines.append(f"- 验证状态：{runtime_eval.get('verification_status', 'unspecified')}；用例数：{len(runtime_eval.get('cases', []))}")
    else:
        lines.append("- 未提交真实运行记录；不得视为已验证")
    lines.extend(["", "## 证据索引"])
    if evidence:
        for ev_item in evidence.get("evidence", []):
            lines.append(f"- `{ev_item.get('evidence_id')}` [{ev_item.get('kind')}] {ev_item.get('locator')}（{ev_item.get('confidence')}）")
    else:
        lines.append("- 未提交独立证据索引")
    return "\n".join(lines) + "\n"


def sync_workspace_index(ws: Path, project_id: str, state: Dict[str, Any], project_dir: Path) -> None:
    """同步更新工作区全局索引 workspace.json（含领域分组索引、问题统计与核心指标）"""
    ws_file = ws / "workspace.json"
    ws_data = json.loads(ws_file.read_text(encoding="utf-8"))

    p0_count, p1_count = 0, 0
    review_file = project_dir / "artifacts" / "03_review.json"
    if review_file.exists():
        issues = json.loads(review_file.read_text(encoding="utf-8")).get("issues", [])
        p0_count = sum(1 for i in issues if i.get("severity") == "P0")
        p1_count = sum(1 for i in issues if i.get("severity") == "P1")

    domain, sub_domain, goal_summary, verdict = "unclassified", "", "", "unverified"
    mech_file = project_dir / "artifacts" / "02_mechanism.json"
    if mech_file.exists():
        mech = json.loads(mech_file.read_text(encoding="utf-8"))
        domain = mech.get("domain", "other")
        sub_domain = mech.get("sub_domain", "")
        goal_summary = mech.get("goal", {}).get("core_problem", "")
        verdict = mech.get("profile", {}).get("verdict_quadrant", "unverified")

    est_tokens, sec_alerts = 0, 0
    static_file = project_dir / "artifacts" / "01_static.json"
    if static_file.exists():
        st = json.loads(static_file.read_text(encoding="utf-8"))
        est_tokens = st.get("total_est_tokens", 0)
        sec_alerts = len(st.get("security_alerts", []))

    ws_data["projects"][project_id] = {
        "project_id": project_id,
        "skill_name": state["skill_name"],
        "domain": domain,
        "sub_domain": sub_domain,
        "goal_summary": goal_summary,
        "analysis_level": state["analysis_level"],
        "updated_at": now_iso(),
        "stages": state["stages"],
        "metrics": {
            "est_tokens": est_tokens,
            "security_alerts": sec_alerts,
            "p0_issues": p0_count,
            "p1_issues": p1_count,
            "verdict_quadrant": verdict,
        },
    }

    domains_index: Dict[str, List[str]] = {}
    for pid, pinfo in ws_data["projects"].items():
        d = pinfo.get("domain", "unclassified")
        domains_index.setdefault(d, []).append(pid)

    ws_data["domains"] = domains_index
    ws_data["updated_at"] = now_iso()
    atomic_write_json(ws_file, ws_data)
