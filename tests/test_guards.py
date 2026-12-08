import codecs
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLI = ROOT / "scripts" / "cli.py"
sys.path.insert(0, str(ROOT / "scripts"))
from core import safe_extract_zip  # noqa: E402


def sample_skill(base: Path, nested: bool = False) -> Path:
    root = base / "demo-skill"
    skill_dir = root / "pkg" if nested else root
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(
        "---\nname: demo-skill\ndescription: 示例技能\n---\n# Demo\n执行 rm -rf /tmp/test\n",
        encoding="utf-8",
    )
    return root


def run_cli(args, check=False):
    return subprocess.run(
        [sys.executable, str(CLI), *args],
        check=check, capture_output=True, text=True,
    )


def init_level(skill_root: Path, ws: Path, level: str):
    result = run_cli(["init", str(skill_root), "--level", level, "--workspace", str(ws)], check=True)
    return json.loads(result.stdout)["project_id"]


def init_quick(skill_root: Path, ws: Path):
    return init_level(skill_root, ws, "quick")


def mechanism_draft(evidence_ids):
    return {
        "schema_version": "3.0",
        "evidence_ids": evidence_ids,
        "domain": "devops_infra",
        "sub_domain": "清理脚本",
        "goal": {"core_problem": "清理临时文件", "target_users": "开发者", "success_criteria": "目录清空"},
        "summary": "示例清理技能",
        "profile": {
            "skill_types": ["atomic"], "value_sources": ["tool_integration"],
            "verdict_quadrant": "high_risk", "in_scope": ["清理"], "out_of_scope": ["备份"],
        },
        "methodology": {"core_approach": "直接命令", "progressive_disclosure": "none", "unverified_assumptions": []},
        "workflow": {"nodes": [{"id": "n1", "label": "执行删除", "node_type": "tool_call", "source_ref": "SKILL.md:5"}], "edges": []},
        "data_flow": [{"stage": "清理", "inputs": ["路径"], "transformation": "删除", "outputs": ["状态"]}],
        "state_model": {"persistence_mechanism": "none", "risk_notes": "无状态"},
        "tools": [{"name": "bash", "purpose": "删除文件", "has_error_fallback": False}],
        "key_locations": [{"role": "危险命令", "file_path": "SKILL.md", "line_start": 5, "description": "rm -rf"}],
    }


def review_draft(issues=None):
    return {
        "schema_version": "3.0",
        "perspectives_used": ["security"],
        "coverage": {"files_reviewed": ["SKILL.md"], "not_reviewed": [], "limitations": "测试"},
        "dimension_scores": [
            {"dimension": "security_spec", "status": "fail", "score": 1, "rationale": "危险命令"}
        ],
        "issues": issues or [],
    }


def evidence_draft(entries):
    return {"schema_version": "3.0", "evidence": entries}


def source_evidence(eid="EV-1", locator="SKILL.md:5"):
    return {
        "evidence_id": eid, "kind": "source", "locator": locator,
        "excerpt_or_observation": "执行 rm -rf /tmp/test",
        "collected_at": "2026-01-01T00:00:00Z", "confidence": "high",
    }


def write_json(path: Path, data, bom=False):
    raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
    path.write_bytes((codecs.BOM_UTF8 + raw) if bom else raw)
    return path


