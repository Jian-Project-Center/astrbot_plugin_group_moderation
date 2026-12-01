# -*- coding: utf-8 -*-
"""审核流水线。"""

from __future__ import annotations

from typing import Any

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent
from astrbot.api.star import Context

from .local_judge import LocalJudge
from .member_role import is_qq_group_admin
from .model_judge import ModelJudge
from .forward_context import forward_violation_context
from .message_buffer import DEFAULT_BUFFER, GroupMessageBuffer
from .notice import send_violation_notices
from .onebot_actions import apply_action
from .session_ids import list_matches_group
from .types import ActionName, JudgeResult
from .violation_store import ViolationStore

_ACTION_RANK = {"pass": 0, "warn": 1, "delete": 2, "mute": 3, "kick": 4}

_SKIP_CMDS = (
    "审核",
    "群聊审核",
)


def _heavier(a: ActionName, b: ActionName) -> ActionName:
    return a if _ACTION_RANK.get(a, 0) >= _ACTION_RANK.get(b, 0) else b


class ModerationPipeline:
    def __init__(self, context: Context, config: dict[str, Any]) -> None:
        self.context = context
        self.config = config
        self.local = LocalJudge(config)
        self.model = ModelJudge(context, config)
        self.violations = ViolationStore()
        self.msg_buffer: GroupMessageBuffer = DEFAULT_BUFFER

    def reload(self) -> None:
        self.local = LocalJudge(self.config)
        self.model = ModelJudge(self.context, self.config)

    def update_config(self, config: dict[str, Any]) -> None:
        self.config = config

    def sync_config(self, config: dict[str, Any]) -> None:
        self.config = config
        self.local.config = config
        self.model.config = config

    def group_allowed(self, group_id: str, umo: str = "") -> bool:
        divide = self.config.get("divide_group", {}) or {}
        method = divide.get("block_method", "whitelist")
        control = [
            str(i).strip() for i in divide.get("control_list", []) if str(i).strip()
        ]
        hit = list_matches_group(control, group_id=group_id, umo=umo)
        if method == "whitelist":
            return hit
        return not hit

    async def is_exempt(self, event: AstrMessageEvent) -> bool:
        exempt = self.config.get("exempt", {}) or {}
        uid = str(event.get_sender_id())

        if exempt.get("bot_self", True):
            self_id = str(getattr(event.message_obj, "self_id", "") or "")
            if self_id and uid == self_id:
                return True

        extra = {str(x).strip() for x in exempt.get("user_ids", []) if str(x).strip()}
        if uid in extra:
            return True

        if exempt.get("astrbot_admins", True):
            try:
                if event.is_admin():
                    return True
            except Exception:
                pass

        if exempt.get("qq_group_admins", True):
            try:
                if await is_qq_group_admin(event):
                    return True
            except Exception:
                pass
        return False

    def _apply_escalation(
        self, group_id: str, user_id: str, action: ActionName
    ) -> tuple[ActionName, int]:
        actions = self.config.get("actions", {}) or {}
        esc = actions.get("escalation", {}) or {}
        if not esc.get("enabled", True):
            return action, 0
        window = int(esc.get("window_seconds", 3600) or 3600)
        count = self.violations.add(group_id, user_id, window_seconds=window)
        mute_th = int(esc.get("mute_threshold", 3) or 0)
        kick_th = int(esc.get("kick_threshold", 5) or 0)
        upgraded = action
        if mute_th > 0 and count >= mute_th:
            upgraded = _heavier(upgraded, "mute")
        if kick_th > 0 and count >= kick_th:
            upgraded = _heavier(upgraded, "kick")
        return upgraded, count

    async def handle(self, event: AstrMessageEvent) -> JudgeResult | None:
        if not self.config.get("enabled", True):
            return None
        group_id = str(event.message_obj.group_id or "")
        if not group_id:
            return None
        umo = str(getattr(event, "unified_msg_origin", "") or "")
        if not self.group_allowed(group_id, umo=umo):
            return None

        # 先入缓冲（含管理/空文本/图片），保证合并转发有完整前因后果
        notice_cfg_early = self.config.get("notice", {}) or {}
        buf_len = int(notice_cfg_early.get("forward_buffer_size", 120) or 120)
        if getattr(self.msg_buffer, "maxlen", 0) != max(20, buf_len):
            self.msg_buffer.set_maxlen(buf_len)
        self.msg_buffer.add_event(event)

        if await self.is_exempt(event):
            return None

        text = (event.message_str or "").strip()
        if not text:
            return None

        low = text.lstrip("/！!").lower()
        if low.startswith(_SKIP_CMDS):
            return None

        mode = str(self.config.get("mode", "local") or "local").lower()
        actions = self.config.get("actions", {}) or {}
        default_action: ActionName = actions.get("on_violate", "warn")  # type: ignore[assignment]
        if default_action not in ("warn", "delete", "mute", "kick"):
            default_action = "warn"
        # 敏感词命中强制只提示（警告），不撤回/禁言
        words_action: ActionName = actions.get("sensitive_words_action", "warn")  # type: ignore[assignment]
        if words_action not in ("warn", "delete", "mute", "kick"):
            words_action = "warn"

        model_cfg = self.config.get("model", {}) or {}
        hybrid_on_miss = bool(model_cfg.get("hybrid_on_miss", False))

        result = JudgeResult(source="skip")
        from_sensitive_words = False

        if mode == "local":
            result = self.local.judge(group_id, text)
            from_sensitive_words = bool(result.violate)
        elif mode == "model":
            result = await self.model.judge(
                group_id,
                text,
                umo=umo,
                default_action=default_action,
            )
        else:
            # hybrid：默认「本地命中 → 模型复核」，减少「拉人进群」一类误杀
            local = self.local.judge(group_id, text)
            hybrid_confirm_hit = bool(model_cfg.get("hybrid_confirm_hit", True))
            if local.violate and hybrid_confirm_hit:
                from_sensitive_words = True
                logger.info(
                    f"[群聊审核] 本地命中，交模型复核 group={group_id} "
                    f"hint={local.reason} text={text[:80]}"
                )
                confirmed = await self.model.judge(
                    group_id,
                    text,
                    umo=umo,
                    default_action=words_action,
                    local_hint=local.reason,
                )
                if "模型调用失败" in (confirmed.reason or "") or "无法解析" in (
                    confirmed.reason or ""
                ):
                    fail_closed = bool(model_cfg.get("hybrid_fail_closed", False))
                    if fail_closed:
                        result = local
                        result.source = "hybrid"
                        result.reason = (
                            f"{local.reason}（模型复核失败，沿用本地）"
                        )
                    else:
                        result = confirmed
                        result.violate = False
                        result.action = "pass"
                        result.source = "hybrid"
                        result.reason = (
                            f"模型复核失败已放行（本地曾提示：{local.reason}；"
                            f"{confirmed.reason}）"
                        )
                        logger.warning(
                            f"[群聊审核] 模型复核失败放行 group={group_id} "
                            f"local={local.reason} err={confirmed.reason}"
                        )
                elif confirmed.violate:
                    result = confirmed
                    result.source = "hybrid"
                    result.reason = (
                        f"{confirmed.reason}（本地提示：{local.reason}）"
                    )
                else:
                    result = confirmed
                    result.source = "hybrid"
                    result.reason = (
                        confirmed.reason
                        or f"模型复核不违规（本地曾提示：{local.reason}）"
                    )
                    logger.info(
                        f"[群聊审核] 模型复核放行 group={group_id} "
                        f"local={local.reason} text={text[:80]}"
                    )
            elif local.violate:
                result = local
                result.source = "hybrid"
                from_sensitive_words = True
            elif hybrid_on_miss:
                result = await self.model.judge(
                    group_id,
                    text,
                    umo=umo,
                    default_action=default_action,
                )
                result.source = "hybrid"
            else:
                result = local
                result.source = "hybrid"

        if result.violate:
            uid = str(event.get_sender_id())
            count = 0
            # 默认保留聊天记录：强制 warn，不撤回/不禁言；敏感词路径也只提示
            preserve = bool(actions.get("preserve_message", True))
            if from_sensitive_words:
                result.action = words_action
            else:
                result.escalate(default_action)
            if preserve:
                result.action = "warn"
            else:
                new_action, count = self._apply_escalation(
                    group_id, uid, result.action
                )
                if new_action != result.action:
                    result.reason = (
                        result.reason + f"（窗口内第{count}次，升级为{new_action}）"
                    ).strip()
                    result.action = new_action
                elif count:
                    result.reason = (result.reason + f"（窗口内第{count}次）").strip()

            # 保留原消息；默认不在业务群刷提示（只转发管理群）
            tip_source = bool(actions.get("tip_in_source_group", False))
            warn_text = str(actions.get("warn_text") or "") if tip_source else ""
            await apply_action(
                event,
                result,
                mute_duration=int(actions.get("mute_duration", 60) or 60),
                warn_text=warn_text,
            )
            notice = self.config.get("notice", {}) or {}
            if not notice.get("enabled"):
                notice = dict(notice)
                notice["enabled"] = True
            # 完整上下文合并转发到管理员群（保留原群记录，不断章取义）
            admin_gid = str(notice.get("forward_admin_group") or "").strip()
            if admin_gid:
                await forward_violation_context(
                    event,
                    buffer=self.msg_buffer,
                    admin_group_id=admin_gid,
                    group_id=group_id,
                    reason=result.reason,
                    context_count=int(
                        notice.get("forward_context_count", 60) or 60
                    ),
                    also_schedule_aftermath=bool(
                        notice.get("forward_aftermath", True)
                    ),
                    aftermath_delay_sec=int(
                        notice.get("forward_aftermath_delay", 45) or 45
                    ),
                )
            elif notice.get("notify_group_admins") or notice.get("notify_sessions"):
                summary = (
                    f"【群规违规提醒】请管理关注\n"
                    f"群 {group_id} 用户 {uid}（{event.get_sender_name() or ''}）\n"
                    f"原因: {result.reason}\n"
                    f"原文已保留：{(event.message_str or '')[:200]}"
                )
                await send_violation_notices(self.context, event, notice, summary)
            if actions.get("stop_event", False):
                event.stop_event()
            logger.info(
                f"[群聊审核] 违规 group={group_id} user={uid} "
                f"action={result.action} count={count} reason={result.reason}"
            )
        return result
