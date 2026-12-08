#!/usr/bin/env python3
"""
Skill Analyzer v3.0 统一命令行入口
涵盖完整生命周期：init / status / commit / skip / approve / diff / verify / report / list / viewer
"""

import argparse
import json
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

from core import (
    ARTIFACT_MAP,
    SCHEMAS_DIR,
    append_event,
    atomic_write_json,
    build_final_report,
    compute_dir_hash,
    generate_unified_diff,
    ingest_source,
    now_iso,
    resolve_workspace,
    run_static_scan,
    sync_workspace_index,
    validate_json_schema,
)
from viewer_server import start_viewer_server


def _load_project(ws: Path, project_id: str):
    pdir = ws / "projects" / project_id
    state_file = pdir / "state.json"
    if not state_file.exists():
        sys.exit(f"错误：项目不存在 {project_id}")
    return pdir, state_file, json.loads(state_file.read_text(encoding="utf-8"))


def cmd_init(args):
    ws = resolve_workspace(args.workspace)
    raw_name = Path(args.source.rstrip("/")).stem
    clean_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_name).strip("-") or "skill"
    project_id = f"{clean_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    pdir = ws / "projects" / project_id

    meta = ingest_source(args.source, pdir / "source" / "original", pdir / "source" / "snapshot")
    static_data = run_static_scan(pdir / "source" / "snapshot")
    atomic_write_json(pdir / "artifacts" / "01_static.json", static_data)
    from core import build_inventory
    atomic_write_json(pdir / "artifacts" / "00_inventory.json", build_inventory(pdir / "source" / "snapshot"))

    state = {
        "schema_version": "2.0",
        "project_id": project_id,
        "skill_name": static_data["frontmatter"].get("name", clean_name),
        "analysis_level": args.level,
        "source_meta": meta,
        "stages": {
            "static": {"status": "completed", "updated_at": now_iso()},
            "mechanism": {"status": "pending"},
            "architecture": {"status": "pending"},
            "data_model": {"status": "pending"},
            "evidence": {"status": "pending"},
            "review": {"status": "pending"},
            "examples_eval": {"status": "pending"},
            "ecosystem": {"status": "pending"},
            "integrations": {"status": "pending"},
            "runtime_eval": {"status": "pending"},
            "verify": {"status": "pending"},
        },
        "human_gates": {"improvement_approved": False},
    }
    atomic_write_json(pdir / "state.json", state)
    append_event(pdir, "project_initialized", "cli", {"source": args.source, "level": args.level})
    sync_workspace_index(ws, project_id, state, pdir)

    print(json.dumps({
        "status": "ok",
        "project_id": project_id,
        "workspace": str(ws),
        "static_summary": {
            "files": static_data["file_count"],
            "est_tokens": static_data["total_est_tokens"],
            "bloat_warning": static_data["bloat_warning"],
            "dead_links": len(static_data["dead_links"]),
            "security_alerts": len(static_data["security_alerts"]),
        }
    }, ensure_ascii=False, indent=2))


def cmd_inventory(args):
    from core import build_inventory
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    result = build_inventory(pdir / "source" / "snapshot")
    atomic_write_json(pdir / "artifacts" / "00_inventory.json", result)
    print(json.dumps({"status": "ok", "file_count": result["file_count"], "broken_references": len(result["broken_references"])}, ensure_ascii=False, indent=2))


def cmd_status(args):
    """查看项目状态、校验快照完整性并给出断点恢复建议"""
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    current_hash = compute_dir_hash(pdir / "source" / "snapshot")
    snapshot_intact = (current_hash == state["source_meta"]["snapshot_hash"])
    next_pending = [k for k, v in state["stages"].items() if v.get("status") == "pending"]
    print(json.dumps({
        "project_id": state["project_id"],
        "skill_name": state["skill_name"],
        "analysis_level": state["analysis_level"],
        "snapshot_intact": snapshot_intact,
        "stages": state["stages"],
        "human_gates": state["human_gates"],
        "next_recommended_stage": next_pending[0] if next_pending else "report",
    }, ensure_ascii=False, indent=2))


