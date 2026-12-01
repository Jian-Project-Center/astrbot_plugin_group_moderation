# -*- coding: utf-8 -*-
"""审核流水线。"""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from astrbot.api.star import Context

from .local_judge import LocalJudge
from .model_judge import ModelJudge
from .onebot_actions import apply_action
from .types import ActionName, JudgeResult


class ModerationPipeline:
    def __init__(self, context: Context, config: dict[str, Any]) -> None:
        self.context = context
        self.config = config
        self.local = LocalJudge(config)
        self.model = ModelJudge(context, config)

    def reload(self) -> None:
        self.local = LocalJudge(self.config)
        self.model = ModelJudge(self.context, self.config)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config
        self.reload()

    def group_allowed(self, group_id: str) -> bool:
        divide = self.config.get("divide_group", {}) or {}
        method = divide.get("block_method", "whitelist")
        control = [
            str(i).strip() for i in divide.get("control_list", []) if str(i).strip()
        ]
        if method == "whitelist":
            return group_id in control
        return group_id not in control

    def is_exempt(self, event: AstrMessageEvent) -> bool:
        exempt = self.config.get("exempt", {}) or {}
        uid = str(event.get_sender_id())
        extra = {str(x).strip() for x in exempt.get("user_ids", []) if str(x).strip()}
        if uid in extra:
            return True
        if exempt.get("astrbot_admins", True):
            try:
                if event.is_admin():
                    return True
            except Exception:
                pass
        return False

    async def handle(self, event: AstrMessageEvent) -> JudgeResult | None:
        if not self.config.get("enabled", True):
            return None
        group_id = str(event.message_obj.group_id or "")
        if not group_id:
            return None
        if not self.group_allowed(group_id):
            return None
        if self.is_exempt(event):
            return None

        text = (event.message_str or "").strip()
        if not text:
            return None

        mode = str(self.config.get("mode", "local") or "local").lower()
        actions = self.config.get("actions", {}) or {}
        default_action: ActionName = actions.get("on_violate", "delete")  # type: ignore[assignment]
        if default_action not in ("warn", "delete", "mute", "kick"):
            default_action = "delete"

        result = JudgeResult(source="skip")
        if mode == "local":
            result = self.local.judge(group_id, text)
        elif mode == "model":
            result = await self.model.judge(
                group_id,
                text,
                umo=event.unified_msg_origin,
                default_action=default_action,
            )
        else:
            # hybrid：本地命中直接违规；未命中再走模型
            local = self.local.judge(group_id, text)
            if local.violate:
                result = local
                result.source = "hybrid"
            else:
                result = await self.model.judge(
                    group_id,
                    text,
                    umo=event.unified_msg_origin,
                    default_action=default_action,
                )
                result.source = "hybrid"

        if result.violate:
            result.escalate(default_action)
            notice = self.config.get("notice", {}) or {}
            notify_gid = ""
            if notice.get("enabled"):
                notify_gid = str(notice.get("notify_group_id") or "").strip()
            await apply_action(
                event,
                result,
                mute_duration=int(actions.get("mute_duration", 600) or 600),
                warn_text=str(actions.get("warn_text") or ""),
                notify_group_id=notify_gid,
            )
            if actions.get("stop_event", True):
                event.stop_event()
            logger.info(
                f"[群聊审核] 违规 group={group_id} user={event.get_sender_id()} "
                f"action={result.action} reason={result.reason}"
            )
        return result
