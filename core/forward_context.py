# -*- coding: utf-8 -*-
"""违规上下文合并转发到管理员群。"""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from .message_buffer import BufferedMessage, GroupMessageBuffer
from .onebot_actions import call_action


def _unwrap(ret: Any) -> Any:
    if isinstance(ret, dict) and "data" in ret:
        return ret.get("data")
    return ret


async def _history_messages(event: AstrMessageEvent, group_id: str, count: int) -> list[dict]:
    """拉取协议端群历史（若支持）。"""
    gid = int(group_id)
    count = max(10, min(int(count), 80))
    # 兼容不同实现的参数名
    attempts = [
        {"group_id": gid, "count": count},
        {"group_id": gid, "message_seq": 0, "count": count},
        {"group_id": gid},
    ]
    for payload in attempts:
        try:
            ret = await call_action(event, "get_group_msg_history", **payload)
            data = _unwrap(ret)
            msgs = None
            if isinstance(data, dict):
                msgs = data.get("messages") or data.get("message")
            elif isinstance(data, list):
                msgs = data
            if isinstance(msgs, list) and msgs:
                return [m for m in msgs if isinstance(m, dict)]
        except Exception as e:
            logger.debug(f"[群聊审核] get_group_msg_history 尝试失败 {payload}: {e}")
    return []


def _msg_id_of(m: dict) -> str:
    for k in ("message_id", "messageId", "msg_id", "id"):
        if m.get(k) is not None:
            return str(m.get(k))
    return ""


def _sort_key(m: dict) -> int:
    try:
        return int(m.get("time") or m.get("message_seq") or 0)
    except Exception:
        return 0


async def build_forward_nodes(
    event: AstrMessageEvent,
    *,
    buffer: GroupMessageBuffer,
    group_id: str,
    reason: str,
    context_count: int = 50,
) -> list[dict[str, Any]]:
    """构造合并转发节点：摘要 + 完整上下文（优先引用原消息 id，避免断章取义）。"""
    current_id = str(event.message_obj.message_id or "")
    self_id = str(getattr(event.message_obj, "self_id", "") or "10000")
    count = max(20, min(int(context_count), 80))

    # 1) 协议历史
    hist = await _history_messages(event, group_id, count)
    hist_sorted = sorted(hist, key=_sort_key)

    # 2) 本地缓冲（含刚到的本条，以及历史接口可能漏掉的）
    buffered = buffer.snapshot(group_id, around_id=current_id, limit=count)

    # 合并：以 message_id 去重，保序
    ordered_ids: list[str] = []
    seen: set[str] = set()
    custom_fallback: dict[str, BufferedMessage] = {b.message_id: b for b in buffered}

    for m in hist_sorted:
        mid = _msg_id_of(m)
        if mid and mid not in seen:
            seen.add(mid)
            ordered_ids.append(mid)
    for b in buffered:
        if b.message_id not in seen:
            seen.add(b.message_id)
            ordered_ids.append(b.message_id)

    # 确保当前违规消息在列
    if current_id and current_id not in seen:
        ordered_ids.append(current_id)
        seen.add(current_id)

    # 截断：保留末尾 count 条（含当前），避免超长
    if len(ordered_ids) > count:
        # 尽量让 current 落在窗口内
        if current_id in ordered_ids:
            idx = ordered_ids.index(current_id)
            start = max(0, idx - (count - 3))
            ordered_ids = ordered_ids[start : start + count]
        else:
            ordered_ids = ordered_ids[-count:]

    sender_name = event.get_sender_name() or ""
    sender_id = str(event.get_sender_id() or "")
    preview = (event.message_str or "").strip()
    header = (
        "【群规违规·完整上下文】\n"
        f"来源群: {group_id}\n"
        f"触发用户: {sender_name}（{sender_id}）\n"
        f"判定原因: {reason}\n"
        f"说明: 以下为合并转发的完整聊天记录（含前因后果），原群消息未撤回。\n"
        f"触发原文预览: {preview[:300]}"
    )

    nodes: list[dict[str, Any]] = [
        {
            "type": "node",
            "data": {
                "name": "群聊审核",
                "uin": self_id,
                "content": [{"type": "text", "data": {"text": header}}],
            },
        }
    ]

    for mid in ordered_ids:
        # 优先引用真实消息 id，完整保留图文/回复等，禁止只贴摘要
        nodes.append({"type": "node", "data": {"id": str(mid)}})

    # 若一条都没有 id（极端），用缓冲自定义节点兜底
    if len(nodes) == 1 and buffered:
        for b in buffered:
            content = b.content or [{"type": "text", "data": {"text": b.text or "[空消息]"}}]
            nodes.append(
                {
                    "type": "node",
                    "data": {
                        "name": b.nickname or b.user_id or "成员",
                        "uin": str(b.user_id or self_id),
                        "content": content,
                    },
                }
            )

    footer = (
        f"【上下文结束】共引用 {max(0, len(nodes)-1)} 条消息。"
        "请结合完整记录处理，勿断章取义。"
    )
    nodes.append(
        {
            "type": "node",
            "data": {
                "name": "群聊审核",
                "uin": self_id,
                "content": [{"type": "text", "data": {"text": footer}}],
            },
        }
    )
    return nodes


