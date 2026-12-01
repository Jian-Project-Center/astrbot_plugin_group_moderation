# -*- coding: utf-8 -*-
"""敏感词读写。"""

from __future__ import annotations

from pathlib import Path

from .paths import sensitive_words_path


def list_words(group_id: str | None = None) -> list[str]:
    path = sensitive_words_path(group_id)
    if not path.exists():
        # 回退全局
        path = sensitive_words_path()
    if not path.exists():
        return []
    out: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if s and not s.startswith("#"):
            out.append(s)
    return out


def add_words(words: list[str], group_id: str | None = None) -> tuple[int, Path]:
    path = sensitive_words_path(group_id) if group_id else sensitive_words_path()
    # 群级：若用 group 路径但文件不存在，写到群目录
    if group_id:
        from .paths import rules_dir

        path = rules_dir(group_id) / "sensitive_words.txt"
    existing = set(list_words(group_id))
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
    path = sensitive_words_path(group_id) if group_id else sensitive_words_path()
    if group_id:
        from .paths import rules_dir

        gp = rules_dir(group_id) / "sensitive_words.txt"
        if gp.exists():
            path = gp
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