def cmd_commit(args):
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)

    # 1. 验签不可变快照
    if compute_dir_hash(pdir / "source" / "snapshot") != state["source_meta"]["snapshot_hash"]:
        sys.exit("致命错误：source/snapshot 哈希校验失败，源码已被篡改，拒绝提交！")

    # 2. Schema 强校验
    fname, schema_name = ARTIFACT_MAP[args.artifact]
    draft_data = json.loads(Path(args.file).read_text(encoding="utf-8"))
    if schema_name:
        schema = json.loads((SCHEMAS_DIR / schema_name).read_text(encoding="utf-8"))
        errors = validate_json_schema(draft_data, schema)
        if errors:
            print(json.dumps({"status": "schema_error", "errors": errors}, ensure_ascii=False, indent=2))
            sys.exit(1)

    # 3. 原子落盘与状态推进
    atomic_write_json(pdir / "artifacts" / fname, draft_data)
    state["stages"][args.artifact] = {"status": "completed", "updated_at": now_iso()}
    atomic_write_json(state_file, state)
    append_event(pdir, "artifact_committed", "ai_via_cli", {"artifact": args.artifact, "file": fname})
    sync_workspace_index(ws, args.project_id, state, pdir)
    print(json.dumps({"status": "ok", "committed": fname, "project_id": args.project_id}, ensure_ascii=False))


def cmd_skip(args):
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)
    state["stages"][args.artifact] = {"status": "skipped", "reason": args.reason, "updated_at": now_iso()}
    atomic_write_json(state_file, state)
    append_event(pdir, "stage_skipped", "cli", {"artifact": args.artifact, "reason": args.reason})
    sync_workspace_index(ws, args.project_id, state, pdir)
    print(json.dumps({"status": "ok", "skipped": args.artifact, "reason": args.reason}, ensure_ascii=False))


def cmd_approve(args):
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)
    working_copy = pdir / "source" / "working-copy"
    if not working_copy.exists():
        shutil.copytree(pdir / "source" / "snapshot", working_copy)

    state["human_gates"]["improvement_approved"] = True
    state["human_gates"]["approved_at"] = now_iso()
    state["human_gates"]["note"] = args.note
    atomic_write_json(state_file, state)
    append_event(pdir, "improvement_approved", "human", {"note": args.note})
    print(json.dumps({"status": "ok", "working_copy": str(working_copy)}, ensure_ascii=False))


def cmd_diff(args):
    """生成 snapshot 与 working-copy 的标准 Unified Diff"""
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    if not state["human_gates"].get("improvement_approved"):
        sys.exit("错误：尚未通过人工门禁 approve，无 working-copy 可对比")

    diff_res = generate_unified_diff(pdir / "source" / "snapshot", pdir / "source" / "working-copy")
    patch_file = pdir / "changes" / "fix.patch"
    patch_file.parent.mkdir(parents=True, exist_ok=True)
    patch_file.write_text(diff_res["patch_text"], encoding="utf-8")
    append_event(pdir, "diff_generated", "cli", {"changed_files": diff_res["changed_files"]})
    print(json.dumps({"status": "ok", "changed_files": diff_res["changed_files"], "patch_file": str(patch_file)}, ensure_ascii=False, indent=2))


def cmd_verify(args):
    """对 working-copy 重跑静态扫描并与 snapshot 对比回归差异"""
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)
    working_copy = pdir / "source" / "working-copy"
    if not working_copy.exists():
        sys.exit("错误：working-copy 不存在，请先执行 approve 并修改副本")

    before = json.loads((pdir / "artifacts" / "01_static.json").read_text(encoding="utf-8"))
    after = run_static_scan(working_copy)
    diff_res = generate_unified_diff(pdir / "source" / "snapshot", working_copy)

    verify_data = {
        "schema_version": "2.0",
        "verified_at": now_iso(),
        "changed_files": diff_res["changed_files"],
        "token_before": before["total_est_tokens"],
        "token_after": after["total_est_tokens"],
        "token_delta": after["total_est_tokens"] - before["total_est_tokens"],
        "dead_links_delta": len(after["dead_links"]) - len(before["dead_links"]),
        "security_alerts_delta": len(after["security_alerts"]) - len(before.get("security_alerts", [])),
        "new_security_alerts": after["security_alerts"],
    }
    atomic_write_json(pdir / "artifacts" / "06_verify.json", verify_data)
    state["stages"]["verify"] = {"status": "completed", "updated_at": now_iso()}
    atomic_write_json(state_file, state)
    append_event(pdir, "verification_completed", "cli", {"token_delta": verify_data["token_delta"]})
    sync_workspace_index(ws, args.project_id, state, pdir)
    print(json.dumps({"status": "ok", "verify": verify_data}, ensure_ascii=False, indent=2))


