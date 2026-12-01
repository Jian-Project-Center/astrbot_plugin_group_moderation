# -*- coding: utf-8 -*-
"""群消息环形缓存：供违规时合并转发完整上下文。"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from dataclasses import dataclass, field
from typing import Any

from astrbot.api.event import AstrMessageEvent


@dataclass
class BufferedMessage:
    message_id: str
    group_id: str
    user_id: str
    nickname: str
    time_ts: int
    text: str
    # OneBot 数组格式内容（尽量完整保留图文等）
    content: list[Any] = field(default_factory=list)


class GroupMessageBuffer:
    def __init__(self, maxlen: int = 2000) -> None:
        self.maxlen = max(100, int(maxlen))
        self._buf: dict[str, deque[BufferedMessage]] = defaultdict(
            lambda: deque(maxlen=self.maxlen)
        )

    def set_maxlen(self, maxlen: int) -> None:
        self.maxlen = max(20, int(maxlen))
        # 重建 deque 以应用新长度
        for gid, dq in list(self._buf.items()):
            self._buf[gid] = deque(dq, maxlen=self.maxlen)

    def add_event(self, event: AstrMessageEvent) -> BufferedMessage | None:
        group_id = str(event.message_obj.group_id or "")
        if not group_id:
            return None
        mid = str(event.message_obj.message_id or "").strip()
        if not mid:
            return None
        content = _event_to_ob11_content(event)
        text = (event.message_str or "").strip()
        item = BufferedMessage(
            message_id=mid,
            group_id=group_id,
            user_id=str(event.get_sender_id() or ""),
            nickname=str(event.get_sender_name() or ""),
            time_ts=int(getattr(event.message_obj, "timestamp", 0) or time.time()),
            text=text,
            content=content,
        )
        dq = self._buf[group_id]
        # 去重：同 message_id 不重复入队
        if any(x.message_id == mid for x in dq):
            return item
        dq.append(item)
        return item

    def snapshot(
        self, group_id: str, *, around_id: str | None = None, limit: int = 0
    ) -> list[BufferedMessage]:
        dq = list(self._buf.get(str(group_id), ()))
        if not dq:
            return []
        # limit<=0：返回该群缓冲内全部消息（从开始到当前）
        if int(limit) <= 0:
            return dq
        limit = max(5, min(int(limit), self.maxlen))
        if around_id:
            idx = next((i for i, x in enumerate(dq) if x.message_id == str(around_id)), None)
            if idx is not None:
                before = max(0, limit - 3)
                start = max(0, idx - before)
                end = min(len(dq), idx + 4)
                return dq[start:end]
        return dq[-limit:]


def _event_to_ob11_content(event: AstrMessageEvent) -> list[Any]:
    """尽量把消息段转成 OneBot 数组；失败则退回纯文本。"""
    segs: list[Any] = []
    try:
        for seg in event.message_obj.message or []:
            name = seg.__class__.__name__
            if name == "Plain" or hasattr(seg, "text") and name in {"Plain", "Text"}:
                text = str(getattr(seg, "text", "") or "")
                if text:
                    segs.append({"type": "text", "data": {"text": text}})
            elif name == "At":
                qq = str(getattr(seg, "qq", "") or "")
                if qq:
                    segs.append({"type": "at", "data": {"qq": qq}})
            elif name == "Image":
                # 尽量带上可访问字段
                data: dict[str, Any] = {}
                for k in ("file", "url", "path", "file_id"):
                    v = getattr(seg, k, None)
                    if v:
                        data[k] = str(v)
                if data:
                    segs.append({"type": "image", "data": data})
            elif name == "Face":
                fid = getattr(seg, "id", None)
                if fid is not None:
                    segs.append({"type": "face", "data": {"id": str(fid)}})
            elif name == "Record":
                data = {}
                for k in ("file", "url"):
                    v = getattr(seg, k, None)
                    if v:
                        data[k] = str(v)
                if data:
                    segs.append({"type": "record", "data": data})
            elif name == "Video":
                data = {}
                for k in ("file", "url"):
                    v = getattr(seg, k, None)
                    if v:
                        data[k] = str(v)
                if data:
                    segs.append({"type": "video", "data": data})
            elif name == "Reply":
                rid = getattr(seg, "id", None) or getattr(seg, "message_id", None)
                if rid is not None:
                    segs.append({"type": "reply", "data": {"id": str(rid)}})
    except Exception:
        segs = []
    if not segs:
        text = (event.message_str or "").strip()
        if text:
            segs = [{"type": "text", "data": {"text": text}}]
    return segs


# 进程内单例
DEFAULT_BUFFER = GroupMessageBuffer(maxlen=120)
