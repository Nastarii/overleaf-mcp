"""Overleaf CE HTTP client with session-based auth."""

import json
import re
import subprocess
from typing import Any

import httpx


class OverleafClient:
    def __init__(self, base_url: str, email: str, password: str, container: str, mongo_container: str):
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.password = password
        self.container = container
        self.mongo_container = mongo_container
        self._http = httpx.Client(follow_redirects=False, timeout=30)
        self._csrf: str | None = None

    def _get_csrf(self, path: str = "/login") -> str:
        resp = self._http.get(f"{self.base_url}{path}")
        m = re.search(r'name="ol-csrfToken" content="([^"]+)"', resp.text)
        if not m:
            raise RuntimeError("Could not extract CSRF token")
        return m.group(1)

    def login(self) -> None:
        csrf = self._get_csrf("/login")
        resp = self._http.post(
            f"{self.base_url}/login",
            data={"_csrf": csrf, "email": self.email, "password": self.password},
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if resp.status_code != 302 or "overleaf.sid" not in self._http.cookies:
            raise RuntimeError(f"Login failed (status {resp.status_code}). Check credentials.")
        self._csrf = None

    def _ensure_csrf(self) -> str:
        if not self._csrf:
            self._csrf = self._get_csrf("/project")
        return self._csrf

    def _json(self, method: str, path: str, **kwargs) -> Any:
        csrf = self._ensure_csrf()
        headers = kwargs.pop("headers", {})
        headers["X-Csrf-Token"] = csrf
        resp = self._http.request(method, f"{self.base_url}{path}", headers=headers, **kwargs)
        if resp.status_code == 403:
            self.login()
            self._csrf = self._ensure_csrf()
            headers["X-Csrf-Token"] = self._csrf
            resp = self._http.request(method, f"{self.base_url}{path}", headers=headers, **kwargs)
        resp.raise_for_status()
        if resp.content:
            return resp.json()
        return None

    # ── Projects ────────────────────────────────────────────────────────────

    def list_projects(self) -> list[dict]:
        data = self._json("GET", "/user/projects")
        return data.get("projects", [])

    def create_project(self, name: str, template: str = "blank") -> dict:
        return self._json("POST", "/project/new", json={"projectName": name, "template": template})

    def delete_project(self, project_id: str) -> None:
        csrf = self._ensure_csrf()
        resp = self._http.delete(
            f"{self.base_url}/Project/{project_id}",
            headers={"X-Csrf-Token": csrf},
        )
        if resp.status_code not in (200, 204):
            resp.raise_for_status()

    def rename_project(self, project_id: str, new_name: str) -> None:
        self._json("POST", f"/project/{project_id}/settings", json={"name": new_name})

    def clone_project(self, project_id: str, new_name: str) -> dict:
        return self._json("POST", f"/Project/{project_id}/clone", json={"projectName": new_name})

    # ── File tree ───────────────────────────────────────────────────────────

    def get_file_tree(self, project_id: str) -> list[dict]:
        """Returns [{id, name, path, type}] for all docs and files in the project."""
        script = (
            "const p = db.projects.findOne("
            f"{{_id: ObjectId('{project_id}')}}, {{rootFolder: 1}});"
            "function flat(folder, path) {"
            "  const r = [];"
            "  (folder.docs||[]).forEach(d => r.push({id:d._id.toString(),name:d.name,path:path+'/'+d.name,type:'doc'}));"
            "  (folder.fileRefs||[]).forEach(f => r.push({id:f._id.toString(),name:f.name,path:path+'/'+f.name,type:'file'}));"
            "  (folder.folders||[]).forEach(s => r.push(...flat(s, path+'/'+s.name)));"
            "  return r;"
            "}"
            "print(JSON.stringify(flat(p.rootFolder[0], '')));"
        )
        result = subprocess.run(
            ["docker", "exec", self.mongo_container, "mongosh", "sharelatex", "--quiet", "--eval", script],
            capture_output=True, text=True, timeout=10,
        )
        if result.returncode != 0:
            raise RuntimeError(f"MongoDB query failed: {result.stderr}")
        output = result.stdout.strip()
        # mongosh may emit extra lines before the JSON — take the last line that looks like JSON
        for line in reversed(output.splitlines()):
            line = line.strip()
            if line.startswith("["):
                return json.loads(line)
        raise RuntimeError(f"Unexpected mongosh output: {output[:200]}")

    # ── Docs ────────────────────────────────────────────────────────────────

    def read_doc(self, project_id: str, doc_id: str) -> str:
        resp = self._http.get(f"{self.base_url}/Project/{project_id}/doc/{doc_id}/download")
        resp.raise_for_status()
        return resp.text

    def write_doc(self, project_id: str, doc_id: str, content: str, user_id: str | None = None) -> dict:
        """Update doc content via document-updater internal API (requires docker exec)."""
        lines = content.splitlines()
        payload = json.dumps({
            "lines": lines,
            "source": "editor",
            "user_id": user_id,
            "undoing": False,
        })
        # Pass payload via env var to avoid shell escaping issues in the Node.js script
        node_script = (
            "const http=require('http');"
            "const data=process.env.OL_PAYLOAD;"
            "const opts=JSON.parse(process.env.OL_OPTS);"
            "const req=http.request({"
            "hostname:'localhost',port:3003,"
            "path:opts.path,method:'POST',"
            "headers:{'Content-Type':'application/json','Content-Length':Buffer.byteLength(data)}"
            "},res=>{"
            "let b='';res.on('data',d=>b+=d);res.on('end',()=>{"
            "process.stdout.write(JSON.stringify({status:res.statusCode,body:b}));"
            "});});"
            "req.on('error',e=>{process.stdout.write(JSON.stringify({error:e.message}));process.exit(1);});"
            "req.write(data);req.end();"
        )
        opts = json.dumps({"path": f"/project/{project_id}/doc/{doc_id}"})
        result = subprocess.run(
            ["docker", "exec", "-e", f"OL_PAYLOAD={payload}", "-e", f"OL_OPTS={opts}",
             self.container, "node", "-e", node_script],
            capture_output=True, text=True, timeout=15,
        )
        if result.returncode != 0:
            raise RuntimeError(f"docker exec failed: {result.stderr}")
        out = json.loads(result.stdout)
        if "error" in out:
            raise RuntimeError(f"document-updater error: {out['error']}")
        if out.get("status") not in (200, 204):
            raise RuntimeError(f"document-updater returned {out['status']}: {out.get('body')}")
        return json.loads(out["body"]) if out.get("body") else {}

    def create_doc(self, project_id: str, name: str, folder_id: str | None = None) -> dict:
        payload: dict = {"name": name}
        if folder_id:
            payload["parent_folder_id"] = folder_id
        return self._json("POST", f"/project/{project_id}/doc", json=payload)

    def delete_doc(self, project_id: str, doc_id: str) -> None:
        csrf = self._ensure_csrf()
        resp = self._http.delete(
            f"{self.base_url}/project/{project_id}/doc/{doc_id}",
            headers={"X-Csrf-Token": csrf},
        )
        if resp.status_code not in (200, 204):
            resp.raise_for_status()

    # ── Binary files ────────────────────────────────────────────────────────

    def read_file(self, project_id: str, file_id: str) -> bytes:
        resp = self._http.get(f"{self.base_url}/Project/{project_id}/file/{file_id}")
        resp.raise_for_status()
        return resp.content

    def upload_file(self, project_id: str, filename: str, content: bytes, folder_id: str | None = None) -> dict:
        csrf = self._ensure_csrf()
        params = {}
        if folder_id:
            params["folder_id"] = folder_id
        resp = self._http.post(
            f"{self.base_url}/Project/{project_id}/upload",
            files={"qqfile": (filename, content)},
            data={"qquuid": filename, "qqfilename": filename},
            params=params,
            headers={"X-Csrf-Token": csrf},
        )
        resp.raise_for_status()
        return resp.json()

    def delete_file(self, project_id: str, file_id: str) -> None:
        csrf = self._ensure_csrf()
        resp = self._http.delete(
            f"{self.base_url}/project/{project_id}/file/{file_id}",
            headers={"X-Csrf-Token": csrf},
        )
        if resp.status_code not in (200, 204):
            resp.raise_for_status()

    # ── Compile ─────────────────────────────────────────────────────────────

    def compile(self, project_id: str) -> dict:
        return self._json("POST", f"/project/{project_id}/compile", json={"check": "silent"})

    # ── User info ───────────────────────────────────────────────────────────

    def get_user_id(self) -> str | None:
        resp = self._http.get(f"{self.base_url}/project")
        m = re.search(r'name="ol-user_id" content="([^"]+)"', resp.text)
        return m.group(1) if m else None
