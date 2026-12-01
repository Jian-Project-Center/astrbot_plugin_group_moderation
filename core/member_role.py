# -*- coding: utf-8 -*-
"""查询 QQ 群成员角色。"""

from __future__ import annotations

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent


async def get_group_role(event: AstrMessageEvent) -> str | None:
    """返回 owner / admin / member，失败返回 None。"""
    if event.get_platform_name() != "aiocqhttp":
        return None
    try:
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
            AiocqhttpMessageEvent,
        )

        if not isinstance(event, AiocqhttpMessageEvent):
            return None
        group_id = int(event.message_obj.group_id)
        user_id = int(event.get_sender_id())
        ret = await event.bot.api.call_action(
            "get_group_member_info",
            group_id=group_id,
            user_id=user_id,
            no_cache=True,
        )
        data = ret.get("data") if isinstance(ret, dict) and isinstance(ret.get("data"), dict) else ret
        if not isinstance(data, dict):
            return None
        role = str(data.get("role") or "").lower()
        if role in {"owner", "admin", "member"}:
            return role
    except Exception as e:
        logger.debug(f"[群聊审核] 获取群成员角色失败: {e}")
    return None


async def is_qq_group_admin(event: AstrMessageEvent) -> bool:
    role = await get_group_role(event)
    return role in {"owner", "admin"}


async def list_group_admin_ids(event: AstrMessageEvent) -> list[int]:
    """返回群主+管理员 QQ 列表。"""
    if event.get_platform_name() != "aiocqhttp":
        return []
    try:
        from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
            AiocqhttpMessageEvent,
        )

        if not isinstance(event, AiocqhttpMessageEvent):
            return []
        group_id = int(event.message_obj.group_id)
        ret = await event.bot.api.call_action(
            "get_group_member_list",
            group_id=group_id,
        )
        rows = ret.get("data") if isinstance(ret, dict) else ret
        if not isinstance(rows, list):
            return []
        out: list[int] = []
        for m in rows:
            if not isinstance(m, dict):
                continue
            role = str(m.get("role") or "").lower()
            if role not in {"owner", "admin"}:
                continue
            try:
                out.append(int(m.get("user_id")))
            except Exception:
                continue
        return out
    except Exception as e:
        logger.debug(f"[群聊审核] 获取群管理列表失败: {e}")
        return []
