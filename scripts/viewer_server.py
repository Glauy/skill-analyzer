#!/usr/bin/env python3
"""
Skill Analyzer v3.0 本地轻量 Web Viewer 服务（纯 Python 标准库）
只读暴露工作区 JSON、快照源码、Diff 补丁与终稿报告。
"""

import json
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from core import ARTIFACT_MAP, SKILL_ROOT

VIEWER_HTML = SKILL_ROOT / "viewer" / "index.html"


def start_viewer_server(workspace_dir: Path, port: int = 8765) -> None:
    class Handler(BaseHTTPRequestHandler):
        def _send_json(self, data, status=200):
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path

            if path in ("/", "/index.html"):
                html = VIEWER_HTML.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.send_header("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'")
                self.end_headers()
                self.wfile.write(html)
                return

            if path == "/api/workspace":
                ws_file = workspace_dir / "workspace.json"
                data = json.loads(ws_file.read_text(encoding="utf-8")) if ws_file.exists() else {"domains": {}, "projects": {}}
                self._send_json(data)
                return

            if path.startswith("/api/project/") and not path.endswith("/source"):
                project_id = path.split("/api/project/")[1].strip("/")
                if not project_id or project_id in {".", ".."} or "/" in project_id or "\\" in project_id:
                    self._send_json({"error": "Invalid project id"}, 400)
                    return
                projects_root = (workspace_dir / "projects").resolve()
                pdir = (projects_root / project_id).resolve()
                if pdir.parent != projects_root:
                    self._send_json({"error": "Invalid project path"}, 400)
                    return
                if not pdir.exists():
                    self._send_json({"error": "Project not found"}, 404)
                    return

                payload = {
                    "state": json.loads((pdir / "state.json").read_text(encoding="utf-8")),
                    "artifacts": {},
                    "patch": (pdir / "changes" / "fix.patch").read_text(encoding="utf-8") if (pdir / "changes" / "fix.patch").exists() else None,
                    "report": (pdir / "report" / "FINAL_REPORT.md").read_text(encoding="utf-8") if (pdir / "report" / "FINAL_REPORT.md").exists() else None,
                }
                for key, (fname, _) in ARTIFACT_MAP.items():
                    fpath = pdir / "artifacts" / fname
                    payload["artifacts"][key] = json.loads(fpath.read_text(encoding="utf-8")) if fpath.exists() else None
                self._send_json(payload)
                return

            if path.startswith("/api/project/") and path.endswith("/source"):
                project_id = path.split("/api/project/")[1].replace("/source", "").strip("/")
                qs = urllib.parse.parse_qs(parsed.query)
                rel_path = qs.get("path", [""])[0]
                if not project_id or project_id in {".", ".."} or "/" in project_id or "\\" in project_id:
                    self._send_json({"error": "Invalid project id"}, 400)
                    return
                projects_root = (workspace_dir / "projects").resolve()
                project_dir = (projects_root / project_id).resolve()
                if project_dir.parent != projects_root:
                    self._send_json({"error": "Invalid project path"}, 400)
                    return
                snap_dir = (project_dir / "source" / "snapshot").resolve()
                target = (snap_dir / rel_path).resolve()

                if target == snap_dir or not target.is_relative_to(snap_dir) or not target.is_file():
                    self._send_json({"error": "Invalid or missing source file"}, 404)
                    return
                self._send_json({"path": rel_path, "content": target.read_text(encoding="utf-8", errors="ignore")})
                return

            self._send_json({"error": "Not found"}, 404)

    server = HTTPServer(("127.0.0.1", port), Handler)
    print(f"[Skill Analyzer Viewer v3.0] 已启动: http://127.0.0.1:{port}")
    print(f"[Workspace] {workspace_dir}")
    print("按 Ctrl+C 停止服务。")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.server_close()
