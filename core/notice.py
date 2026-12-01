# -*- coding: utf-8 -*-
"""违规通知：按 SID/UMO 发送。"""

from __future__ import annotations

import asyncio
from typing import Any

import astrbot.api.message_components as Comp
from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain
from astrbot.api.star import Context

from .onebot_actions import send_group_text
from .session_ids import extract_group_id


async def send_violation_notices(
    context: Context,
    event: AstrMessageEvent,
    notice_cfg: dict[str, Any],
    text: str,
) -> None:
    if not notice_cfg.get("enabled"):
        return

    targets = [
        str(x).strip()
        for x in (notice_cfg.get("notify_sessions") or [])
        if str(x).strip()
    ]
    # 兼容旧字段 notify_group_id
    legacy = str(notice_cfg.get("notify_group_id") or "").strip()
    if legacy and legacy not in targets:
        targets.append(legacy)

    if not targets:
        return

    sessions: list[str] = []
    seen: set[str] = set()
    for item in targets:
        if item == "origin":
            sid = str(event.unified_msg_origin or "")
        else:
            sid = item
        if not sid or sid in seen:
            continue
        seen.add(sid)
        sessions.append(sid)

    for sid in sessions:
        try:
            # 完整 UMO：走 AstrBot 统一发送
            if ":" in sid and not sid.isdigit():
                await context.send_message(
                    sid, MessageChain(chain=[Comp.Plain(text)])
                )
            else:
                # 纯群号：OneBot 直发
                gid = extract_group_id(sid) or sid
                await send_group_text(event, gid, text)
        except Exception as e:
            logger.error(f"[群聊审核] 通知失败 sid={sid}: {e}")
        await asyncio.sleep(0.35)
