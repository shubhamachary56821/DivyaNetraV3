"""Local SQLite store for registered people, visits and events. No images."""
from __future__ import annotations

import csv
import sqlite3
import threading
import time
from pathlib import Path

import numpy as np

VISIT_GAP = 60  # seconds away before a new visit starts
SCHEMA = """
CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, code TEXT UNIQUE NOT NULL,
  name TEXT NOT NULL, role TEXT NOT NULL, consent_at REAL NOT NULL);
CREATE TABLE IF NOT EXISTS embeddings(person_id INTEGER NOT NULL
  REFERENCES people(id) ON DELETE CASCADE, vec BLOB NOT NULL);
CREATE TABLE IF NOT EXISTS visits(id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL
  REFERENCES people(id) ON DELETE CASCADE, first_seen REAL, last_seen REAL);
CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, ts REAL, kind TEXT,
  person_id INTEGER REFERENCES people(id) ON DELETE CASCADE, detail TEXT);
CREATE TABLE IF NOT EXISTS fingers(slot INTEGER PRIMARY KEY, person_id INTEGER NOT NULL
  REFERENCES people(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS lab_log(id INTEGER PRIMARY KEY, ts REAL NOT NULL, direction TEXT,
  person_id INTEGER NOT NULL REFERENCES people(id) ON DELETE CASCADE);
CREATE TABLE IF NOT EXISTS tasks(id INTEGER PRIMARY KEY, person_id INTEGER NOT NULL
  REFERENCES people(id) ON DELETE CASCADE, title TEXT, due TEXT, repo TEXT, url TEXT,
  gh_user TEXT, status TEXT DEFAULT 'pending', commits INTEGER DEFAULT 0);
"""


def _safe_cell(text: str) -> str:  # stop spreadsheet formula injection
    return "'" + text if text[:1] in "=+-@" else text


