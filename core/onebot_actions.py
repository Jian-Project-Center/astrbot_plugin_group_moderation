# -*- coding: utf-8 -*-
"""OneBot v11 群管动作（SnowLuma / NapCat 等）。"""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from astrbot.core.platform.sources.aiocqhttp.aiocqhttp_message_event import (
    AiocqhttpMessageEvent,
)

from .types import ActionName, JudgeResult


def _as_aiocq(event: AstrMessageEvent) -> AiocqhttpMessageEvent | None:
    if event.get_platform_name() != "aiocqhttp":
        return None
    if not isinstance(event, AiocqhttpMessageEvent):
        return None
    return event


async def call_action(event: AstrMessageEvent, action: str, **payload: Any) -> Any:
    cq = _as_aiocq(event)
    if cq is None:
        raise RuntimeError("当前平台不是 aiocqhttp，无法调用 OneBot 群管 API")
    return await cq.bot.api.call_action(action, **payload)


async def delete_message(event: AstrMessageEvent) -> None:
    mid = event.message_obj.message_id
    await call_action(event, "delete_msg", message_id=mid)


async def mute_member(event: AstrMessageEvent, *, duration: int) -> None:
    await call_action(
        event,
        "set_group_ban",
        group_id=int(event.message_obj.group_id),
        user_id=int(event.get_sender_id()),
        duration=max(0, int(duration)),
    )


async def kick_member(event: AstrMessageEvent, *, reject: bool = False) -> None:
    await call_action(
        event,
        "set_group_kick",
        group_id=int(event.message_obj.group_id),
        user_id=int(event.get_sender_id()),
        reject_add_request=bool(reject),
    )


async def send_group_text(event: AstrMessageEvent, group_id: str, text: str) -> None:
    await call_action(
        event,
        "send_group_msg",
        group_id=int(group_id),
        message=text,
    )


def format_warn(template: str, event: AstrMessageEvent, reason: str) -> str:
    mapping = {
        "%reason%": reason,
        "%user_name%": event.get_sender_name() or "",
        "%user_id%": str(event.get_sender_id()),
        "%group_id%": str(event.message_obj.group_id or ""),
    }
    out = template or "消息疑似违规：%reason%"
    for k, v in mapping.items():
        out = out.replace(k, v)
    return out


async def apply_action(
    event: AstrMessageEvent,
    result: JudgeResult,
    *,
    mute_duration: int,
    warn_text: str,
    notify_group_id: str = "",
) -> None:
    action: ActionName = result.action
    if not result.violate or action == "pass":
        return

    try:
        if action in ("delete", "mute", "kick"):
            await delete_message(event)
        if action == "mute":
            await mute_member(event, duration=mute_duration)
        elif action == "kick":
            await kick_member(event)

        if warn_text.strip():
            msg = format_warn(warn_text, event, result.reason)
            await event.send(event.plain_result(msg))
        elif action == "warn":
            msg = format_warn("消息疑似违规：%reason%", event, result.reason)
            await event.send(event.plain_result(msg))
    except Exception as e:
        logger.error(f"[群聊审核] 处置失败 action={action}: {e}")

    if notify_group_id:
        try:
            summary = (
                f"[群聊审核] 群 {event.message_obj.group_id} "
                f"用户 {event.get_sender_id()} 违规\n"
                f"动作: {action}\n原因: {result.reason}\n"
                f"原文: {(event.message_str or '')[:200]}"
            )
            await send_group_text(event, notify_group_id, summary)
        except Exception as e:
            logger.error(f"[群聊审核] 通知失败: {e}")
