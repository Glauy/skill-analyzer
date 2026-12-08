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
    "integrations": ("09_integrations.json", "integrations.schema.json"),
    "runtime_eval": ("10_runtime_eval.json", "runtime_eval.schema.json"),
    "verify": ("11_verify.json", None),
}

# 分析阶段依赖：提交某产物前，前置阶段必须 completed（approve 检查人工门禁）
DEPENDENCIES = {
    "mechanism": ["static", "evidence"],
    "architecture": ["mechanism"],
    "data_model": ["mechanism", "architecture"],
    "integrations": ["mechanism", "architecture"],
    "evidence": ["static"],
    "review": ["mechanism", "evidence"],
    "examples_eval": ["mechanism", "evidence"],
    "ecosystem": ["mechanism", "review"],
    "runtime_eval": ["mechanism", "evidence"],
    "verify": ["approve"],
}

# 分析深度的交付承诺：缺失阶段必须 completed 或带原因 skipped，否则 report 拒绝生成
REQUIRED_BY_LEVEL = {
    "quick": ["evidence", "mechanism", "review"],
    "standard": [
        "evidence", "mechanism", "architecture", "data_model",
        "integrations", "review", "examples_eval",
    ],
    "deep": [
        "evidence", "mechanism", "architecture", "data_model",
        "integrations", "review", "examples_eval", "runtime_eval", "ecosystem",
    ],
}

STATUS_DONE = {"completed", "skipped"}

# 本地导入时排除的依赖/版本库/缓存目录（避免把 .git、node_modules 复制进快照）
INGEST_IGNORE = shutil.ignore_patterns(
    ".git", ".hg", ".svn", "node_modules", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".venv", "venv", "env", ".tox",
    ".DS_Store", "Thumbs.db",
)

# ZIP 导入资源上限（防解压炸弹）
MAX_ZIP_FILES = 5000
MAX_ZIP_MEMBER_BYTES = 50 * 1024 * 1024
MAX_ZIP_TOTAL_BYTES = 500 * 1024 * 1024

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


def read_json(path: Path) -> Any:
    """读取 JSON；兼容 Windows PowerShell 生成的 UTF-8 BOM"""
    return json.loads(path.read_text(encoding="utf-8-sig"))


def enrich_artifact(data: Any, state: Dict[str, Any]) -> Dict[str, Any]:
    """为所有结构化产物补齐规范要求的公共字段，并强制绑定真实 project_id"""
    if not isinstance(data, dict):
        raise ValueError("产物必须是 JSON 对象")
    data["schema_version"] = str(data.get("schema_version") or "3.0")
    data["project_id"] = state["project_id"]
    data["generated_at"] = now_iso()
    data.setdefault("analysis_scope", state.get("analysis_level", "unknown"))
    return data


def collect_evidence_ids(node: Any, path: str = "$") -> List[tuple]:
    """递归收集产物中所有 evidence_ids 引用，返回 [(json_path, evidence_id)]"""
    refs: List[tuple] = []
    if isinstance(node, dict):
        for key, value in node.items():
            child = f"{path}.{key}"
            if key == "evidence_ids":
                if not isinstance(value, list):
                    refs.append((child, None))
                else:
                    for idx, item in enumerate(value):
                        refs.append((f"{child}[{idx}]", item))
            else:
                refs.extend(collect_evidence_ids(value, child))
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            refs.extend(collect_evidence_ids(item, f"{path}[{idx}]"))
    return refs


def load_evidence_registry(project_dir: Path) -> Optional[Dict[str, Dict[str, Any]]]:
    """读取已提交的证据索引；未提交时返回 None"""
    path = project_dir / "artifacts" / "08_evidence.json"
    if not path.exists():
        return None
    entries: Dict[str, Dict[str, Any]] = {}
    for ev in read_json(path).get("evidence", []):
        eid = ev.get("evidence_id")
        if eid in entries:
            raise ValueError(f"证据 ID 重复: {eid}")
        entries[eid] = ev
    return entries


def referenced_evidence_ids(project_dir: Path) -> set:
    """收集所有已提交产物（除 evidence 自身）引用到的证据 ID"""
    used = set()
    for key, (fname, _) in ARTIFACT_MAP.items():
        if key == "evidence":
            continue
        path = project_dir / "artifacts" / fname
        if not path.exists():
            continue
        try:
            used.update(eid for _, eid in collect_evidence_ids(read_json(path)) if isinstance(eid, str))
        except (OSError, json.JSONDecodeError):
            continue
    return used