class Registry:
    def __init__(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute("PRAGMA foreign_keys=ON")
        self._db.execute("PRAGMA secure_delete=ON")
        self._db.executescript(SCHEMA)
        path.chmod(0o600)  # face data is private
        self._gallery = None
        self.listener = None  # called as (kind, detail, person)

    def add_person(self, name, code, role, vectors) -> int:
        with self._lock, self._db:
            cur = self._db.execute(
                "INSERT INTO people(code,name,role,consent_at) VALUES(?,?,?,?)",
                (code, name, role, time.time()))
            self._db.executemany("INSERT INTO embeddings VALUES(?,?)", [
                (cur.lastrowid, np.asarray(v, np.float32).tobytes()) for v in vectors])
            self._gallery = None
            return cur.lastrowid

    def code_exists(self, code: str) -> bool:
        with self._lock:
            return bool(self._db.execute(
                "SELECT 1 FROM people WHERE code=?", (code,)).fetchone())

    def delete_person(self, person_id: int) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM people WHERE id=?", (person_id,))
            self._gallery = None

    def people(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id,name,code,role FROM people ORDER BY name").fetchall()
        return [dict(zip(("id", "name", "code", "role"), r)) for r in rows]

    def match(self, vector, threshold=0.363, margin=0.05):
        """Return (person dict or None, best score). Vectors are unit length."""
        with self._lock:
            if self._gallery is None:
                people = {p["id"]: p for p in self.people()}
                rows = self._db.execute("SELECT person_id,vec FROM embeddings").fetchall()
                self._gallery = [(people[i], np.frombuffer(v, np.float32)) for i, v in rows]
            best: dict[int, tuple] = {}
            for person, stored in self._gallery:
                score = float(np.dot(vector, stored))
                if score > best.get(person["id"], (-2,))[0]:
                    best[person["id"]] = (score, person)
        ranked = sorted(best.values(), key=lambda item: item[0], reverse=True)
        if not ranked or ranked[0][0] < threshold:
            return None, ranked[0][0] if ranked else 0.0
        if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < margin:
            return None, ranked[0][0]  # too close to call
        return ranked[0][1], ranked[0][0]

    def seen(self, person_id: int, now: float) -> None:
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT id,last_seen FROM visits WHERE person_id=? ORDER BY id DESC LIMIT 1",
                (person_id,)).fetchone()
            if row and now - row[1] <= VISIT_GAP:
                self._db.execute("UPDATE visits SET last_seen=? WHERE id=?", (now, row[0]))
            else:
                self._db.execute("INSERT INTO visits(person_id,first_seen,last_seen) VALUES(?,?,?)",
                                 (person_id, now, now))

    def lab_toggle(self, person_id: int, now: float) -> str:
        """Record IN or OUT. A scan on a new day always starts as IN."""
        with self._lock, self._db:
            row = self._db.execute(
                "SELECT direction,ts FROM lab_log WHERE person_id=? ORDER BY id DESC LIMIT 1",
                (person_id,)).fetchone()
            today = time.localtime(now)[:3]
            out = row and row[0] == "IN" and time.localtime(row[1])[:3] == today
            direction = "OUT" if out else "IN"
            self._db.execute("INSERT INTO lab_log(ts,direction,person_id) VALUES(?,?,?)",
                             (now, direction, person_id))
        return direction

    def lab_inside(self, now: float) -> list[list[str]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT p.name,l.direction,l.ts FROM lab_log l JOIN people p ON p.id=l.person_id "
                "WHERE l.id IN (SELECT MAX(id) FROM lab_log GROUP BY person_id) "
                "ORDER BY l.ts").fetchall()
        today = time.localtime(now)[:3]
        return [[name, time.strftime("since %H:%M", time.localtime(ts))]
                for name, direction, ts in rows
                if direction == "IN" and time.localtime(ts)[:3] == today]

    def link_finger(self, slot, person_id) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT OR REPLACE INTO fingers(slot,person_id) VALUES(?,?)",
                             (slot, person_id))

    def finger_slots(self, person_id) -> list[int]:
        with self._lock:
            rows = self._db.execute("SELECT slot FROM fingers WHERE person_id=?",
                                    (person_id,)).fetchall()
        return [row[0] for row in rows]

    def finger_owner(self, slot):
        with self._lock:
            row = self._db.execute("SELECT person_id FROM fingers WHERE slot=?",
                                   (slot,)).fetchone()
        return next((p for p in self.people() if row and p["id"] == row[0]), None)

    def add_task(self, person_id, title, due, repo, url, gh_user) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO tasks(person_id,title,due,repo,url,gh_user) VALUES(?,?,?,?,?,?)",
                (person_id, title, due, repo, url, gh_user))

    def tasks(self) -> list[dict]:
        keys = ("id", "person_id", "name", "title", "due", "repo", "url", "status", "commits")
        with self._lock:
            rows = self._db.execute(
                "SELECT t.id,p.id,p.name,t.title,t.due,t.repo,t.url,t.status,t.commits "
                "FROM tasks t JOIN people p ON p.id=t.person_id ORDER BY t.id DESC").fetchall()
        return [dict(zip(keys, row)) for row in rows]

    def update_task(self, task_id, status, commits) -> None:
        with self._lock, self._db:
            self._db.execute("UPDATE tasks SET status=?, commits=? WHERE id=?",
                             (status, commits, task_id))

    def event(self, kind: str, detail: str, person_id=None) -> None:
        with self._lock, self._db:
            self._db.execute("INSERT INTO events(ts,kind,person_id,detail) VALUES(?,?,?,?)",
                             (time.time(), kind, person_id, detail))
        if self.listener:
            person = next((p for p in self.people() if p["id"] == person_id), None)
            if person:
                person["tasks"] = [t["title"] for t in self.tasks()
                                   if t["person_id"] == person_id
                                   and t["status"] in ("pending", "overdue")]
            self.listener(kind, detail, person)

    def recent_events(self, limit=12) -> list[list]:
        with self._lock:
            rows = self._db.execute(
                "SELECT ts,kind,detail FROM events ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        return [[time.strftime("%H:%M:%S", time.localtime(t)), k, d] for t, k, d in rows]

    def export_visits(self, folder: Path) -> Path:
        with self._lock:
            rows = self._db.execute(
                "SELECT p.code,p.name,p.role,v.first_seen,v.last_seen FROM visits v "
                "JOIN people p ON p.id=v.person_id ORDER BY v.first_seen").fetchall()
        path = folder / f"attendance-{time.strftime('%Y%m%d-%H%M%S')}.csv"
        stamp = lambda t: time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t))
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "name", "role", "first_seen", "last_seen", "minutes_in_view"])
            for code, name, role, first, last in rows:
                writer.writerow([_safe_cell(code), _safe_cell(name), role, stamp(first),
                                 stamp(last), round((last - first) / 60, 1)])
        path.chmod(0o600)
        self._export_lab(folder / path.name.replace("attendance", "lab-inout"))
        return path

    def _export_lab(self, path: Path) -> None:
        with self._lock:
            rows = self._db.execute(
                "SELECT p.code,p.name,p.role,l.direction,l.ts FROM lab_log l "
                "JOIN people p ON p.id=l.person_id ORDER BY l.id").fetchall()
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.writer(handle)
            writer.writerow(["id", "name", "role", "direction", "time"])
            for code, name, role, direction, ts in rows:
                writer.writerow([_safe_cell(code), _safe_cell(name), role, direction,
                                 time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(ts))])
        path.chmod(0o600)
