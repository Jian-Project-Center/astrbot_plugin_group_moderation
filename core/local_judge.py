# -*- coding: utf-8 -*-
"""本地判定：敏感词 + 群规关键词。"""

from __future__ import annotations

import re
from pathlib import Path

from astrbot.api import logger

from .paths import group_rules_text_path, sensitive_words_path
from .types import JudgeResult


def _load_word_list(path: Path) -> list[str]:
    if not path.exists():
        return []
    words: list[str] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        words.append(s)
    return words


def _extract_rule_keywords(rules_text: str) -> list[str]:
    """从群规中弱提取「禁止/不准/严禁」后的短语。"""
    if not rules_text.strip():
        return []
    keywords: list[str] = []
    patterns = [
        re.compile(r"(?:禁止|不准|严禁|不得|勿)\s*([^\n。；;，,]{2,40})"),
        re.compile(r"^\s*\d+[\.、\)]\s*(.+)$", re.MULTILINE),
    ]
    for pat in patterns:
        for m in pat.finditer(rules_text):
            frag = m.group(1).strip()
            frag = re.sub(r"^[（(].*?[）)]", "", frag).strip()
            if 2 <= len(frag) <= 40:
                keywords.append(frag)
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for k in keywords:
        if k not in seen:
            seen.add(k)
            out.append(k)
    return out[:80]


class LocalJudge:
    def __init__(self, config: dict) -> None:
        self.config = config or {}
        self._global_words: list[str] = []
        self._group_words: dict[str, list[str]] = {}
        self._group_rule_kw: dict[str, list[str]] = {}
        self.reload()

    def reload(self) -> None:
        self._global_words = _load_word_list(sensitive_words_path())
        self._group_words.clear()
        self._group_rule_kw.clear()
        logger.info(
            f"[群聊审核] 本地词库已加载，全局敏感词 {len(self._global_words)} 条"
        )

    def _words_for_group(self, group_id: str) -> list[str]:
        if group_id not in self._group_words:
            extra = _load_word_list(sensitive_words_path(group_id))
            # 群级文件存在时与全局部合并
            merged = list(dict.fromkeys([*self._global_words, *extra]))
            self._group_words[group_id] = merged
        return self._group_words[group_id]

    def _rule_keywords(self, group_id: str) -> list[str]:
        if group_id not in self._group_rule_kw:
            path = group_rules_text_path(group_id)
            text = path.read_text(encoding="utf-8") if path.exists() else ""
            self._group_rule_kw[group_id] = _extract_rule_keywords(text)
        return self._group_rule_kw[group_id]

    def invalidate_group(self, group_id: str) -> None:
        self._group_words.pop(group_id, None)
        self._group_rule_kw.pop(group_id, None)

    def judge(self, group_id: str, text: str) -> JudgeResult:
        local_cfg = self.config.get("local", {}) or {}
        if not text or not text.strip():
            return JudgeResult(source="local")

        hay = text
        if local_cfg.get("case_insensitive", True):
            hay = text.casefold()

        matched: list[str] = []

        if local_cfg.get("enable_sensitive_words", True):
            for w in self._words_for_group(group_id):
                needle = w.casefold() if local_cfg.get("case_insensitive", True) else w
                if needle and needle in hay:
                    matched.append(w)

        if local_cfg.get("enable_rules_match", True):
            for kw in self._rule_keywords(group_id):
                needle = kw.casefold() if local_cfg.get("case_insensitive", True) else kw
                # 过短关键词易误伤，跳过
                if len(needle) < 2:
                    continue
                if needle in hay:
                    matched.append(f"规则:{kw}")

        if matched:
            # 去重
            uniq = list(dict.fromkeys(matched))
            return JudgeResult(
                violate=True,
                reason="命中：" + "、".join(uniq[:5]),
                action="delete",
                source="local",
                matched=uniq,
            )
        return JudgeResult(violate=False, source="local")
