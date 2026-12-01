# -*- coding: utf-8 -*-
"""插件数据目录。"""

from __future__ import annotations

from pathlib import Path

from astrbot.core.utils.astrbot_path import get_astrbot_data_path

PLUGIN_NAME = "astrbot_plugin_group_moderation"


def plugin_data_dir() -> Path:
    path = Path(get_astrbot_data_path()) / "plugin_data" / PLUGIN_NAME
    path.mkdir(parents=True, exist_ok=True)
    return path


def rules_dir(group_id: str | None = None) -> Path:
    base = plugin_data_dir() / "rules"
    if group_id:
        base = base / str(group_id)
    base.mkdir(parents=True, exist_ok=True)
    return base


def sensitive_words_path(group_id: str | None = None) -> Path:
    if group_id:
        p = rules_dir(group_id) / "sensitive_words.txt"
        if p.exists():
            return p
    return plugin_data_dir() / "sensitive_words.txt"


def group_rules_text_path(group_id: str) -> Path:
    return rules_dir(group_id) / "rules.txt"