async def forward_violation_context(
    event: AstrMessageEvent,
    *,
    buffer: GroupMessageBuffer,
    admin_group_id: str,
    group_id: str,
    reason: str,
    context_count: int = 50,
) -> bool:
    admin_gid = str(admin_group_id or "").strip()
    if not admin_gid.isdigit():
        logger.warning("[群聊审核] 未配置有效的 forward_admin_group")
        return False
    nodes = await build_forward_nodes(
        event,
        buffer=buffer,
        group_id=group_id,
        reason=reason,
        context_count=context_count,
    )
    if len(nodes) <= 2:
        logger.warning("[群聊审核] 可转发上下文过少，仍尝试发送")
    try:
        await call_action(
            event,
            "send_group_forward_msg",
            group_id=int(admin_gid),
            messages=nodes,
        )
        logger.info(
            f"[群聊审核] 已合并转发上下文到管理群 {admin_gid} "
            f"nodes={len(nodes)} source={group_id}"
        )
        return True
    except Exception as e:
        logger.error(f"[群聊审核] 合并转发失败，尝试自定义节点回退: {e}")
        # 回退：全部改为自定义文本节点（至少把缓冲文本完整送出）
        try:
            buffered = buffer.snapshot(group_id, around_id=str(event.message_obj.message_id or ""), limit=context_count)
            self_id = str(getattr(event.message_obj, "self_id", "") or "10000")
            fallback = [
                {
                    "type": "node",
                    "data": {
                        "name": "群聊审核",
                        "uin": self_id,
                        "content": [
                            {
                                "type": "text",
                                "data": {
                                    "text": (
                                        f"【群规违规·文本回退上下文】群 {group_id}\n"
                                        f"原因: {reason}\n（原消息引用失败，以下为缓冲文本，可能缺图）"
                                    )
                                },
                            }
                        ],
                    },
                }
            ]
            for b in buffered:
                fallback.append(
                    {
                        "type": "node",
                        "data": {
                            "name": b.nickname or b.user_id or "成员",
                            "uin": str(b.user_id or self_id),
                            "content": [
                                {
                                    "type": "text",
                                    "data": {
                                        "text": b.text or "[非文本/空消息]"
                                    },
                                }
                            ],
                        },
                    }
                )
            await call_action(
                event,
                "send_group_forward_msg",
                group_id=int(admin_gid),
                messages=fallback,
            )
            return True
        except Exception as e2:
            logger.error(f"[群聊审核] 合并转发回退仍失败: {e2}")
            # 最后：纯文本通知管理群
            try:
                await call_action(
                    event,
                    "send_group_msg",
                    group_id=int(admin_gid),
                    message=(
                        f"【群规违规】来源群 {group_id}\n原因: {reason}\n"
                        f"用户: {event.get_sender_name()}({event.get_sender_id()})\n"
                        f"原文: {(event.message_str or '')[:500]}\n"
                        "（合并转发失败，请到原群查看完整记录）"
                    ),
                )
            except Exception as e3:
                logger.error(f"[群聊审核] 管理群纯文本通知失败: {e3}")
            return False
