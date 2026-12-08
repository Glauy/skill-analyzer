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

            # 1. init
            r = subprocess.run([sys.executable, str(CLI), "init", str(sample_skill), "--workspace", str(ws_dir)], check=True, capture_output=True, text=True)
            init_out = json.loads(r.stdout)
            pid = init_out["project_id"]
            self.assertEqual(init_out["static_summary"]["security_alerts"], 1)

            # 2. commit mechanism (先测试非法草稿拦截，再测试合法提交)
            bad_draft = tmp_path / "bad.json"
            bad_draft.write_text(json.dumps({"schema_version": "2.0"}), encoding="utf-8")
            r_bad = subprocess.run([sys.executable, str(CLI), "commit", pid, "--artifact", "mechanism", "--file", str(bad_draft), "--workspace", str(ws_dir)], capture_output=True, text=True)
            self.assertNotEqual(r_bad.returncode, 0)

            good_mech = tmp_path / "mech.json"
            good_mech.write_text(json.dumps({
                "schema_version": "2.0",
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

            # 3. skip + approve + modify working-copy + diff + verify + report + list
            subprocess.run([sys.executable, str(CLI), "skip", pid, "--artifact", "examples_eval", "--reason", "测试跳过", "--workspace", str(ws_dir)], check=True, capture_output=True)
            subprocess.run([sys.executable, str(CLI), "approve", pid, "--note", "同意修复", "--workspace", str(ws_dir)], check=True, capture_output=True)

            wc_md = ws_dir / "projects" / pid / "source" / "working-copy" / "SKILL.md"
            wc_md.write_text("---\nname: demo-skill\ndescription: 安全示例技能\n---\n# Demo\n安全列出目录\n", encoding="utf-8")

            subprocess.run([sys.executable, str(CLI), "diff", pid, "--workspace", str(ws_dir)], check=True, capture_output=True)
            r_ver = subprocess.run([sys.executable, str(CLI), "verify", pid, "--workspace", str(ws_dir)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(r_ver.stdout)["verify"]["security_alerts_delta"], -1)

            subprocess.run([sys.executable, str(CLI), "report", pid, "--workspace", str(ws_dir)], check=True, capture_output=True)
            r_list = subprocess.run([sys.executable, str(CLI), "list", "--domain", "devops_infra", "--workspace", str(ws_dir)], check=True, capture_output=True, text=True)
            self.assertEqual(json.loads(r_list.stdout)["count"], 1)


if __name__ == "__main__":
    unittest.main()
