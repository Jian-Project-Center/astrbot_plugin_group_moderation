# -*- coding: utf-8 -*-
"""违规上下文合并转发：从开始到结束尽量全量，分片发送。"""

from __future__ import annotations

import asyncio
from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent

from .message_buffer import BufferedMessage, GroupMessageBuffer
from .onebot_actions import call_action

# 单次合并转发节点上限（含头尾）；超出则拆成多条
_CHUNK_BODY = 80


def _unwrap(ret: Any) -> Any:
    if isinstance(ret, dict) and "data" in ret:
        return ret.get("data")
    return ret


def _msg_id_of(m: dict) -> str:
    for k in ("message_id", "messageId", "msg_id", "id"):
        if m.get(k) is not None:
            return str(m.get(k))
    return ""


def _msg_seq_of(m: dict) -> int | None:
    for k in ("message_seq", "msg_seq", "seq"):
        if m.get(k) is not None:
            try:
                return int(m.get(k))
            except Exception:
                continue
    return None


def _sort_key(m: dict) -> tuple[int, int]:
    seq = _msg_seq_of(m)
    try:
        ts = int(m.get("time") or 0)
    except Exception:
        ts = 0
    return (ts, seq or 0)


def _normalize_content(raw: Any, fallback_text: str = "") -> list[dict[str, Any]]:
    if isinstance(raw, list) and raw:
        out: list[dict[str, Any]] = []
        for seg in raw:
            if isinstance(seg, dict) and seg.get("type"):
                data = seg.get("data")
                if not isinstance(data, dict):
                    data = {"text": str(data)} if data is not None else {}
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


async def _history_page(
    event: AstrMessageEvent, group_id: str, *, count: int, message_seq: int | None
) -> list[dict]:
    gid = int(group_id)
    payloads: list[dict[str, Any]] = []
    if message_seq is not None:
        payloads.append({"group_id": gid, "message_seq": message_seq, "count": count})
        payloads.append(
            {
                "group_id": gid,
                "message_seq": message_seq,
                "count": count,
                "reverse_order": True,
            }
        )
    payloads.append({"group_id": gid, "count": count})
    payloads.append({"group_id": gid})
    for payload in payloads:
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
            logger.debug(f"[群聊审核] history page fail {payload}: {e}")
    return []


async def fetch_all_history(
    event: AstrMessageEvent, group_id: str, *, max_messages: int = 2000
) -> list[dict]:
    """尽量分页拉全量群历史（协议上限内）。"""
    page = 40
    all_msgs: dict[str, dict] = {}
    order_keys: list[str] = []

    def _ingest(batch: list[dict]) -> int:
        added = 0
        for m in batch:
            mid = _msg_id_of(m)
            key = mid or f"seq-{_msg_seq_of(m)}-{m.get('time')}-{added}"
            if key in all_msgs:
                continue
            all_msgs[key] = m
            order_keys.append(key)
            added += 1
        return added

    # 先取最新一页
    first = await _history_page(event, group_id, count=page, message_seq=None)
    if not first:
        return []
    _ingest(first)

    # 向更早方向翻页
    oldest_seq = None
    for m in sorted(first, key=_sort_key):
        s = _msg_seq_of(m)
        if s is not None:
            oldest_seq = s if oldest_seq is None else min(oldest_seq, s)

    rounds = 0
    while oldest_seq is not None and len(all_msgs) < max_messages and rounds < 60:
        rounds += 1
        # 多数实现：传入较早 seq 取更早记录
        older = await _history_page(
            event, group_id, count=page, message_seq=max(0, oldest_seq - 1)
        )
        if not older:
            break
        before = len(all_msgs)
        _ingest(older)
        if len(all_msgs) == before:
            break
        seqs = [_msg_seq_of(m) for m in older if _msg_seq_of(m) is not None]
        if not seqs:
            break
        new_oldest = min(seqs)
        if new_oldest >= oldest_seq:
            break
        oldest_seq = new_oldest
        await asyncio.sleep(0.15)

    # 按时间排序输出
    items = list(all_msgs.values())
    items.sort(key=_sort_key)
    if len(items) > max_messages:
        items = items[-max_messages:]
    logger.info(f"[群聊审核] 历史拉取完成 group={group_id} count={len(items)} rounds={rounds}")
    return items


