# -*- coding: utf-8 -*-
"""敏感词读写。"""

from __future__ import annotations

from pathlib import Path

from .paths import plugin_data_dir, rules_dir, sensitive_words_path


def _read_words(path: Path) -> list[str]:
    if not path.exists():
        return []
    out: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            out.append(s)
    return out


def list_words(group_id: str | None = None) -> list[str]:
    global_words = _read_words(plugin_data_dir() / "sensitive_words.txt")
    if not group_id:
        return global_words
    group_path = rules_dir(group_id) / "sensitive_words.txt"
    group_words = _read_words(group_path) if group_path.exists() else []
    return list(dict.fromkeys([*global_words, *group_words]))


def add_words(words: list[str], group_id: str | None = None) -> tuple[int, Path]:
    if group_id:
        path = rules_dir(group_id) / "sensitive_words.txt"
    else:
        path = sensitive_words_path()
    existing = set(_read_words(path))
    added = 0
    lines: list[str] = []
    if path.exists():
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    else:
        lines = ["# 敏感词库（一行一个）"]
    for w in words:
        w = w.strip()
        if not w or w.startswith("#"):
            continue
        if w in existing:
            continue
        lines.append(w)
        existing.add(w)
        added += 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return added, path


def remove_words(words: list[str], group_id: str | None = None) -> tuple[int, Path]:
    if group_id:
        path = rules_dir(group_id) / "sensitive_words.txt"
        if not path.exists():
            path = sensitive_words_path()
    else:
        path = sensitive_words_path()
    if not path.exists():
        return 0, path
    remove_set = {w.strip() for w in words if w.strip()}
    kept: list[str] = []
    removed = 0
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s and not s.startswith("#") and s in remove_set:
            removed += 1
            continue
        kept.append(line)
    path.write_text("\n".join(kept).rstrip() + "\n", encoding="utf-8")
    return removed, path