class TestGuards(unittest.TestCase):
    def test_stage_order_and_evidence_chain(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "ws"
            pid = init_quick(sample_skill(tmp_path), ws)

            # review 不能早于 mechanism + evidence
            review = write_json(tmp_path / "review.json", review_draft())
            r = run_cli(["commit", pid, "--artifact", "review", "--file", str(review), "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("prerequisite_error", r.stdout)

            # evidence 先提交
            ev = write_json(tmp_path / "ev.json", evidence_draft([source_evidence()]))
            run_cli(["commit", pid, "--artifact", "evidence", "--file", str(ev), "--workspace", str(ws)], check=True)

            # mechanism 引用不存在的证据应被拒绝
            mech_bad = write_json(tmp_path / "mech_bad.json", mechanism_draft(["EV-404"]))
            r = run_cli(["commit", pid, "--artifact", "mechanism", "--file", str(mech_bad), "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("EV-404", r.stdout)

            # 合法 mechanism
            mech = write_json(tmp_path / "mech.json", mechanism_draft(["EV-1"]))
            run_cli(["commit", pid, "--artifact", "mechanism", "--file", str(mech), "--workspace", str(ws)], check=True)

            # 已提交证据不可原地修改
            tampered = write_json(tmp_path / "ev_tampered.json", evidence_draft([
                dict(source_evidence(), confidence="low")
            ]))
            r = run_cli(["commit", pid, "--artifact", "evidence", "--file", str(tampered), "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("不可原地修改", r.stdout)

            # review 引用不存在证据应被拒绝
            bad_issue = [{
                "id": "I-1", "title": "危险命令", "severity": "P0",
                "conclusion_type": "confirmed_issue", "category": "security",
                "file_path": "SKILL.md", "line_start": 5, "evidence": "rm -rf",
                "evidence_ids": ["EV-404"], "recommendation": "修复",
            }]
            bad_review = write_json(tmp_path / "review_bad.json", review_draft(issues=bad_issue))
            r = run_cli(["commit", pid, "--artifact", "review", "--file", str(bad_review), "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("EV-404", r.stdout)

            # 合法 review
            good_issue = dict(bad_issue[0], evidence_ids=["EV-1"])
            good_review = write_json(tmp_path / "review_ok.json", review_draft(issues=[good_issue]))
            run_cli(["commit", pid, "--artifact", "review", "--file", str(good_review), "--workspace", str(ws)], check=True)

    def test_runtime_verified_requires_runtime_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "ws"
            pid = init_quick(sample_skill(tmp_path), ws)

            ev = write_json(tmp_path / "ev.json", evidence_draft([source_evidence()]))
            run_cli(["commit", pid, "--artifact", "evidence", "--file", str(ev), "--workspace", str(ws)], check=True)
            mech = write_json(tmp_path / "mech.json", mechanism_draft(["EV-1"]))
            run_cli(["commit", pid, "--artifact", "mechanism", "--file", str(mech), "--workspace", str(ws)], check=True)

            runtime = write_json(tmp_path / "runtime.json", {
                "schema_version": "3.0",
                "verification_status": "runtime_verified",
                "environment": "test",
                "cases": [{
                    "case_id": "C-1", "case_type": "happy_path", "prompt": "demo",
                    "command": "python demo.py", "run_record": "runs/run1.jsonl",
                    "result": "ok", "evidence_ids": ["EV-1"],
                }],
            })
            r = run_cli(["commit", pid, "--artifact", "runtime_eval", "--file", str(runtime), "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("kind=runtime", r.stdout)

            # 补充 runtime 证据后再提交
            ev2 = write_json(tmp_path / "ev2.json", evidence_draft([
                source_evidence(),
                {
                    "evidence_id": "EV-R", "kind": "runtime", "locator": "runs/run1.jsonl",
                    "excerpt_or_observation": "真实执行记录",
                    "collected_at": "2026-01-01T00:00:00Z", "confidence": "high",
                },
            ]))
            run_cli(["commit", pid, "--artifact", "evidence", "--file", str(ev2), "--workspace", str(ws)], check=True)
            runtime2 = write_json(tmp_path / "runtime2.json", {
                "schema_version": "3.0",
                "verification_status": "runtime_verified",
                "environment": "test",
                "cases": [{
                    "case_id": "C-1", "case_type": "happy_path", "prompt": "demo",
                    "command": "python demo.py", "run_record": "runs/run1.jsonl",
                    "result": "ok", "evidence_ids": ["EV-R"],
                }],
            })
            run_cli(["commit", pid, "--artifact", "runtime_eval", "--file", str(runtime2), "--workspace", str(ws)], check=True)

    def test_bom_and_report_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "ws"
            pid = init_quick(sample_skill(tmp_path), ws)

            ev = write_json(tmp_path / "ev.json", evidence_draft([source_evidence()]), bom=True)
            run_cli(["commit", pid, "--artifact", "evidence", "--file", str(ev), "--workspace", str(ws)], check=True)

            r = run_cli(["report", pid, "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("incomplete", r.stdout)

            r = run_cli(["report", pid, "--draft", "--workspace", str(ws)], check=True)
            self.assertTrue(json.loads(r.stdout)["draft"])
            report = (ws / "projects" / pid / "report" / "FINAL_REPORT.md").read_text(encoding="utf-8")
            self.assertIn("报告不完整", report)

    def test_import_excludes_vcs_and_dependencies(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            skill = sample_skill(tmp_path)
            (skill / ".git").mkdir()
            (skill / ".git" / "config").write_text("[remote]\nurl = https://token@example/repo.git\n", encoding="utf-8")
            (skill / "node_modules").mkdir()
            (skill / "node_modules" / "x.js").write_text("1", encoding="utf-8")
            ws = tmp_path / "ws"
            pid = init_quick(skill, ws)
            snap = ws / "projects" / pid / "source" / "snapshot"
            self.assertFalse((snap / ".git").exists())
            self.assertFalse((snap / "node_modules").exists())
            inv = json.loads((ws / "projects" / pid / "artifacts" / "00_inventory.json").read_text(encoding="utf-8"))
            paths = [f["path"] for f in inv["files"]]
            self.assertFalse(any(p.startswith(".git/") for p in paths))
            self.assertFalse(any(p.startswith("node_modules/") for p in paths))

    def test_nested_skill_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "ws"
            pid = init_quick(sample_skill(tmp_path, nested=True), ws)
            static = json.loads((ws / "projects" / pid / "artifacts" / "01_static.json").read_text(encoding="utf-8"))
            self.assertEqual(static["skill_root"], "pkg")
            self.assertGreater(static["skill_md_tokens"], 0)
            self.assertEqual(static["frontmatter"]["name"], "demo-skill")

    def test_depth_gate_and_skip_reasons(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws = tmp_path / "ws"
            pid = init_level(sample_skill(tmp_path), ws, "standard")

            ev = write_json(tmp_path / "ev.json", evidence_draft([source_evidence()]))
            run_cli(["commit", pid, "--artifact", "evidence", "--file", str(ev), "--workspace", str(ws)], check=True)
            mech = write_json(tmp_path / "mech.json", mechanism_draft(["EV-1"]))
            run_cli(["commit", pid, "--artifact", "mechanism", "--file", str(mech), "--workspace", str(ws)], check=True)
            issue = [{
                "id": "I-1", "title": "危险命令", "severity": "P0",
                "conclusion_type": "confirmed_issue", "category": "security",
                "file_path": "SKILL.md", "line_start": 5, "evidence": "rm -rf",
                "evidence_ids": ["EV-1"], "recommendation": "修复",
            }]
            review = write_json(tmp_path / "review.json", review_draft(issues=issue))
            run_cli(["commit", pid, "--artifact", "review", "--file", str(review), "--workspace", str(ws)], check=True)

            r = run_cli(["report", pid, "--workspace", str(ws)])
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("architecture", r.stdout)
            self.assertIn("examples_eval", r.stdout)

            for stage in ["architecture", "data_model", "integrations", "examples_eval"]:
                run_cli(["skip", pid, "--artifact", stage, "--reason", "测试跳过", "--workspace", str(ws)], check=True)

            r = run_cli(["report", pid, "--workspace", str(ws)], check=True)
            self.assertEqual(json.loads(r.stdout)["missing_required"], [])
            report = (ws / "projects" / pid / "report" / "FINAL_REPORT.md").read_text(encoding="utf-8")
            self.assertIn("已跳过", report)

    def test_zip_slip_and_symlink_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            dest = tmp_path / "out"
            dest.mkdir()

            slip = tmp_path / "slip.zip"
            with zipfile.ZipFile(slip, "w") as zf:
                zf.writestr("../evil.txt", "x")
            with self.assertRaises(ValueError):
                safe_extract_zip(slip, dest)

            link = tmp_path / "link.zip"
            with zipfile.ZipFile(link, "w") as zf:
                info = zipfile.ZipInfo("link")
                info.external_attr = (0o120777 << 16)
                zf.writestr(info, "target")
            with self.assertRaises(ValueError):
                safe_extract_zip(link, dest)


if __name__ == "__main__":
    unittest.main()
