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
    check_prerequisites,
    collect_evidence_ids,
    compute_dir_hash,
    enrich_artifact,
    generate_unified_diff,
    ingest_source,
    missing_required_stages,
    next_actionable_stage,
    now_iso,
    read_json,
    required_stages,
    referenced_evidence_ids,
    resolve_workspace,
    run_static_scan,
    sync_workspace_index,
    validate_evidence_refs,
    validate_execution_claims,
    validate_json_schema,
)
from viewer_server import start_viewer_server


def _load_project(ws: Path, project_id: str):
    pdir = ws / "projects" / project_id
    state_file = pdir / "state.json"
    if not state_file.exists():
        sys.exit(f"错误：项目不存在 {project_id}")
    return pdir, state_file, read_json(state_file)


def cmd_init(args):
    ws = resolve_workspace(args.workspace)
    raw_name = Path(args.source.rstrip("/")).stem
    clean_name = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw_name).strip("-") or "skill"
    base_id = f"{clean_name}_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    project_id = base_id
    suffix = 2
    while (ws / "projects" / project_id).exists():
        project_id = f"{base_id}_{suffix}"
        suffix += 1
    pdir = ws / "projects" / project_id

    meta = ingest_source(args.source, pdir / "source" / "original", pdir / "source" / "snapshot")
    static_data = run_static_scan(pdir / "source" / "snapshot")
    static_data["project_id"] = project_id
    static_data["analysis_scope"] = args.level
    atomic_write_json(pdir / "artifacts" / "01_static.json", static_data)
    from core import build_inventory
    inventory_data = build_inventory(pdir / "source" / "snapshot")
    inventory_data["project_id"] = project_id
    inventory_data["analysis_scope"] = args.level
    atomic_write_json(pdir / "artifacts" / "00_inventory.json", inventory_data)

    state = {
        "schema_version": "3.0",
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
        "required_stages": required_stages(args.level),
        "static_summary": {
            "files": static_data["file_count"],
            "skill_root": static_data.get("skill_root", "."),
            "est_tokens": static_data["total_est_tokens"],
            "bloat_warning": static_data["bloat_warning"],
            "dead_links": len(static_data["dead_links"]),
            "security_alerts": len(static_data["security_alerts"]),
            "read_errors": len(static_data.get("read_errors", [])),
        }
    }, ensure_ascii=False, indent=2))


def cmd_inventory(args):
    from core import build_inventory
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    result = build_inventory(pdir / "source" / "snapshot")
    result["project_id"] = state["project_id"]
    result["analysis_scope"] = state["analysis_level"]
    atomic_write_json(pdir / "artifacts" / "00_inventory.json", result)
    print(json.dumps({"status": "ok", "file_count": result["file_count"], "broken_references": len(result["broken_references"])}, ensure_ascii=False, indent=2))


def cmd_status(args):
    """查看项目状态、校验快照完整性并给出断点恢复建议"""
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    current_hash = compute_dir_hash(pdir / "source" / "snapshot")
    snapshot_intact = (current_hash == state["source_meta"]["snapshot_hash"])
    missing = missing_required_stages(state)
    print(json.dumps({
        "project_id": state["project_id"],
        "skill_name": state["skill_name"],
        "analysis_level": state["analysis_level"],
        "snapshot_intact": snapshot_intact,
        "required_stages": required_stages(state["analysis_level"]),
        "missing_required": missing,
        "stages": state["stages"],
        "human_gates": state["human_gates"],
        "next_recommended_stage": next_actionable_stage(state),
    }, ensure_ascii=False, indent=2))


