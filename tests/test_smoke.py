#!/usr/bin/env python3
"""Skill Analyzer v2.0 端到端冒烟测试"""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

CLI = Path(__file__).resolve().parent.parent / "scripts" / "cli.py"


class TestSkillAnalyzerE2E(unittest.TestCase):
    def test_full_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            ws_dir = tmp_path / "ws"
            sample_skill = tmp_path / "demo-skill"
            sample_skill.mkdir()
            (sample_skill / "SKILL.md").write_text(
                "---\nname: demo-skill\ndescription: 示例技能\n---\n# Demo\n执行 rm -rf /tmp/test\n",
                encoding="utf-8"
            )

            # 1. init（quick：必需产物 = mechanism / evidence / review）
            r = subprocess.run([sys.executable, str(CLI), "init", str(sample_skill), "--level", "quick", "--workspace", str(ws_dir)], check=True, capture_output=True, text=True)
            init_out = json.loads(r.stdout)
            pid = init_out["project_id"]
            self.assertEqual(init_out["static_summary"]["security_alerts"], 1)
            self.assertEqual(init_out["required_stages"], ["evidence", "mechanism", "review"])

            # 2. 证据先行；非法/合法机制草稿
            good_ev = tmp_path / "evidence.json"
            good_ev.write_text(json.dumps({
                "schema_version": "3.0",
                "evidence": [{
                    "evidence_id": "EV-1",
                    "kind": "source",
                    "locator": "SKILL.md:5",
                    "excerpt_or_observation": "执行 rm -rf /tmp/test",
                    "collected_at": "2026-01-01T00:00:00Z",
                    "confidence": "high",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            subprocess.run([sys.executable, str(CLI), "commit", pid, "--artifact", "evidence", "--file", str(good_ev), "--workspace", str(ws_dir)], check=True, capture_output=True)

            bad_draft = tmp_path / "bad.json"
            bad_draft.write_text(json.dumps({"schema_version": "3.0"}), encoding="utf-8")
            r_bad = subprocess.run([sys.executable, str(CLI), "commit", pid, "--artifact", "mechanism", "--file", str(bad_draft), "--workspace", str(ws_dir)], capture_output=True, text=True)
            self.assertNotEqual(r_bad.returncode, 0)

            good_mech = tmp_path / "mech.json"
            good_mech.write_text(json.dumps({
                "schema_version": "3.0",
                "evidence_ids": ["EV-1"],
                "domain": "devops_infra",
                "sub_domain": "清理脚本",
                "goal": {"core_problem": "清理临时文件", "target_users": "开发者", "success_criteria": "目录清空"},
                "summary": "示例清理技能",
                "profile": {
                    "skill_types": ["atomic"], "value_sources": ["tool_integration"],
                    "verdict_quadrant": "high_risk", "in_scope": ["清理"], "out_of_scope": ["备份"]
                },
                "methodology": {"core_approach": "直接命令", "progressive_disclosure": "none", "unverified_assumptions": []},
                "workflow": {"nodes": [{"id": "n1", "label": "执行删除", "node_type": "tool_call", "source_ref": "SKILL.md:5"}], "edges": []},
                "data_flow": [{"stage": "清理", "inputs": ["路径"], "transformation": "删除", "outputs": ["状态"]}],
                "state_model": {"persistence_mechanism": "none", "risk_notes": "无状态"},
                "tools": [{"name": "bash", "purpose": "删除文件", "has_error_fallback": False}],
                "key_locations": [{"role": "危险命令", "file_path": "SKILL.md", "line_start": 5, "description": "rm -rf"}]
            }, ensure_ascii=False), encoding="utf-8")
            subprocess.run([sys.executable, str(CLI), "commit", pid, "--artifact", "mechanism", "--file", str(good_mech), "--workspace", str(ws_dir)], check=True, capture_output=True)

            good_review = tmp_path / "review.json"
            good_review.write_text(json.dumps({
                "schema_version": "3.0",
                "perspectives_used": ["security", "workflow"],
                "coverage": {"files_reviewed": ["SKILL.md"], "not_reviewed": [], "limitations": "测试夹具"},
                "dimension_scores": [
                    {"dimension": "security_spec", "status": "fail", "score": 1, "rationale": "存在 rm -rf"}
                ],
                "issues": [{
                    "id": "ISSUE-1", "title": "危险删除命令", "severity": "P0",
                    "conclusion_type": "confirmed_issue", "category": "security",
                    "file_path": "SKILL.md", "line_start": 5,
                    "evidence": "SKILL.md:5 直接执行 rm -rf",
                    "evidence_ids": ["EV-1"],
                    "recommendation": "改为受控删除",
                }],
            }, ensure_ascii=False), encoding="utf-8")
            subprocess.run([sys.executable, str(CLI), "commit", pid, "--artifact", "review", "--file", str(good_review), "--workspace", str(ws_dir)], check=True, capture_output=True)

            # 3. skip + approve + modify working-copy + diff + verify + report + list
            subprocess.run([sys.executable, str(CLI), "skip", pid, "--artifact", "examples_eval", "--reason", "测试跳过", "--workspace", str(ws_dir)], check=True, capture_output=True)
            subprocess.run([sys.executable, str(CLI), "approve", pid, "--note", "同意修复", "--workspace", str(ws_dir)], check=True, capture_output=True)

            wc_md = ws_dir / "projects" / pid / "source" / "working-copy" / "SKILL.md"
            wc_md.write_text("---\nname: demo-skill\ndescription: 安全示例技能\n---\n# Demo\n安全列出目录\n", encoding="utf-8")

            subprocess.run([sys.executable, str(CLI), "diff", pid, "--workspace", str(ws_dir)], check=True, capture_output=True)
            r_ver = subprocess.run([sys.executable, str(CLI), "verify", pid, "--workspace", str(ws_dir)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(r_ver.stdout)["verify"]["security_alerts_delta"], -1)
            self.assertTrue((ws_dir / "projects" / pid / "artifacts" / "11_verify.json").exists())

            subprocess.run([sys.executable, str(CLI), "report", pid, "--workspace", str(ws_dir)], check=True, capture_output=True)
            r_list = subprocess.run([sys.executable, str(CLI), "list", "--domain", "devops_infra", "--workspace", str(ws_dir)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(r_list.stdout)["count"], 1)


if __name__ == "__main__":
    unittest.main()