def validate_evidence_refs(draft: Dict[str, Any], project_dir: Path) -> List[str]:
    """校验产物中的 evidence_ids 全部存在于已提交的证据索引"""
    refs = collect_evidence_ids(draft)
    if not refs:
        return []
    registry = load_evidence_registry(project_dir)
    if registry is None:
        return ["产物包含 evidence_ids，但尚未提交 evidence 产物（08_evidence.json）"]
    errors: List[str] = []
    for path, eid in refs:
        if not isinstance(eid, str) or not eid:
            errors.append(f"{path}: evidence_id 必须是非空字符串")
        elif eid not in registry:
            errors.append(f"{path}: 证据 ID '{eid}' 不存在于 08_evidence.json")
    return errors


def _case_runtime_errors(cases: List[Dict[str, Any]], project_dir: Path, label: str) -> List[str]:
    registry = load_evidence_registry(project_dir) or {}
    errors: List[str] = []
    for idx, case in enumerate(cases):
        ids = case.get("evidence_ids", [])
        kinds = {registry.get(eid, {}).get("kind") for eid in ids}
        if "runtime" not in kinds:
            errors.append(f"{label}[{idx}]: 缺少 kind=runtime 的证据，不能声称真实执行")
    return errors


def validate_execution_claims(draft: Dict[str, Any], project_dir: Path, artifact: str) -> List[str]:
    """运行时/实测声明与证据类型强绑定，防止把模拟执行标成真实运行"""
    errors: List[str] = []
    if artifact == "runtime_eval" and draft.get("verification_status") == "runtime_verified":
        if not str(draft.get("environment") or "").strip():
            errors.append("runtime_verified 必须填写 environment")
        if not draft.get("cases"):
            errors.append("runtime_verified 至少需要 1 条运行用例")
        errors.extend(_case_runtime_errors(draft.get("cases", []), project_dir, "cases"))
    if artifact == "examples_eval" and draft.get("evaluation_mode") == "executed":
        errors.extend(_case_runtime_errors(draft.get("cases", []), project_dir, "cases"))
    return errors


def check_prerequisites(state: Dict[str, Any], artifact: str) -> List[str]:
    """检查阶段依赖，禁止跳步提交"""
    errors: List[str] = []
    for dep in DEPENDENCIES.get(artifact, []):
        if dep == "approve":
            if not state.get("human_gates", {}).get("improvement_approved"):
                errors.append("需要先通过人工门禁 approve")
            continue
        status = state.get("stages", {}).get(dep, {}).get("status")
        if status != "completed":
            errors.append(f"前置阶段 '{dep}' 未完成（当前: {status or 'missing'}）")
    return errors


def required_stages(level: str) -> List[str]:
    return list(REQUIRED_BY_LEVEL.get(level, REQUIRED_BY_LEVEL["standard"]))


def missing_required_stages(state: Dict[str, Any]) -> List[str]:
    """返回未 completed 且未带原因 skipped 的必需阶段"""
    missing: List[str] = []
    for stage in required_stages(state.get("analysis_level", "standard")):
        info = state.get("stages", {}).get(stage, {})
        status = info.get("status")
        if status == "completed":
            continue
        if status == "skipped" and str(info.get("reason") or "").strip():
            continue
        missing.append(stage)
    return missing


def _dependency_satisfied(dep: str, state: Dict[str, Any]) -> bool:
    if dep == "approve":
        return bool(state.get("human_gates", {}).get("improvement_approved"))
    return state.get("stages", {}).get(dep, {}).get("status") == "completed"


def next_actionable_stage(state: Dict[str, Any]) -> str:
    """按依赖顺序给出下一个可执行的必需阶段；全部完成时返回 report"""
    for stage in required_stages(state.get("analysis_level", "standard")):
        info = state.get("stages", {}).get(stage, {})
        if info.get("status") in STATUS_DONE:
            continue
        if all(_dependency_satisfied(dep, state) for dep in DEPENDENCIES.get(stage, [])):
            return stage
    # 没有可执行阶段但仍有缺失时，不要把“阻塞”误报成可出报告
    missing = missing_required_stages(state)
    return f"blocked:{missing[0]}" if missing else "report"


