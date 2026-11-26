"""Tiny stdlib-only client so any script can report what its agent is doing.

Example:

    from city.client import AgentOSClient
    oracle = AgentOSClient(agent="Oracle", role="Research")
    oracle.register()
    oracle.read("system/orchestrator.md")
    oracle.write("notes/plan.md", message="Drafted the plan")

It works from any Python environment (Ollama, OpenAI-compatible scripts, CLI
agents) because it uses only urllib. Copy this file if the project is not on
the path.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any


class AgentOSError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


class AgentOSClient:
    def __init__(
        self,
        agent: str,
        base_url: str = "http://127.0.0.1:8000",
        token: str | None = None,
        role: str = "",
        color: str | None = None,
        timeout: float = 5.0,
    ):
        self.agent_name = agent
        self.role = role
        self.color = color
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout
        self.slug: str | None = None  # filled in by register()

    # ----- setup ----------------------------------------------------

    def register(self) -> dict[str, Any]:
        body = {"name": self.agent_name, "role": self.role}
        if self.color:
            body["color"] = self.color
        data = self._request("POST", "/api/agents/", body)
        self.slug = data["agent"]["slug"]
        return data

    # ----- reporting ------------------------------------------------

    def move(self, path: str, message: str = "", status: str | None = None) -> dict[str, Any]:
        return self.report("move", path=path, message=message, status=status)

    def read(self, path: str, message: str = "") -> dict[str, Any]:
        return self.report("read", path=path, message=message)

    def write(self, path: str, message: str = "") -> dict[str, Any]:
        return self.report("write", path=path, message=message)

    def execute(self, path: str, message: str = "") -> dict[str, Any]:
        return self.report("execute", path=path, message=message)

    def error(self, path: str | None = None, message: str = "") -> dict[str, Any]:
        return self.report("error", path=path, message=message)

    def set_status(self, status: str, message: str = "") -> dict[str, Any]:
        return self.report("status", status=status, message=message)

    def note(self, message: str, path: str | None = None) -> dict[str, Any]:
        return self.report("note", path=path, message=message)

    def report(
        self,
        action: str,
        path: str | None = None,
        status: str | None = None,
        message: str = "",
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self.slug is None:
            self.register()
        body: dict[str, Any] = {"action": action, "message": message}
        if path:
            body["path"] = path
        if status:
            body["status"] = status
        if payload:
            body["payload"] = payload
        return self._request("POST", f"/api/agents/{self.slug}/report/", body)

    def graph(self) -> dict[str, Any]:
        return self._request("GET", "/api/graph/")

    # ----- transport ------------------------------------------------

    def _request(self, method: str, route: str, body: dict[str, Any] | None = None) -> dict[str, Any]:
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(self.base_url + route, data=data, method=method)
        req.add_header("Accept", "application/json")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                return json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            try:
                message = json.loads(exc.read()).get("error", exc.reason)
            except (ValueError, AttributeError):
                message = exc.reason
            raise AgentOSError(exc.code, str(message)) from None
        except urllib.error.URLError as exc:
            # Server not running or unreachable: status 0 means no HTTP response.
            raise AgentOSError(0, f"cannot reach {self.base_url} ({exc.reason})") from None