def collect_ordered_nodes(
    *,
    hist: list[dict],
    buffered: list[BufferedMessage],
    event: AstrMessageEvent,
    self_id: str,
) -> list[dict[str, Any]]:
    """合并历史与缓冲为有序自定义节点（不去截断）。"""
    by_id: dict[str, dict[str, Any]] = {}
    order: list[str] = []

    def _add(mid: str, node: dict[str, Any]) -> None:
        if not mid:
            mid = f"anon-{len(order)}"
        if mid in by_id:
            return
        by_id[mid] = node
        order.append(mid)

    for m in hist:
        _add(_msg_id_of(m), _history_to_custom_node(m, self_id))
    for b in buffered:
        _add(b.message_id, _buffer_to_custom_node(b, self_id))

    current_id = str(event.message_obj.message_id or "")
    if current_id and current_id not in by_id:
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
        )
    return [by_id[i] for i in order]


def _chunk_nodes(
    body: list[dict[str, Any]],
    *,
    self_id: str,
    group_id: str,
    reason: str,
    sender_name: str,
    sender_id: str,
    preview: str,
    title: str,
) -> list[list[dict[str, Any]]]:
    """把正文节点拆成多条合并转发。"""
    if not body:
        body = []
    total = len(body)
    chunks: list[list[dict[str, Any]]] = []
    if total == 0:
        header = (
            f"【群规违规·{title}】\n"
            f"来源群: {group_id}\n"
            f"触发用户: {sender_name}（{sender_id}）\n"
            f"判定原因: {reason}\n"
            f"触发原文: {preview[:500]}\n"
            "（暂无可用上下文节点）"
        )
        return [[_header_node(self_id, header)]]

    n_parts = (total + _CHUNK_BODY - 1) // _CHUNK_BODY
    for i in range(n_parts):
        part = body[i * _CHUNK_BODY : (i + 1) * _CHUNK_BODY]
        header = (
            f"【群规违规·{title}】第 {i+1}/{n_parts} 段\n"
            f"来源群: {group_id}\n"
            f"触发用户: {sender_name}（{sender_id}）\n"
            f"判定原因: {reason}\n"
            f"本段 {len(part)} 条 / 合计 {total} 条（从开始到结束全量，原群未撤回）\n"
            f"触发原文: {preview[:400]}"
        )
        footer = (
            f"【第 {i+1}/{n_parts} 段结束】"
            + ("请继续查看下一段。" if i + 1 < n_parts else "全文结束，请结合全部段落处理，禁止断章取义。")
        )
        chunks.append(
            [_header_node(self_id, header), *part, _header_node(self_id, footer)]
        )
    return chunks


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


async def _send_all_chunks(
    event: AstrMessageEvent, admin_gid: int, chunks: list[list[dict[str, Any]]]
) -> int:
    sent = 0
    for i, nodes in enumerate(chunks):
        if await _send_nodes(event, admin_gid, nodes):
            sent += 1
            logger.info(
                f"[群聊审核] 管理群转发分段 {i+1}/{len(chunks)} nodes={len(nodes)}"
            )
        await asyncio.sleep(0.8)
    return sent