def find_skill_root(snapshot_dir: Path) -> Path:
    """定位 SKILL.md 所在根目录；兼容 ZIP 包带一层顶层目录的情况"""
    if (snapshot_dir / "SKILL.md").is_file():
        return snapshot_dir
    direct_dirs = [p for p in snapshot_dir.iterdir() if p.is_dir() and not p.is_symlink()]
    if len(direct_dirs) == 1 and (direct_dirs[0] / "SKILL.md").is_file():
        return direct_dirs[0]
    for candidate in sorted(snapshot_dir.rglob("SKILL.md")):
        if candidate.is_file():
            return candidate.parent
    return snapshot_dir


def parse_frontmatter(text: str) -> Dict[str, str]:
    """最小 frontmatter 解析：支持单行 key: value 与 |/> 块标量，不假装完整 YAML"""
    if not text.startswith("---"):
        return {}
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}
    data: Dict[str, str] = {}
    key: Optional[str] = None
    block: List[str] = []
    for raw in parts[1].splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if key and block and (line.startswith(" ") or line.startswith("\t")):
            block.append(line.strip())
            continue
        if key and block:
            data[key] = "\n".join(block).strip()
            key, block = None, []
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k, v = k.strip(), v.strip()
        if v in ("|", ">"):
            key = k
            block = []
        else:
            data[k] = v.strip().strip('"\'')
    if key and block:
        data[key] = "\n".join(block).strip()
    return data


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
            "schema_version": "3.0",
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
    """安全解压 ZIP：防护 Zip Slip、符号链接与解压炸弹"""
    dest_resolved = dest_dir.resolve()
    with zipfile.ZipFile(zip_path, "r") as zf:
        members = zf.infolist()
        if len(members) > MAX_ZIP_FILES:
            raise ValueError(f"ZIP 文件数超限: {len(members)} > {MAX_ZIP_FILES}")
        total_bytes = 0
        for member in members:
            if member.is_dir():
                continue
            if member.file_size > MAX_ZIP_MEMBER_BYTES:
                raise ValueError(f"ZIP 单文件超过大小限制: {member.filename}")
            total_bytes += member.file_size
            if total_bytes > MAX_ZIP_TOTAL_BYTES:
                raise ValueError("ZIP 解压后总大小超过限制")
            # Unix external_attr 高 16 位为文件模式；0o120000 表示符号链接
            if (member.external_attr >> 16) & 0o170000 == 0o120000:
                raise ValueError(f"ZIP 包含符号链接，拒绝解压: {member.filename}")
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
            shutil.copytree(
                src_path, original_dir, dirs_exist_ok=True, symlinks=False,
                ignore=INGEST_IGNORE,
            )
        else:
            raise ValueError(f"不支持的源码格式: {src_path}")

    # 快照只复制已清洗的 original；再次应用 ignore 以兼容旧工作区
    shutil.copytree(
        original_dir, snapshot_dir, dirs_exist_ok=True, symlinks=False,
        ignore=INGEST_IGNORE,
    )
    meta["snapshot_hash"] = compute_dir_hash(snapshot_dir)
    return meta