def cmd_report(args):
    """确定性汇总所有已校验 JSON 生成终稿 Markdown 报告"""
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    report_md = build_final_report(pdir, state)
    report_file = pdir / "report" / "FINAL_REPORT.md"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(report_md, encoding="utf-8")
    append_event(pdir, "report_generated", "cli", {"file": str(report_file)})
    print(json.dumps({"status": "ok", "report_file": str(report_file)}, ensure_ascii=False))


def cmd_list(args):
    ws = resolve_workspace(args.workspace)
    ws_data = json.loads((ws / "workspace.json").read_text(encoding="utf-8"))
    projects = list(ws_data.get("projects", {}).values())
    if args.domain:
        projects = [p for p in projects if p.get("domain") == args.domain]
    print(json.dumps({"workspace": str(ws), "count": len(projects), "projects": projects}, ensure_ascii=False, indent=2))


def cmd_viewer(args):
    ws = resolve_workspace(args.workspace)
    start_viewer_server(ws, args.port)


def main():
    parser = argparse.ArgumentParser(description="Skill Analyzer v3.0 CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="导入 Skill 源码并执行静态与安全预扫")
    p_init.add_argument("source")
    p_init.add_argument("--level", choices=["quick", "standard", "deep"], default="standard")
    p_init.add_argument("--workspace")
    p_init.set_defaults(func=cmd_init)

    p_inventory = sub.add_parser("inventory", help="生成确定性的文件职责/引用清单")
    p_inventory.add_argument("project_id")
    p_inventory.add_argument("--workspace")
    p_inventory.set_defaults(func=cmd_inventory)

    p_status = sub.add_parser("status", help="查看项目状态、快照完整性与断点恢复建议")
    p_status.add_argument("project_id")
    p_status.add_argument("--workspace")
    p_status.set_defaults(func=cmd_status)

    p_commit = sub.add_parser("commit", help="校验草稿 JSON 并原子提交至工作区")
    p_commit.add_argument("project_id")
    p_commit.add_argument("--artifact", choices=["mechanism", "architecture", "data_model", "evidence", "review", "examples_eval", "ecosystem", "integrations", "runtime_eval"], required=True)
    p_commit.add_argument("--file", required=True)
    p_commit.add_argument("--workspace")
    p_commit.set_defaults(func=cmd_commit)

    p_skip = sub.add_parser("skip", help="显式跳过某个阶段并记录原因")
    p_skip.add_argument("project_id")
    p_skip.add_argument("--artifact", choices=["architecture", "data_model", "evidence", "examples_eval", "ecosystem", "integrations", "runtime_eval", "verify"], required=True)
    p_skip.add_argument("--reason", required=True)
    p_skip.add_argument("--workspace")
    p_skip.set_defaults(func=cmd_skip)

    p_approve = sub.add_parser("approve", help="通过人工门禁，解锁 working-copy 修改副本")
    p_approve.add_argument("project_id")
    p_approve.add_argument("--note", default="approved")
    p_approve.add_argument("--workspace")
    p_approve.set_defaults(func=cmd_approve)

    p_diff = sub.add_parser("diff", help="生成 snapshot 与 working-copy 的标准 Diff")
    p_diff.add_argument("project_id")
    p_diff.add_argument("--workspace")
    p_diff.set_defaults(func=cmd_diff)

    p_verify = sub.add_parser("verify", help="对 working-copy 执行静态回归对比")
    p_verify.add_argument("project_id")
    p_verify.add_argument("--workspace")
    p_verify.set_defaults(func=cmd_verify)

    p_report = sub.add_parser("report", help="自动汇总所有已校验产物生成终稿报告")
    p_report.add_argument("project_id")
    p_report.add_argument("--workspace")
    p_report.set_defaults(func=cmd_report)

    p_list = sub.add_parser("list", help="列出工作区所有已分析 Skill（支持按领域过滤）")
    p_list.add_argument("--domain")
    p_list.add_argument("--workspace")
    p_list.set_defaults(func=cmd_list)

    p_view = sub.add_parser("viewer", help="启动本地 Web Viewer 白盒工作台")
    p_view.add_argument("--port", type=int, default=8765)
    p_view.add_argument("--workspace")
    p_view.set_defaults(func=cmd_viewer)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