async def forward_violation_context(
    event: AstrMessageEvent,
    *,
    buffer: GroupMessageBuffer,
    admin_group_id: str,
    group_id: str,
    reason: str,
    context_count: int = 0,
    also_schedule_aftermath: bool = True,
    aftermath_delay_sec: int = 60,
) -> bool:
    """
    context_count<=0：不截断，尽量全量（历史分页+缓冲），再分片转发。
    """
    admin_gid_s = str(admin_group_id or "").strip()
    if not admin_gid_s.isdigit():
        logger.warning("[群聊审核] 未配置有效的 forward_admin_group")
        return False
    admin_gid = int(admin_gid_s)

    self_id = str(getattr(event.message_obj, "self_id", "") or "10000")
    max_messages = 5000 if int(context_count or 0) <= 0 else max(20, int(context_count))

    hist = await fetch_all_history(event, group_id, max_messages=max_messages)
    # 缓冲全量（不截断）
    buffered = buffer.snapshot(group_id, around_id=None, limit=0)

    body = collect_ordered_nodes(
        hist=hist, buffered=buffered, event=event, self_id=self_id
    )
    # 若配置了正数上限才截断；0/负数=全量
    if int(context_count or 0) > 0 and len(body) > int(context_count):
        current_id = str(event.message_obj.message_id or "")
        # 仍尽量覆盖到当前消息：取末尾窗口
        body = body[-int(context_count) :]

    sender_name = event.get_sender_name() or ""
    sender_id = str(event.get_sender_id() or "")
    preview = (event.message_str or "").strip()
    chunks = _chunk_nodes(
        body,
        self_id=self_id,
        group_id=group_id,
        reason=reason,
        sender_name=sender_name,
        sender_id=sender_id,
        preview=preview,
        title="全量上下文",
    )
    sent = await _send_all_chunks(event, admin_gid, chunks)
    ok = sent > 0
    if ok:
        logger.info(
            f"[群聊审核] 全量上下文已转发管理群 {admin_gid} "
            f"body={len(body)} chunks={sent}/{len(chunks)} source={group_id}"
        )
    else:
        try:
            await call_action(
                event,
                "send_group_msg",
                group_id=admin_gid,
                message=(
                    f"【群规违规】来源群 {group_id}\n原因: {reason}\n"
                    f"用户: {sender_name}({sender_id})\n"
                    f"原文: {preview[:800]}\n"
                    "（合并转发失败，请到原群查看完整记录）"
                ),
            )
        except Exception as e:
            logger.error(f"[群聊审核] 管理群纯文本通知失败: {e}")

    if also_schedule_aftermath and aftermath_delay_sec > 0:
        current_id = str(event.message_obj.message_id or "")
        seen_after: set[str] = set()

        async def _aftermath() -> None:
            # 多轮等待，尽量收到「结束」后的讨论
            delays = [
                max(5, int(aftermath_delay_sec)),
                max(5, int(aftermath_delay_sec)),
                max(5, int(aftermath_delay_sec) // 2 or 30),
            ]
            for round_i, delay in enumerate(delays, 1):
                try:
                    await asyncio.sleep(delay)
                    snap = buffer.snapshot(group_id, around_id=None, limit=0)
                    if current_id:
                        idx = next(
                            (i for i, x in enumerate(snap) if x.message_id == current_id),
                            None,
                        )
                        after = snap[idx + 1 :] if idx is not None else []
                    else:
                        after = snap[-50:]
                    new_items = [b for b in after if b.message_id not in seen_after]
                    if not new_items:
                        logger.info(f"[群聊审核] 后果第{round_i}轮无新增，结束补发")
                        break
                    for b in new_items:
                        seen_after.add(b.message_id)
                    body2 = [_buffer_to_custom_node(b, self_id) for b in new_items]
                    chunks2 = _chunk_nodes(
                        body2,
                        self_id=self_id,
                        group_id=group_id,
                        reason=reason,
                        sender_name=sender_name,
                        sender_id=sender_id,
                        preview=preview,
                        title=f"后果补发·第{round_i}轮",
                    )
                    n = await _send_all_chunks(event, admin_gid, chunks2)
                    logger.info(
                        f"[群聊审核] 后果第{round_i}轮转发 {n} 段 after_new={len(new_items)}"
                    )
                except Exception as e:
                    logger.error(f"[群聊审核] 后果第{round_i}轮失败: {e}")

        try:
            asyncio.create_task(_aftermath())
        except Exception as e:
            logger.warning(f"[群聊审核] 无法调度后果补发: {e}")

    return ok
