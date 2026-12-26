"""Assign tasks to registered students and check their repositories."""
from __future__ import annotations

import time
from datetime import date, datetime

from github import GitHubError, repo_name


class Tasks:
    def __init__(self, registry, github, telegram=None) -> None:
        self.registry, self.github, self.telegram = registry, github, telegram

    def assign(self, person_id, title, due, user="") -> dict:
        title = " ".join(str(title).split())[:80]
        due, user = str(due).strip(), str(user).strip().lstrip("@")
        person = next((p for p in self.registry.people() if p["id"] == int(person_id)), None)
        if not person or person["role"] != "student":
            return {"ok": False, "message": "Choose a registered student."}
        if not title:
            return {"ok": False, "message": "Enter a task title."}
        try:
            if date.fromisoformat(due) < date.today():
                return {"ok": False, "message": "The deadline is in the past."}
        except ValueError:
            return {"ok": False, "message": "Deadline must be YYYY-MM-DD."}
        try:
            made = self.github.create_repo(
                repo_name(person["code"], title, time.strftime("%m%d%H%M")),
                f"{title} | {person['code']} | due {due}")
        except GitHubError as error:
            return {"ok": False, "message": str(error)}
        note = "No GitHub username given: add the student on GitHub yourself."
        if user:
            try:
                self.github.invite(made["repo"], user)
                note = f"Invite sent to {user}. They must accept it before pushing."
            except GitHubError as error:
                note = f"Repository made, but the invite failed. {error}"
        self.registry.add_task(person["id"], title, due, made["repo"], made["url"], user)
        self.registry.event("TASK", f"{person['name']}: {title}")
        if self.telegram:
            self.telegram.send("\n".join([
                "DivyaNetra: New task", f"Student: {person['name']} ({person['code']})",
                f"Task: {title}", f"Deadline: {due}", f"Repository: {made['url']}",
                f"Accept the invite: {made['url']}/invitations" if user else
                "Access has not been granted yet."]))
        return {"ok": True, "message": f"Task assigned. {note}"}

    def check(self, task_id) -> dict:
        task = next((t for t in self.registry.tasks() if t["id"] == int(task_id)), None)
        if not task:
            return {"ok": False, "message": "Task not found."}
        try:
            dates = self.github.submissions(task["repo"])
        except GitHubError as error:
            return {"ok": False, "message": str(error)}
        status = "pending"
        if dates:
            newest = datetime.fromisoformat(dates[0].replace("Z", "+00:00")).astimezone().date()
            status = "late" if newest.isoformat() > task["due"] else "submitted"
        elif date.today().isoformat() > task["due"]:
            status = "overdue"
        self.registry.update_task(task["id"], status, len(dates))
        return {"ok": True, "message": f"{task['title']}: {status}, {len(dates)} commit(s)."}
