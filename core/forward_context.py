# -*- coding: utf-8 -*-
"""违规上下文合并转发到管理员群（完整保留，不断章取义）。"""

from __future__ import annotations

import asyncio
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
    count = max(10, min(int(count), 100))
    attempts = [
        {"group_id": gid, "count": count},
        {"group_id": gid, "message_seq": 0, "count": count},
        {"group_id": gid, "count": count, "reverse_order": True},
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
            logger.info(f"[群聊审核] get_group_msg_history 失败 {list(payload.keys())}: {e}")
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


def _normalize_content(raw: Any, fallback_text: str = "") -> list[dict[str, Any]]:
    if isinstance(raw, list) and raw:
        out: list[dict[str, Any]] = []
        for seg in raw:
            if isinstance(seg, dict) and seg.get("type"):
                data = seg.get("data")
                if not isinstance(data, dict):
                    data = {"text": str(data)} if data is not None else {}
                # 确保 data 值可序列化
                clean = {str(k): ("" if v is None else v) for k, v in data.items()}
                out.append({"type": str(seg.get("type")), "data": clean})
        if out:
            return out
    if isinstance(raw, str) and raw.strip():
        return [{"type": "text", "data": {"text": raw}}]
    text = (fallback_text or "").strip() or "[非文本消息]"
    return [{"type": "text", "data": {"text": text}}]


def _history_to_custom_node(m: dict, self_id: str) -> dict[str, Any]:
    sender = m.get("sender") if isinstance(m.get("sender"), dict) else {}
    name = (
        str(sender.get("card") or "").strip()
        or str(sender.get("nickname") or "").strip()
        or str(sender.get("user_id") or "成员")
    )
    uin = str(sender.get("user_id") or self_id)
    content = _normalize_content(
        m.get("message"),
        fallback_text=str(m.get("raw_message") or m.get("raw") or ""),
    )
    node_data: dict[str, Any] = {
        "name": name,
        "uin": uin,
        "content": content,
    }
    if m.get("time") is not None:
        node_data["time"] = str(m.get("time"))
    return {"type": "node", "data": node_data}


def _buffer_to_custom_node(b: BufferedMessage, self_id: str) -> dict[str, Any]:
    content = b.content or _normalize_content(None, b.text)
    return {
        "type": "node",
        "data": {
            "name": b.nickname or b.user_id or "成员",
            "uin": str(b.user_id or self_id),
            "content": content,
            "time": str(b.time_ts),
        },
    }


def _header_node(self_id: str, text: str) -> dict[str, Any]:
    return {
        "type": "node",
        "data": {
            "name": "群聊审核",
            "uin": str(self_id),
            "content": [{"type": "text", "data": {"text": text}}],
        },
    }


async def build_forward_nodes(
    event: AstrMessageEvent,
    *,
    buffer: GroupMessageBuffer,
    group_id: str,
    reason: str,
    context_count: int = 60,
    title: str = "完整上下文",
) -> list[dict[str, Any]]:
    """用历史+缓冲构造自定义合并转发节点，完整保留图文，不断章取义。"""
    current_id = str(event.message_obj.message_id or "")
    self_id = str(getattr(event.message_obj, "self_id", "") or "10000")
    count = max(20, min(int(context_count), 100))

    hist = await _history_messages(event, group_id, count)
    hist_sorted = sorted(hist, key=_sort_key)
    buffered = buffer.snapshot(group_id, around_id=current_id or None, limit=count)

    # 以 message_id 合并；优先用历史全文，缓冲补洞
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    def _add(mid: str, node: dict[str, Any], prefer: bool = False) -> None:
        if not mid:
            # 无 id：用合成 key
            mid = f"anon-{len(order)}"
        if mid in by_id and not prefer:
            return
        if mid not in by_id:
            order.append(mid)
        by_id[mid] = node

    for m in hist_sorted:
        mid = _msg_id_of(m) or ""
        _add(mid, _history_to_custom_node(m, self_id), prefer=True)

    for b in buffered:
        # 历史没有的才补；已有则保留历史（通常更完整）
        if b.message_id not in by_id:
            _add(b.message_id, _buffer_to_custom_node(b, self_id), prefer=True)

    # 当前消息兜底
    if current_id and current_id not in by_id:
        cur = next((x for x in buffered if x.message_id == current_id), None)
        if cur:
            _add(current_id, _buffer_to_custom_node(cur, self_id), prefer=True)
        else:
            _add(
                current_id,
                {
                    "type": "node",
                    "data": {
                        "name": event.get_sender_name() or str(event.get_sender_id()),
                        "uin": str(event.get_sender_id() or self_id),
                        "content": _normalize_content(
                            None, (event.message_str or "").strip()
                        ),
                    },
                },
                prefer=True,
            )

    if len(order) > count:
        if current_id in order:
            idx = order.index(current_id)
            start = max(0, idx - (count - 5))
            order = order[start : start + count]
        else:
            order = order[-count:]

    sender_name = event.get_sender_name() or ""
    sender_id = str(event.get_sender_id() or "")
    preview = (event.message_str or "").strip()
    header = (
        f"【群规违规·{title}】\n"
        f"来源群: {group_id}\n"
        f"触发用户: {sender_name}（{sender_id}）\n"
        f"判定原因: {reason}\n"
        f"条数: {len(order)}（含前因后果，原群未撤回）\n"
        f"触发原文: {preview[:400]}"
    )
    nodes: list[dict[str, Any]] = [_header_node(self_id, header)]
    for mid in order:
        nodes.append(by_id[mid])
    nodes.append(
        _header_node(
            self_id,
            f"【{title}结束】以上为完整聊天记录，请结合前后文处理，禁止断章取义。",
        )
    )
    return nodes


async def _send_nodes(event: AstrMessageEvent, admin_gid: int, nodes: list[dict[str, Any]]) -> bool:
    try:
        await call_action(
            event,
            "send_group_forward_msg",
            group_id=admin_gid,
            messages=nodes,
        )
        return True
    except Exception as e:
        logger.error(f"[群聊审核] send_group_forward_msg 失败: {e}")
        # 兼容部分实现字段名 message
        try:
            await call_action(
                event,
                "send_group_forward_msg",
                group_id=admin_gid,
                message=nodes,
            )
            return True
        except Exception as e2:
            logger.error(f"[群聊审核] send_group_forward_msg(message=) 仍失败: {e2}")
            return False


async def forward_violation_context(
    event: AstrMessageEvent,
    *,
    buffer: GroupMessageBuffer,
    admin_group_id: str,
    group_id: str,
    reason: str,
    context_count: int = 60,
    also_schedule_aftermath: bool = True,
    aftermath_delay_sec: int = 45,
) -> bool:
    admin_gid_s = str(admin_group_id or "").strip()
    if not admin_gid_s.isdigit():
        logger.warning("[群聊审核] 未配置有效的 forward_admin_group")
        return False
    admin_gid = int(admin_gid_s)

    nodes = await build_forward_nodes(
        event,
        buffer=buffer,
        group_id=group_id,
        reason=reason,
        context_count=context_count,
        title="完整上下文",
    )
    ok = await _send_nodes(event, admin_gid, nodes)
    if ok:
        logger.info(
            f"[群聊审核] 已合并转发完整上下文到管理群 {admin_gid} "
            f"nodes={len(nodes)} source={group_id}"
        )
    else:
        # 最后纯文本
        try:
            await call_action(
                event,
                "send_group_msg",
                group_id=admin_gid,
                message=(
                    f"【群规违规】来源群 {group_id}\n原因: {reason}\n"
                    f"用户: {event.get_sender_name()}({event.get_sender_id()})\n"
                    f"原文: {(event.message_str or '')[:800]}\n"
                    "（合并转发失败，请到原群查看完整记录）"
                ),
            )
        except Exception as e:
            logger.error(f"[群聊审核] 管理群纯文本通知失败: {e}")

    if also_schedule_aftermath and aftermath_delay_sec > 0:
        current_id = str(event.message_obj.message_id or "")

        async def _aftermath() -> None:
            try:
                await asyncio.sleep(max(5, int(aftermath_delay_sec)))
                # 再取缓冲里当前消息之后的内容，补发「后果」
                snap = buffer.snapshot(group_id, around_id=current_id or None, limit=context_count)
                if current_id:
                    idx = next(
                        (i for i, x in enumerate(snap) if x.message_id == current_id),
                        None,
                    )
                    after = snap[idx + 1 :] if idx is not None else snap[-10:]
                else:
                    after = snap[-10:]
                if not after:
                    logger.info("[群聊审核] 后果补发：暂无后续消息，跳过")
                    return
                self_id = str(getattr(event.message_obj, "self_id", "") or "10000")
                header = (
                    f"【群规违规·后果补发】\n"
                    f"来源群: {group_id}\n"
                    f"对应原因: {reason}\n"
                    f"触发消息ID: {current_id}\n"
                    f"后续消息 {len(after)} 条（原群未撤回）"
                )
                nodes2 = [_header_node(self_id, header)]
                for b in after:
                    nodes2.append(_buffer_to_custom_node(b, self_id))
                nodes2.append(
                    _header_node(self_id, "【后果补发结束】请与前一条完整上下文合并查看。")
                )
                if await _send_nodes(event, admin_gid, nodes2):
                    logger.info(
                        f"[群聊审核] 已补发后果上下文到管理群 {admin_gid} after={len(after)}"
                    )
            except Exception as e:
                logger.error(f"[群聊审核] 后果补发失败: {e}")

        try:
            asyncio.create_task(_aftermath())
        except Exception as e:
            logger.warning(f"[群聊审核] 无法调度后果补发: {e}")

    return ok