def _file_role(rel: str) -> str:
    """为安全预警提供最小上下文：测试/文档/源码，降低误报排查成本"""
    parts = [p.lower() for p in rel.split("/")]
    name = parts[-1] if parts else ""
    if any(p in {"test", "tests", "__tests__", "fixtures"} for p in parts[:-1]) or name.startswith("test_"):
        return "test"
    if name == "skill.md":
        return "skill_entry"
    if any(p.lower() in {"docs", "doc", "examples"} for p in parts[:-1]) or name.endswith(".md"):
        return "docs"
    return "source"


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
    read_errors = []
    frontmatter = {}
    skill_root = find_skill_root(snapshot_dir)
    skill_md_path = (skill_root / "SKILL.md").resolve()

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

                    if fpath.resolve() == skill_md_path:
                        skill_md_tokens = est_tokens
                        frontmatter = parse_frontmatter(text)

                    if fpath.suffix.lower() == ".md":
                        for match in re.findall(r"!?\[[^\]]*\]\(([^)]+)\)", text):
                            if match.startswith(("http://", "https://", "#", "mailto:")):
                                continue
                            clean = match.split("#", 1)[0].split("?", 1)[0]
                            if not clean:
                                continue
                            link_target = (fpath.parent / clean).resolve()
                            if not link_target.exists():
                                dead_links.append({"file": rel, "broken_link": match})

                    # 逐行执行确定性安全预扫
                    role = _file_role(rel)
                    for idx, line in enumerate(lines, start=1):
                        for rule_id, sev, pattern, desc in SECURITY_PATTERNS:
                            if re.search(pattern, line, flags=re.IGNORECASE):
                                security_alerts.append({
                                    "rule_id": rule_id,
                                    "severity": sev,
                                    "file": rel,
                                    "file_role": role,
                                    "line": idx,
                                    "snippet": line.strip()[:160],
                                    "description": desc,
                                })
                except (OSError, UnicodeError) as exc:
                    read_errors.append({"file": rel, "error": type(exc).__name__})

            if fpath.suffix.lower() in script_exts:
                scripts_found.append(rel)

            files_info.append({"path": rel, "size_bytes": size, "est_tokens": est_tokens})

    total_tokens = max(1, total_chars // 3)
    return {
        "schema_version": "3.0",
        "generated_at": now_iso(),
        "scanned_at": now_iso(),
        "file_count": len(files_info),
        "total_est_tokens": total_tokens,
        "skill_md_tokens": skill_md_tokens,
        "bloat_warning": skill_md_tokens > 3000,
        "skill_root": skill_root.relative_to(snapshot_dir).as_posix() or ".",
        "frontmatter": frontmatter,
        "scripts_found": scripts_found,
        "dead_links": dead_links,
        "security_alerts": security_alerts,
        "read_errors": read_errors,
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
        return read_json(p) if p.exists() else None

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

    required = required_stages(state.get("analysis_level", "standard"))
    done = [s for s in required if state["stages"].get(s, {}).get("status") == "completed"]
    skipped = [s for s in required if state["stages"].get(s, {}).get("status") == "skipped"]
    missing = missing_required_stages(state)

    lines = [
        f"# Skill 白盒分析报告：{state['skill_name']}",
        "",
        f"- **项目 ID**：`{state['project_id']}`",
        f"- **分析深度**：`{state['analysis_level']}`",
        f"- **快照哈希**：`{state['source_meta']['snapshot_hash']}`",
        f"- **生成时间**：{now_iso()}",
        f"- **必需产物**：{', '.join(f'`{s}`' for s in required)}",
        f"- **覆盖状态**：completed={len(done)} / skipped={len(skipped)} / missing={len(missing)}",
        "",
    ]
    if missing:
        lines.extend([
            f"> ⚠️ **报告不完整**：以下必需阶段未完成或未记录跳过原因：{', '.join(missing)}。",
            "> 未完成部分不代表没有发现问题，不能据此判断 Skill 质量。",
            "",
        ])

    lines.extend(["## 1. 领域归类与核心价值"])
    if mc:
        lines.extend([
            f"- **所属领域**：`{mc.get('domain', 'unknown')}` / {mc.get('sub_domain') or '-'}",
            f"- **价值象限**：`{mc.get('profile', {}).get('verdict_quadrant', 'unknown')}`",
            f"- **核心本质**：{mc.get('summary', '-')}",
            f"- **解决的问题**：{mc.get('goal', {}).get('core_problem', '-')}",
            f"- **目标用户**：{mc.get('goal', {}).get('target_users', '-')}",
            f"- **成功标准**：{mc.get('goal', {}).get('success_criteria', '-')}",
            f"- **专业方法**：{mc.get('methodology', {}).get('core_approach', '-')}（渐进式加载：`{mc.get('methodology', {}).get('progressive_disclosure', '-')}`）",
        ])
    else:
        lines.append("- *尚未完成机制分析（Unverified）*")

    lines.extend(["", "## 2. 静态结构与安全预扫"])
    if st:
        alerts = st.get("security_alerts", [])
        role_counts: Dict[str, int] = {}
        for alert in alerts:
            role = alert.get("file_role", "unknown")
            role_counts[role] = role_counts.get(role, 0) + 1
        role_text = ", ".join(f"{k}={v}" for k, v in sorted(role_counts.items())) or "无"
        lines.extend([
            f"- **文件总数**：{st.get('file_count', 0)} | **预估总 Token**：~{st.get('total_est_tokens', 0)} | **主 SKILL.md Token**：~{st.get('skill_md_tokens', 0)} {'(⚠️ 臃肿警告)' if st.get('bloat_warning') else ''}",
            f"- **死链数量**：{len(st.get('dead_links', []))} | **静态安全预警数**：{len(alerts)} | **读取失败文件数**：{len(st.get('read_errors', []))}",
            f"- **预警角色分布**：{role_text}。*测试/文档中的匹配通常是夹具或示例，仍需人工复核；正则命中不等于已确认漏洞。*",
        ])

    lines.extend(["", "## 3. 核心流程、数据流与工具兜底"])
    if mc:
        lines.append(f"- **状态持久化**：`{mc.get('state_model', {}).get('persistence_mechanism', '-')}` — {mc.get('state_model', {}).get('risk_notes', '-')}")
        lines.append(f"- **流程节点数**：{len(mc.get('workflow', {}).get('nodes', []))} | **数据流阶段数**：{len(mc.get('data_flow', []))} | **工具调用数**：{len(mc.get('tools', []))}")
        for t in mc.get("tools", []):
            fb = f"有 ({t.get('fallback_detail', '')})" if t.get("has_error_fallback") else "**无兜底风险**"
            lines.append(f"  - 工具 `{t.get('name', 'unknown')}`：{t.get('purpose', '-')} — 异常兜底：{fb}")

    lines.extend(["", "## 4. 多视角审查与分级问题"])
    if rv:
        issues = rv.get("issues", [])
        dims = rv.get("dimension_scores", [])
        evaluated = [d for d in dims if d.get("status") in {"pass", "partial", "fail"}]
        not_evaluated = [d.get("dimension", "unknown") for d in dims if d.get("status") in {"unverified", "not_applicable"}]
        counts = {sev: sum(1 for i in issues if i.get("severity") == sev) for sev in ("P0", "P1", "P2", "P3")}
        lines.append(f"- **问题统计**：P0={counts['P0']}, P1={counts['P1']}, P2={counts['P2']}, P3={counts['P3']}")
        lines.append(f"- **审查覆盖**：已评估维度 {len(evaluated)}/{len(dims)}；未验证/不适用：{', '.join(not_evaluated) if not_evaluated else '无'}")
        if not issues:
            lines.append("- **未提交问题不等于无问题**：请结合审查覆盖、未审查文件和 limitations 判断；不得把 P0=0 读成“通过”。")
        for i in issues:
            lines.append(f"- **[{i.get('severity')}][{i.get('conclusion_type')}] {i.get('title', '')}** (`{i.get('file_path', '?')}:{i.get('line_start', '?')}`)")
            lines.append(f"  - 证据：{i.get('evidence', '-')}")
            if i.get("evidence_ids"):
                lines.append(f"  - 证据 ID：{', '.join(f'`{e}`' for e in i['evidence_ids'])}")
            lines.append(f"  - 建议：{i.get('recommendation', '-')}")
        coverage = rv.get("coverage", {})
        if coverage:
            lines.append(f"- **审查范围**：已审查 {len(coverage.get('files_reviewed', []))} 个文件；限制：{coverage.get('limitations', '-')}")
            if coverage.get("not_reviewed"):
                lines.append(f"- **未审查**：{', '.join(coverage['not_reviewed'])}")
    else:
        lines.append("- *尚未完成多视角审查（Unverified）*")

    lines.extend(["", "## 5. 示例实证对比（Baseline vs Target）"])
    if ev:
        mode = ev.get("evaluation_mode", "simulated")
        mode_label = "真实执行" if mode == "executed" else "模拟/设计对比（非真实运行）"
        lines.append(f"- **评估方式**：`{mode}` — {mode_label}")
        lines.append(f"- **综合结论**：{ev.get('overall_verdict', '-')}")
        for c in ev.get("cases", []):
            lines.append(f"- **[{c.get('case_type', '?')}]** {c.get('prompt', '-')}")
            lines.append(f"  - Baseline：轮次 {c.get('baseline', {}).get('turns', 0)} / Token ~{c.get('baseline', {}).get('est_tokens', 0)} / 工具 {c.get('baseline', {}).get('tool_calls', 0)}")
            lines.append(f"  - Target：轮次 {c.get('target', {}).get('turns', 0)} / Token ~{c.get('target', {}).get('est_tokens', 0)} / 工具 {c.get('target', {}).get('tool_calls', 0)}")
            lines.append(f"  - 过程差异：{c.get('delta_analysis', '-')}")
            if c.get("evidence_ids"):
                lines.append(f"  - 证据 ID：{', '.join(f'`{e}`' for e in c['evidence_ids'])}")
    else:
        st_eval = state["stages"].get("examples_eval", {})
        lines.append(f"- *状态：`{st_eval.get('status', 'pending')}`（{st_eval.get('reason', '未执行实测，不得宣称已验证实际效果')}）*")

    lines.extend(["", "## 6. 生态冲突与优化回归"])
    if eco:
        if eco.get("conflicts"):
            for c in eco["conflicts"]:
                lines.append(f"- **[{c.get('conflict_type', '?')}][{c.get('severity', '?')}] vs `{c.get('target_project', '?')}`**：{c.get('description', '-')}（建议：{c.get('resolution', '-')}）")
        else:
            lines.append("- 未发现与工作区其他 Skill 的明显冲突（以已比较项目为限）。")
    if ver:
        lines.append(f"- **优化回归验证**：变更文件 {len(ver.get('changed_files', []))} 个；Token 变化 `{ver.get('token_delta', 0):+d}`；死链变化 `{ver.get('dead_links_delta', 0):+d}`；静态安全预警变化 `{ver.get('security_alerts_delta', 0):+d}`。")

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
        status = runtime_eval.get("verification_status", "unspecified")
        lines.append(f"- 验证状态：{status}；用例数：{len(runtime_eval.get('cases', []))}；环境：{runtime_eval.get('environment', '-')}")
        if status == "runtime_verified":
            runtime_ids = []
            for case in runtime_eval.get("cases", []):
                runtime_ids.extend(case.get("evidence_ids", []))
            lines.append(f"- 运行证据 ID：{', '.join(f'`{e}`' for e in sorted(set(runtime_ids))) or '无'}")
    else:
        lines.append("- 未提交真实运行记录；不得视为已验证")
    lines.extend(["", "## 证据索引"])
    if evidence:
        for ev_item in evidence.get("evidence", []):
            lines.append(f"- `{ev_item.get('evidence_id')}` [{ev_item.get('kind')}] {ev_item.get('locator')}（{ev_item.get('confidence')}）")
    else:
        lines.append("- 未提交独立证据索引")

    lines.extend(["", "## 报告完整性与限制"])
    lines.append(f"- **必需阶段**：{', '.join(required)}")
    lines.append(f"- **已完成**：{', '.join(done) if done else '无'}")
    if skipped:
        lines.append("- **已跳过**：" + "; ".join(
            f"{s}（{state['stages'].get(s, {}).get('reason', '未记录原因')}）" for s in skipped
        ))
    lines.append(f"- **未完成**：{', '.join(missing) if missing else '无'}")
    lines.append("- 本报告由 CLI 机械汇总已提交产物；未完成/未验证部分不代表不存在问题。")
    return "\n".join(lines) + "\n"


def sync_workspace_index(ws: Path, project_id: str, state: Dict[str, Any], project_dir: Path) -> None:
    """同步更新工作区全局索引 workspace.json（含领域分组索引、问题统计与核心指标）"""
    ws_file = ws / "workspace.json"
    ws_data = read_json(ws_file)

    p0_count, p1_count = 0, 0
    review_file = project_dir / "artifacts" / "03_review.json"
    if review_file.exists():
        issues = read_json(review_file).get("issues", [])
        p0_count = sum(1 for i in issues if i.get("severity") == "P0")
        p1_count = sum(1 for i in issues if i.get("severity") == "P1")

    domain, sub_domain, goal_summary, verdict = "unclassified", "", "", "unverified"
    mech_file = project_dir / "artifacts" / "02_mechanism.json"
    if mech_file.exists():
        mech = read_json(mech_file)
        domain = mech.get("domain", "other")
        sub_domain = mech.get("sub_domain", "")
        goal_summary = mech.get("goal", {}).get("core_problem", "")
        verdict = mech.get("profile", {}).get("verdict_quadrant", "unverified")

    est_tokens, sec_alerts = 0, 0
    static_file = project_dir / "artifacts" / "01_static.json"
    if static_file.exists():
        st = read_json(static_file)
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
