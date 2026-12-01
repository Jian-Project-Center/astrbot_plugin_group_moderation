# -*- coding: utf-8 -*-
"""违规通知：按 SID/UMO 发送，可 @ 群管理。"""

from __future__ import annotations

import asyncio
from typing import Any

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.star import Context

from .member_role import list_group_admin_ids
from .onebot_actions import call_action, send_group_text
from .session_ids import extract_group_id


async def _notify_group_admins(event: AstrMessageEvent, text: str) -> None:
    """在当前群 @ 群主/管理员并发送提示（保留原消息，不撤回）。"""
    try:
        admins = await list_group_admin_ids(event)
        gid = int(event.message_obj.group_id)
        segs: list[dict[str, Any]] = []
        for qq in admins[:20]:
            segs.append({"type": "at", "data": {"qq": str(qq)}})
        if segs:
            segs.append({"type": "text", "data": {"text": " "}})
        segs.append({"type": "text", "data": {"text": text}})
        await call_action(event, "send_group_msg", group_id=gid, message=segs)
    except Exception as e:
        logger.error(f"[群聊审核] @群管理通知失败: {e}")
        # 回退纯文本
        try:
            await event.send(event.plain_result(text))
        except Exception as e2:
            logger.error(f"[群聊审核] 回退通知失败: {e2}")


async def send_violation_notices(
    context: Context,
    event: AstrMessageEvent,
    notice_cfg: dict[str, Any],
    text: str,
) -> None:
    if not notice_cfg.get("enabled"):
        return

    # 优先：直接提示本群管理
    if notice_cfg.get("notify_group_admins", True):
        await _notify_group_admins(event, text)
        await asyncio.sleep(0.2)

    targets = [
        str(x).strip()
        for x in (notice_cfg.get("notify_sessions") or [])
        if str(x).strip()
    ]
    legacy = str(notice_cfg.get("notify_group_id") or "").strip()
    if legacy and legacy not in targets:
        targets.append(legacy)

    if not targets:
        return

    sessions: list[str] = []
    seen: set[str] = set()
    origin = str(event.unified_msg_origin or "")
    for item in targets:
        if item == "origin":
            # 已通过 @群管理发过本群，避免重复刷屏
            if notice_cfg.get("notify_group_admins", True):
                continue
            sid = origin
        else:
            sid = item
        if not sid or sid in seen:
            continue
        seen.add(sid)
        sessions.append(sid)

    for sid in sessions:
        try:
            if ":" in sid and not sid.isdigit():
                await context.send_message(
                    sid, MessageChain(chain=[Comp.Plain(text)])
                )
            else:
                gid = extract_group_id(sid) or sid
                await send_group_text(event, gid, text)
        except Exception as e:
            logger.error(f"[群聊审核] 通知失败 sid={sid}: {e}")
        await asyncio.sleep(0.35)
