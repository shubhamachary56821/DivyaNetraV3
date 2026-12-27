"""Sends selected events to Telegram from a background thread. Off by default."""
from __future__ import annotations

import json
import queue
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

TITLES = {"ARRIVED": "Arrived", "LEFT": "Left", "REVIEW": "Needs review",
          "ENTRY": "Entered the lab", "EXIT": "Left the lab",
          "STOOD UP": "Stood up", "SAT DOWN": "Sat down", "HAND UP": "Hand raised",
          "REGISTERED": "Registered",
          "SPOOF": "Possible photo or screen"}


def load_env(path: Path) -> dict:
    values = {}
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            key, sep, value = line.partition("=")
            if sep and not key.lstrip().startswith("#"):
                values[key.strip()] = value.strip().strip("\"'")
    except OSError:
        pass
    return values


def format_message(kind: str, detail: str, person: dict | None, now: float) -> str:
    lines = [f"DivyaNetra: {TITLES[kind]}"]
    if person:
        lines += [f"Name: {person['name']}", f"ID: {person['code']}",
                  f"Role: {person['role']}"]
        if " @ " in detail:
            lines.append("Camera: " + detail.rsplit(" @ ", 1)[1])
        if person.get("tasks") and kind == "ARRIVED":
            lines.append("Pending tasks: " + ", ".join(person["tasks"]))
    else:
        lines.append(detail)
    lines.append(time.strftime("Time: %d %b %Y, %H:%M:%S", time.localtime(now)))
    return "\n".join(lines)


class Telegram:
    def __init__(self, env_path: Path, send=None, pause=1.2) -> None:
        self.env_path, self.pause = env_path, pause
        self.enabled = False
        self.status = "Telegram off"
        self._send = send or self._post
        self._queue: queue.Queue = queue.Queue(maxsize=50)
        self._token = self._chat = ""
        threading.Thread(target=self._run, daemon=True).start()

    def set_enabled(self, on: bool) -> None:
        env = load_env(self.env_path)
        self._token = env.get("TELEGRAM_BOT_TOKEN", "")
        self._chat = env.get("TELEGRAM_CHAT_ID", "")
        self.enabled = bool(on and self._token and self._chat)
        if on and not self.enabled:
            self.status = "Telegram: token or chat ID missing in .env"
        elif self.enabled:
            self.status = "Telegram on"
            self._put("DivyaNetra: alerts switched on")
        else:
            self.status = "Telegram off"
            while not self._queue.empty():
                self._queue.get_nowait()

    def event(self, kind: str, detail: str, person: dict | None) -> None:
        if self.enabled and kind in TITLES:
            self._put(format_message(kind, detail, person, time.time()))

    def send(self, text: str) -> None:
        if self.enabled:
            self._put(text)

    def _put(self, text: str) -> None:
        try:
            self._queue.put_nowait(text)  # never block the camera
        except queue.Full:
            self.status = "Telegram: queue full, message dropped"

    def _post(self, text: str) -> None:
        data = urllib.parse.urlencode({"chat_id": self._chat, "text": text}).encode()
        url = f"https://api.telegram.org/bot{self._token}/sendMessage"
        with urllib.request.urlopen(url, data=data, timeout=10) as reply:
            if not json.load(reply).get("ok"):
                raise RuntimeError("rejected")

    def _run(self) -> None:
        while True:
            text = self._queue.get()
            if not self.enabled:
                continue
            try:
                self._send(text)
                self.status = "Telegram: last message sent"
            except urllib.error.HTTPError as error:  # never show the URL or token
                self.status = f"Telegram error: HTTP {error.code}"
            except Exception as error:
                self.status = f"Telegram error: {type(error).__name__}"
            time.sleep(self.pause)