def cmd_commit(args):
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)

    # 1. 验签不可变快照
    if compute_dir_hash(pdir / "source" / "snapshot") != state["source_meta"]["snapshot_hash"]:
        sys.exit("致命错误：source/snapshot 哈希校验失败，源码已被篡改，拒绝提交！")

    # 2. 阶段依赖检查：禁止跳步提交
    prereq_errors = check_prerequisites(state, args.artifact)
    if prereq_errors:
        print(json.dumps({"status": "prerequisite_error", "errors": prereq_errors}, ensure_ascii=False, indent=2))
        sys.exit(1)

    # 3. 读取草稿（兼容 Windows BOM），补齐公共字段并绑定真实 project_id
    fname, schema_name = ARTIFACT_MAP[args.artifact]
    try:
        draft_data = enrich_artifact(read_json(Path(args.file)), state)
    except (json.JSONDecodeError, ValueError) as exc:
        print(json.dumps({"status": "draft_error", "errors": [str(exc)]}, ensure_ascii=False, indent=2))
        sys.exit(1)

    # 4. Schema 校验
    if schema_name:
        schema = read_json(SCHEMAS_DIR / schema_name)
        errors = validate_json_schema(draft_data, schema)
        if errors:
            print(json.dumps({"status": "schema_error", "errors": errors}, ensure_ascii=False, indent=2))
            sys.exit(1)

    # 5. 证据链完整性校验
    if args.artifact == "review":
        issue_ids = [i.get("id") for i in draft_data.get("issues", [])]
        duplicates = sorted({x for x in issue_ids if issue_ids.count(x) > 1})
        if duplicates:
            print(json.dumps({"status": "evidence_error", "errors": [f"issue id 重复: {duplicates}"]}, ensure_ascii=False, indent=2))
            sys.exit(1)
    if args.artifact == "evidence":
        evidence_ids = [e.get("evidence_id") for e in draft_data.get("evidence", [])]
        duplicates = sorted({x for x in evidence_ids if evidence_ids.count(x) > 1})
        if duplicates:
            print(json.dumps({"status": "evidence_error", "errors": [f"evidence_id 重复: {duplicates}"]}, ensure_ascii=False, indent=2))
            sys.exit(1)

        previous_file = pdir / "artifacts" / "08_evidence.json"
        if previous_file.exists():
            previous = {e.get("evidence_id"): e for e in read_json(previous_file).get("evidence", [])}
            current = {e.get("evidence_id"): e for e in draft_data.get("evidence", [])}
            removed = set(previous) - set(current)
            changed = [eid for eid in set(previous) & set(current) if previous[eid] != current[eid]]
            used = referenced_evidence_ids(pdir)
            errors = []
            if removed & used:
                errors.append(f"不能删除仍被产物引用的证据: {sorted(removed & used)}")
            if changed:
                errors.append(f"已提交证据不可原地修改，请新增 evidence_id 并保留旧记录: {sorted(changed)}")
            if errors:
                print(json.dumps({"status": "evidence_error", "errors": errors}, ensure_ascii=False, indent=2))
                sys.exit(1)

    evidence_errors = [] if args.artifact == "evidence" else validate_evidence_refs(draft_data, pdir)
    execution_errors = validate_execution_claims(draft_data, pdir, args.artifact)
    if evidence_errors or execution_errors:
        print(json.dumps({
            "status": "evidence_error",
            "errors": evidence_errors + execution_errors,
        }, ensure_ascii=False, indent=2))
        sys.exit(1)

    # 6. 原子落盘与状态推进
    atomic_write_json(pdir / "artifacts" / fname, draft_data)
    state["stages"][args.artifact] = {"status": "completed", "updated_at": now_iso()}
    atomic_write_json(state_file, state)
    append_event(pdir, "artifact_committed", "ai_via_cli", {
        "artifact": args.artifact,
        "file": fname,
        "evidence_refs": len(collect_evidence_ids(draft_data)),
    })
    sync_workspace_index(ws, args.project_id, state, pdir)
    print(json.dumps({
        "status": "ok",
        "committed": fname,
        "project_id": args.project_id,
        "next_recommended_stage": next_actionable_stage(state),
    }, ensure_ascii=False))


def cmd_skip(args):
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)
    current = state["stages"].get(args.artifact, {}).get("status")
    if current == "completed":
        sys.exit(f"错误：阶段 '{args.artifact}' 已完成，不能再标记跳过")
    if not str(args.reason or "").strip():
        sys.exit("错误：skip 必须给出 reason")
    state["stages"][args.artifact] = {"status": "skipped", "reason": args.reason, "updated_at": now_iso()}
    atomic_write_json(state_file, state)
    append_event(pdir, "stage_skipped", "cli", {"artifact": args.artifact, "reason": args.reason})
    sync_workspace_index(ws, args.project_id, state, pdir)
    print(json.dumps({
        "status": "ok",
        "skipped": args.artifact,
        "reason": args.reason,
        "next_recommended_stage": next_actionable_stage(state),
    }, ensure_ascii=False))


