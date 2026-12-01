# -*- coding: utf-8 -*-
"""违规计数（按群+用户，时间窗口）。"""

from __future__ import annotations

import json
import time
from pathlib import Path

from .paths import plugin_data_dir


class ViolationStore:
    def __init__(self) -> None:
        self.path = plugin_data_dir() / "violations.json"
        self._data: dict[str, list[float]] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            self._data = {}
            return
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                self._data = {
                    str(k): [float(x) for x in v]
                    for k, v in raw.items()
                    if isinstance(v, list)
                }
            else:
                self._data = {}
        except Exception:
            self._data = {}

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(
            json.dumps(self._data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    @staticmethod
    def _key(group_id: str, user_id: str) -> str:
        return f"{group_id}:{user_id}"

    def add(self, group_id: str, user_id: str, *, window_seconds: int) -> int:
        now = time.time()
        key = self._key(group_id, user_id)
        cutoff = now - max(1, int(window_seconds))
        items = [t for t in self._data.get(key, []) if t >= cutoff]
        items.append(now)
        self._data[key] = items
        self._save()
        return len(items)

    def count(self, group_id: str, user_id: str, *, window_seconds: int) -> int:
        now = time.time()
        key = self._key(group_id, user_id)
        cutoff = now - max(1, int(window_seconds))
        items = [t for t in self._data.get(key, []) if t >= cutoff]
        self._data[key] = items
        return len(items)

    def clear_user(self, group_id: str, user_id: str) -> None:
        self._data.pop(self._key(group_id, user_id), None)
        self._save()

    def list_entries(self, *, window_seconds: int = 3600, limit: int = 100) -> list[dict]:
        """返回窗口内仍有效的违规条目，按最近时间倒序。"""
        self._load()
        now = time.time()
        cutoff = now - max(1, int(window_seconds))
        rows: list[dict] = []
        dirty = False
        for key, times in list(self._data.items()):
            kept = [t for t in times if t >= cutoff]
            if len(kept) != len(times):
                dirty = True
                if kept:
                    self._data[key] = kept
                else:
                    self._data.pop(key, None)
                    continue
            if not kept:
                continue
            if ":" not in key:
                continue
            group_id, user_id = key.split(":", 1)
            rows.append(
                {
                    "group_id": group_id,
                    "user_id": user_id,
                    "count": len(kept),
                    "last_ts": max(kept),
                }
            )
        if dirty:
            self._save()
        rows.sort(key=lambda r: r["last_ts"], reverse=True)
        return rows[: max(1, int(limit))]
