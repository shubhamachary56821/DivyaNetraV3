"""Small GitHub REST client: create a task repository, invite, count commits."""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from pathlib import Path

from notify import load_env

API = "https://api.github.com"


class GitHubError(Exception):
    pass


def repo_name(code: str, title: str, stamp: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{code}-{title}".lower()).strip("-")
    return f"dn-{slug[:60].strip('-')}-{stamp}"


class GitHub:
    def __init__(self, env_path: Path, send=None) -> None:
        self.env_path = env_path
        self._send = send or self._http

    def _http(self, method, path, body=None):
        token = load_env(self.env_path).get("GITHUB_TOKEN", "")
        if not token:
            raise GitHubError("GITHUB_TOKEN is missing in .env")
        request = urllib.request.Request(
            API + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {token}",
                     "Accept": "application/vnd.github+json",
                     "User-Agent": "DivyaNetra"})
        try:
            with urllib.request.urlopen(request, timeout=20) as reply:
                text = reply.read()
                return json.loads(text) if text else {}
        except urllib.error.HTTPError as error:
            hint = {401: "token rejected", 403: "token lacks permission",
                    404: "not found", 422: "name already used or invalid"}
            raise GitHubError(f"GitHub {error.code}: {hint.get(error.code, 'request failed')}")
        except (urllib.error.URLError, TimeoutError):
            raise GitHubError("Cannot reach GitHub")

    def create_repo(self, name: str, description: str) -> dict:
        data = self._send("POST", "/user/repos", {
            "name": name, "description": description[:300],
            "private": True, "auto_init": True})
        return {"repo": data["full_name"], "url": data["html_url"]}

    def invite(self, repo: str, user: str) -> None:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", user):
            raise GitHubError("That is not a valid GitHub username")
        self._send("PUT", f"/repos/{repo}/collaborators/{user}", {"permission": "push"})

    def submissions(self, repo: str) -> list[str]:
        """Commit dates, newest first, excluding the repository owner's."""
        owner = repo.split("/")[0].lower()
        commits = self._send("GET", f"/repos/{repo}/commits?per_page=100")
        dates = []
        for item in commits:
            author = (item.get("author") or {}).get("login", "").lower()
            if author == owner or item["commit"]["message"] == "Initial commit":
                continue
            dates.append(item["commit"]["committer"]["date"])
        return dates
