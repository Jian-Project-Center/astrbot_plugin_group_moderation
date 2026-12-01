# -*- coding: utf-8 -*-
"""会话 SID / UMO 与群号解析。"""

from __future__ import annotations

from astrbot.api.event import AstrMessageEvent


def extract_group_id(value: str) -> str:
    """从群号或 UMO 中提取群号。

    常见 UMO：`aiocqhttp:GroupMessage:123456` / `platform:GroupMessage:群号`
    """
    v = str(value or "").strip()
    if not v:
        return ""
    if v.isdigit():
        return v
    parts = [p for p in v.split(":") if p != ""]
    if len(parts) >= 3:
        # 优先最后一段数字
        if parts[-1].isdigit():
            return parts[-1]
        for p in reversed(parts):
            if p.isdigit():
                return p
    # 兜底：串里最后一截连续数字
    digits = ""
    for ch in reversed(v):
        if ch.isdigit():
            digits = ch + digits
        elif digits:
            break
    return digits or v


def list_matches_group(
    control_list: list[str], *, group_id: str, umo: str = ""
) -> bool:
    """名单项可为纯群号或完整 UMO。"""
    gid = str(group_id or "").strip()
    umo = str(umo or "").strip()
    for item in control_list:
        raw = str(item).strip()
        if not raw:
            continue
        if umo and raw == umo:
            return True
        if gid and (raw == gid or extract_group_id(raw) == gid):
            return True
    return False


def session_info(event: AstrMessageEvent) -> dict[str, str]:
    msg = event.message_obj
    platform = ""
    try:
        platform = event.get_platform_name() or ""
    except Exception:
        platform = ""
    platform_id = ""
    try:
        platform_id = event.get_platform_id() or ""
    except Exception:
        platform_id = ""
    return {
        "umo": str(getattr(event, "unified_msg_origin", "") or ""),
        "group_id": str(getattr(msg, "group_id", "") or ""),
        "session_id": str(getattr(msg, "session_id", "") or ""),
        "message_type": str(getattr(msg, "type", "") or ""),
        "self_id": str(getattr(msg, "self_id", "") or ""),
        "sender_id": str(event.get_sender_id() or ""),
        "sender_name": str(event.get_sender_name() or ""),
        "platform": platform,
        "platform_id": platform_id,
    }
