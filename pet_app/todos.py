"""Purple-crystal quick todo list and natural-language countdown parser."""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

from .config import TODOS_PATH, atomic_write_json, ensure_data_dir

_DURATION_RE = re.compile(
    r"^\s*(\d+(?:\.\d+)?)\s*(s|sec|秒钟|秒|m|min|分钟|分|h|hr|小时|时)\s+(.+?)\s*$",
    re.IGNORECASE,
)


def parse_todo_input(raw: str, now_ts: float | None = None) -> tuple[str, float | None]:
    """Parse inputs like '25m 写接口', '1.5h 看论文', '15分钟 喝水' into (text, due_ts)."""
    s = str(raw or "").strip()
    if not s:
        return "", None
    now = time.time() if now_ts is None else float(now_ts)
    m = _DURATION_RE.match(s)
    if m:
        val = float(m.group(1))
        unit = m.group(2).lower()
        body = m.group(3).strip()
        if not body:
            return s, None
        if unit in ("s", "sec", "秒", "秒钟"):
            sec = val
        elif unit in ("h", "hr", "小时", "时"):
            sec = val * 3600.0
        else:
            sec = val * 60.0
        sec = max(5.0, min(sec, 24 * 3600.0))
        return body, now + sec
    return s, None


class TodoManager:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or TODOS_PATH
        self.items: list[dict[str, Any]] = self._load()

    def _load(self) -> list[dict[str, Any]]:
        ensure_data_dir()
        if self.path.is_file():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(raw, list):
                    return [it for it in raw if isinstance(it, dict) and it.get("text")]
            except Exception:
                pass
        return []

    def reload(self) -> list[dict[str, Any]]:
        self.items = self._load()
        return self.items

    def save(self) -> None:
        ensure_data_dir()
        try:
            atomic_write_json(self.path, self.items)
        except Exception:
            pass

    def add(self, raw_text: str, now_ts: float | None = None) -> dict[str, Any] | None:
        text, due_ts = parse_todo_input(raw_text, now_ts=now_ts)
        if not text:
            return None
        now = time.time() if now_ts is None else float(now_ts)
        item: dict[str, Any] = {
            "id": uuid.uuid4().hex[:10],
            "text": text[:120],
            "done": False,
            "created_ts": now,
            "due_ts": due_ts,
            "alerted": False,
        }
        self.items.insert(0, item)
        self.save()
        return item

    def toggle_done(self, item_id: str) -> dict[str, Any] | None:
        for it in self.items:
            if it.get("id") == item_id:
                it["done"] = not bool(it.get("done", False))
                self.save()
                return it
        return None

    def delete(self, item_id: str) -> bool:
        before = len(self.items)
        self.items = [it for it in self.items if it.get("id") != item_id]
        if len(self.items) != before:
            self.save()
            return True
        return False

    def clear_done(self) -> int:
        before = len(self.items)
        self.items = [it for it in self.items if not it.get("done", False)]
        removed = before - len(self.items)
        if removed:
            self.save()
        return removed

    def pop_due_alerts(self, now_ts: float | None = None) -> list[dict[str, Any]]:
        now = time.time() if now_ts is None else float(now_ts)
        due: list[dict[str, Any]] = []
        changed = False
        for it in self.items:
            if it.get("done") or it.get("alerted"):
                continue
            due_ts = it.get("due_ts")
            if isinstance(due_ts, (int, float)) and due_ts <= now:
                it["alerted"] = True
                due.append(it)
                changed = True
        if changed:
            self.save()
        return due

    def next_active_countdown(self, now_ts: float | None = None) -> tuple[str, int] | None:
        now = time.time() if now_ts is None else float(now_ts)
        best: tuple[float, str] | None = None
        for it in self.items:
            if it.get("done") or it.get("alerted"):
                continue
            due_ts = it.get("due_ts")
            if isinstance(due_ts, (int, float)) and due_ts > now:
                if best is None or due_ts < best[0]:
                    best = (due_ts, str(it.get("text") or ""))
        if best is None:
            return None
        return best[1], max(0, int(best[0] - now))

    def next_open_todo(self) -> dict[str, Any] | None:
        for it in self.items:
            if not it.get("done"):
                return it
        return None
