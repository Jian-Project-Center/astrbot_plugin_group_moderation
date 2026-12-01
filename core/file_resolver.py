# -*- coding: utf-8 -*-
"""从 OneBot 消息中解析/下载群规文件。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
import astrbot.api.message_components as Comp

from .paths import plugin_data_dir
from .rules_import import SUPPORTED_SUFFIXES


def _suffix_ok(name: str) -> bool:
    return Path(name).suffix.lower() in SUPPORTED_SUFFIXES


def _guess_name(seg: Any, fallback: str = "rules.bin") -> str:
    for attr in ("name", "file_name", "filename", "file"):
        v = getattr(seg, attr, None)
        if isinstance(v, str) and v.strip() and not v.startswith("http"):
            base = Path(v.strip()).name
            if base:
                return base
    return fallback


async def _download(url: str, dest: Path) -> Path:
    async with httpx.AsyncClient(timeout=60, follow_redirects=True) as client:
        r = await client.get(url)
        r.raise_for_status()
        dest.write_bytes(r.content)
    return dest


def _iter_segments(event: AstrMessageEvent) -> list[Any]:
    segs = list(event.message_obj.message or [])
    # 尝试引用消息（若适配器填入 raw_message）
    raw = event.message_obj.raw_message
    if isinstance(raw, dict):
        reply = None
        # OneBot：message 里 Reply，或 raw 里 reply 字段
        for s in segs:
            if isinstance(s, Comp.Reply) or s.__class__.__name__ == "Reply":
                reply = s
                break
        if reply is not None:
            # 部分实现把被引用内容挂在 reply 上；否则只能靠 file 段
            pass
    return segs


async def resolve_rules_file(event: AstrMessageEvent) -> Path | None:
    """从当前消息解析群规文件，返回本地路径。"""
    tmp_dir = plugin_data_dir() / "tmp_import"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    segs = _iter_segments(event)

    # 1) 本地 File 段
    for seg in segs:
        if isinstance(seg, Comp.File) or seg.__class__.__name__ == "File":
            for attr in ("file", "path", "url"):
                v = getattr(seg, attr, None)
                if not v:
                    continue
                s = str(v)
                p = Path(s)
                if p.exists() and p.is_file() and _suffix_ok(p.name):
                    return p
                if s.startswith("http://") or s.startswith("https://"):
                    name = _guess_name(seg)
                    if not _suffix_ok(name):
                        # 从 URL path 猜
                        path_name = Path(urlparse(s).path).name
                        name = path_name if _suffix_ok(path_name) else name
                    if not _suffix_ok(name):
                        continue
                    dest = tmp_dir / name
                    try:
                        return await _download(s, dest)
                    except Exception as e:
                        logger.warning(f"[群聊审核] 下载文件失败: {e}")

    # 2) 纯文本里的 http(s) 链接
    text = event.message_str or ""
    for m in re.finditer(r"https?://\S+", text):
        url = m.group(0).rstrip(")>]}>\"'")
        name = Path(urlparse(url).path).name or "rules.bin"
        if not _suffix_ok(name):
            continue
        dest = tmp_dir / name
        try:
            return await _download(url, dest)
        except Exception as e:
            logger.warning(f"[群聊审核] 下载链接失败: {e}")

    # 3) OneBot get_file（file_id）
    if event.get_platform_name() == "aiocqhttp":
        try:
            from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
                AiocqhttpMessageEvent,
            )

            if isinstance(event, AiocqhttpMessageEvent):
                for seg in segs:
                    file_id = getattr(seg, "file_id", None) or getattr(seg, "id", None)
                    name = _guess_name(seg)
                    if not file_id:
                        # 某些实现 file 字段是 file_id
                        fid = getattr(seg, "file", None)
                        if isinstance(fid, str) and not Path(fid).exists() and not fid.startswith("http"):
                            file_id = fid
                    if not file_id:
                        continue
                    if not _suffix_ok(name):
                        # 仍尝试拉取，稍后用后缀校验
                        pass
                    try:
                        ret = await event.bot.api.call_action(
                            "get_file", file_id=str(file_id)
                        )
                    except Exception:
                        try:
                            ret = await event.bot.api.call_action(
                                "get_file", file=str(file_id)
                            )
                        except Exception as e:
                            logger.warning(f"[群聊审核] get_file 失败: {e}")
                            continue
                    if not isinstance(ret, dict):
                        continue
                    local = ret.get("file") or ret.get("url") or ret.get("file_path")
                    if not local:
                        continue
                    p = Path(str(local))
                    if p.exists() and _suffix_ok(p.name or name):
                        return p
                    if str(local).startswith("http"):
                        n = name if _suffix_ok(name) else Path(urlparse(str(local)).path).name
                        if _suffix_ok(n):
                            return await _download(str(local), tmp_dir / n)
        except Exception as e:
            logger.warning(f"[群聊审核] 解析 OneBot 文件失败: {e}")

    return None
