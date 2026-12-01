# -*- coding: utf-8 -*-
"""从 OneBot 消息中解析/下载群规文件（含引用消息）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from .paths import plugin_data_dir
from .rules_import import SUPPORTED_SUFFIXES


def _suffix_ok(name: str) -> bool:
    return Path(name).suffix.lower() in SUPPORTED_SUFFIXES


def _guess_name(obj: Any, fallback: str = "rules.bin") -> str:
    if isinstance(obj, dict):
        for key in ("name", "file_name", "filename", "file"):
            v = obj.get(key)
            if isinstance(v, str) and v.strip() and not v.startswith("http"):
                base = Path(v.strip()).name
                if base:
                    return base
        return fallback
    for attr in ("name", "file_name", "filename", "file"):
        v = getattr(obj, attr, None)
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


def _collect_reply_ids(event: AstrMessageEvent) -> list[str]:
    ids: list[str] = []
    for seg in event.message_obj.message or []:
        if isinstance(seg, Comp.Reply) or seg.__class__.__name__ == "Reply":
            for attr in ("id", "message_id", "reply_id"):
                v = getattr(seg, attr, None)
                if v is not None and str(v).strip():
                    ids.append(str(v).strip())
                    break
    raw = event.message_obj.raw_message
    if isinstance(raw, dict):
        # OneBot v11: message 数组里 type=reply
        msg = raw.get("message")
        if isinstance(msg, list):
            for item in msg:
                if isinstance(item, dict) and item.get("type") == "reply":
                    data = item.get("data") or {}
                    rid = data.get("id") or data.get("message_id")
                    if rid is not None:
                        ids.append(str(rid))
        reply_field = raw.get("reply")
        if isinstance(reply_field, dict):
            rid = reply_field.get("message_id") or reply_field.get("id")
            if rid is not None:
                ids.append(str(rid))
    # 去重保序
    seen: set[str] = set()
    out: list[str] = []
    for i in ids:
        if i not in seen:
            seen.add(i)
            out.append(i)
    return out


def _segments_from_get_msg(ret: dict[str, Any]) -> list[dict[str, Any]]:
    """从 get_msg 返回中抽出消息段列表。"""
    data = ret.get("data") if isinstance(ret.get("data"), dict) else ret
    if not isinstance(data, dict):
        return []
    message = data.get("message")
    if isinstance(message, list):
        segs: list[dict[str, Any]] = []
        for item in message:
            if isinstance(item, dict):
                segs.append(item)
        return segs
    if isinstance(message, str):
        # CQ 码字符串：粗略抓 file
        return [{"type": "text", "data": {"text": message}}]
    return []


async def _materialize_from_ob_segments(
    event: AstrMessageEvent,
    segs: list[Any],
    tmp_dir: Path,
) -> Path | None:
    """从 AstrBot 组件或 OneBot dict 段中取文件。"""
    # AstrBot Comp
    for seg in segs:
        if isinstance(seg, dict):
            continue
        if isinstance(seg, Comp.File) or seg.__class__.__name__ == "File":
            got = await _from_file_like(event, seg, tmp_dir)
            if got:
                return got

    # OneBot dict segments
    for seg in segs:
        if not isinstance(seg, dict):
            continue
        typ = str(seg.get("type") or "").lower()
        data = seg.get("data") if isinstance(seg.get("data"), dict) else {}
        if typ not in {"file", "document"}:
            continue
        # 合成伪对象
        class _Obj:
            pass

        obj = _Obj()
        for k, v in data.items():
            setattr(obj, k, v)
        if "file_id" not in data and data.get("id"):
            setattr(obj, "file_id", data.get("id"))
        got = await _from_file_like(event, obj, tmp_dir, preferred_name=_guess_name(data))
        if got:
            return got
    return None


async def _from_file_like(
    event: AstrMessageEvent,
    seg: Any,
    tmp_dir: Path,
    preferred_name: str | None = None,
) -> Path | None:
    name = preferred_name or _guess_name(seg)
    for attr in ("file", "path", "url"):
        v = getattr(seg, attr, None)
        if not v:
            continue
        s = str(v)
        p = Path(s)
        if p.exists() and p.is_file():
            if _suffix_ok(p.name) or _suffix_ok(name):
                return p
        if s.startswith("http://") or s.startswith("https://"):
            n = name if _suffix_ok(name) else Path(urlparse(s).path).name
            if not _suffix_ok(n):
                continue
            try:
                return await _download(s, tmp_dir / n)
            except Exception as e:
                logger.warning(f"[群聊审核] 下载文件失败: {e}")

    # get_file
    if event.get_platform_name() != "aiocqhttp":
        return None
    try:
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
            AiocqhttpMessageEvent,
        )

        if not isinstance(event, AiocqhttpMessageEvent):
            return None
        file_id = getattr(seg, "file_id", None) or getattr(seg, "id", None)
        if not file_id:
            fid = getattr(seg, "file", None)
            if (
                isinstance(fid, str)
                and not Path(fid).exists()
                and not fid.startswith("http")
            ):
                file_id = fid
        if not file_id:
            return None
        ret = None
        for kwargs in ({"file_id": str(file_id)}, {"file": str(file_id)}):
            try:
                ret = await event.bot.api.call_action("get_file", **kwargs)
                break
            except Exception:
                continue
        if not isinstance(ret, dict):
            return None
        payload = ret.get("data") if isinstance(ret.get("data"), dict) else ret
        if not isinstance(payload, dict):
            return None
        local = payload.get("file") or payload.get("url") or payload.get("file_path")
        if not local:
            return None
        p = Path(str(local))
        if p.exists() and (_suffix_ok(p.name) or _suffix_ok(name)):
            return p
        if str(local).startswith("http"):
            n = name if _suffix_ok(name) else Path(urlparse(str(local)).path).name
            if _suffix_ok(n):
                return await _download(str(local), tmp_dir / n)
    except Exception as e:
        logger.warning(f"[群聊审核] get_file 失败: {e}")
    return None


async def _from_reply_get_msg(event: AstrMessageEvent, tmp_dir: Path) -> Path | None:
    reply_ids = _collect_reply_ids(event)
    if not reply_ids or event.get_platform_name() != "aiocqhttp":
        return None
    try:
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
            AiocqhttpMessageEvent,
        )

        if not isinstance(event, AiocqhttpMessageEvent):
            return None
        for mid in reply_ids:
            try:
                ret = await event.bot.api.call_action("get_msg", message_id=mid)
            except Exception:
                try:
                    ret = await event.bot.api.call_action("get_msg", message_id=int(mid))
                except Exception as e:
                    logger.warning(f"[群聊审核] get_msg({mid}) 失败: {e}")
                    continue
            if not isinstance(ret, dict):
                continue
            segs = _segments_from_get_msg(ret)
            got = await _materialize_from_ob_segments(event, segs, tmp_dir)
            if got:
                return got
            # 被引用消息里的链接
            data = ret.get("data") if isinstance(ret.get("data"), dict) else ret
            raw_text = ""
            if isinstance(data, dict):
                raw_text = str(data.get("raw_message") or data.get("message") or "")
            for m in re.finditer(r"https?://\S+", raw_text if isinstance(raw_text, str) else ""):
                url = m.group(0).rstrip(")>]}>\"'")
                name = Path(urlparse(url).path).name or "rules.bin"
                if not _suffix_ok(name):
                    continue
                try:
                    return await _download(url, tmp_dir / name)
                except Exception as e:
                    logger.warning(f"[群聊审核] 引用消息链接下载失败: {e}")
    except Exception as e:
        logger.warning(f"[群聊审核] 解析引用消息失败: {e}")
    return None


async def resolve_rules_file(event: AstrMessageEvent) -> Path | None:
    """从当前消息或引用消息解析群规文件。"""
    tmp_dir = plugin_data_dir() / "tmp_import"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    segs = list(event.message_obj.message or [])

    # 1) 当前消息附件
    got = await _materialize_from_ob_segments(event, segs, tmp_dir)
    if got:
        return got

    # 2) 文本直链
    text = event.message_str or ""
    for m in re.finditer(r"https?://\S+", text):
        url = m.group(0).rstrip(")>]}>\"'")
        name = Path(urlparse(url).path).name or "rules.bin"
        if not _suffix_ok(name):
            continue
        try:
            return await _download(url, tmp_dir / name)
        except Exception as e:
            logger.warning(f"[群聊审核] 下载链接失败: {e}")

    # 3) 引用消息 get_msg
    got = await _from_reply_get_msg(event, tmp_dir)
    if got:
        return got

    return None