def cmd_approve(args):
    ws = resolve_workspace(args.workspace)
    pdir, state_file, state = _load_project(ws, args.project_id)
    if compute_dir_hash(pdir / "source" / "snapshot") != state["source_meta"]["snapshot_hash"]:
        sys.exit("致命错误：source/snapshot 哈希校验失败，拒绝基于被篡改的源码创建 working-copy")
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
    if not state.get("human_gates", {}).get("improvement_approved"):
        sys.exit("错误：尚未通过人工门禁 approve，拒绝执行回归验证")
    if compute_dir_hash(pdir / "source" / "snapshot") != state["source_meta"]["snapshot_hash"]:
        sys.exit("致命错误：source/snapshot 哈希校验失败，拒绝在篡改后的快照上验证")

    before = read_json(pdir / "artifacts" / "01_static.json")
    after = run_static_scan(working_copy)
    diff_res = generate_unified_diff(pdir / "source" / "snapshot", working_copy)

    verify_data = {
        "schema_version": "3.0",
        "project_id": state["project_id"],
        "generated_at": now_iso(),
        "analysis_scope": state["analysis_level"],
        "verified_at": now_iso(),
        "changed_files": diff_res["changed_files"],
        "token_before": before["total_est_tokens"],
        "token_after": after["total_est_tokens"],
        "token_delta": after["total_est_tokens"] - before["total_est_tokens"],
        "dead_links_delta": len(after["dead_links"]) - len(before["dead_links"]),
        "security_alerts_delta": len(after["security_alerts"]) - len(before.get("security_alerts", [])),
        "new_security_alerts": after["security_alerts"],
    }
    atomic_write_json(pdir / "artifacts" / "11_verify.json", verify_data)
    state["stages"]["verify"] = {"status": "completed", "updated_at": now_iso()}
    atomic_write_json(state_file, state)
    append_event(pdir, "verification_completed", "cli", {"token_delta": verify_data["token_delta"]})
    sync_workspace_index(ws, args.project_id, state, pdir)
    print(json.dumps({"status": "ok", "verify": verify_data}, ensure_ascii=False, indent=2))


def cmd_report(args):
    """确定性汇总所有已校验 JSON 生成终稿 Markdown 报告"""
    ws = resolve_workspace(args.workspace)
    pdir, _, state = _load_project(ws, args.project_id)
    missing = missing_required_stages(state)
    if missing and not getattr(args, "draft", False):
        print(json.dumps({
            "status": "incomplete",
            "project_id": state["project_id"],
            "analysis_level": state["analysis_level"],
            "missing_required": missing,
            "hint": "先完成必需阶段，或对无法执行的阶段记录 skip 原因；确需草稿可加 --draft",
        }, ensure_ascii=False, indent=2))
        sys.exit(1)

    report_md = build_final_report(pdir, state)
    report_file = pdir / "report" / "FINAL_REPORT.md"
    report_file.parent.mkdir(parents=True, exist_ok=True)
    report_file.write_text(report_md, encoding="utf-8")
    append_event(pdir, "report_generated", "cli", {"file": str(report_file), "draft": bool(getattr(args, "draft", False)), "missing": missing})
    print(json.dumps({
        "status": "ok",
        "report_file": str(report_file),
        "draft": bool(getattr(args, "draft", False)),
        "missing_required": missing,
    }, ensure_ascii=False))


def cmd_list(args):
    ws = resolve_workspace(args.workspace)
    ws_data = read_json(ws / "workspace.json")
    projects = list(ws_data.get("projects", {}).values())
    if args.domain:
        projects = [p for p in projects if p.get("domain") == args.domain]
    print(json.dumps({"workspace": str(ws), "count": len(projects), "projects": projects}, ensure_ascii=False, indent=2))


def cmd_viewer(args):
    ws = resolve_workspace(args.workspace)
    start_viewer_server(ws, args.port, open_browser=not args.no_open)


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
    p_report.add_argument("--draft", action="store_true", help="允许在必需阶段未完成时生成带警告的草稿报告")
    p_report.add_argument("--workspace")
    p_report.set_defaults(func=cmd_report)

    p_list = sub.add_parser("list", help="列出工作区所有已分析 Skill（支持按领域过滤）")
    p_list.add_argument("--domain")
    p_list.add_argument("--workspace")
    p_list.set_defaults(func=cmd_list)

    p_view = sub.add_parser("viewer", help="启动本地 Web Viewer 白盒工作台")
    p_view.add_argument("--port", type=int, default=8765)
    p_view.add_argument("--no-open", action="store_true", help="只启动服务，不自动打开浏览器")
    p_view.add_argument("--workspace")
    p_view.set_defaults(func=cmd_viewer)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
