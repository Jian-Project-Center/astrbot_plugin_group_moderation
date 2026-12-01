# -*- coding: utf-8 -*-
"""模型判定：AstrBot Provider + 自定义 OpenAI 兼容 API。"""

from __future__ import annotations

import json
import re
from typing import Any

import httpx
from astrbot.api import logger
from astrbot.api.star import Context

from .rules_import import load_group_rules_text
from .types import ActionName, JudgeResult

_JSON_RE = re.compile(r"\{[\s\S]*\}")

_DEFAULT_SYSTEM = (
    "你是群聊内容审核助手。根据群规与用户消息判断是否违规。"
    "只输出 JSON，不要其它文字："
    '{"violate": true/false, "reason": "简短原因", "action": "warn|delete|mute|kick"}。'
    "判定原则："
    "1) 仅当消息明显属于广告引流、博彩、诈骗、色情、违禁交易、辱骂人身攻击、盼震/伪地震预报、暴恐等违规时 violate=true；"
    "2) 正常聊天、吐槽、讨论本群人少想邀请朋友进群、日常拉人闲聊，只要不是群发广告/刷屏引流，violate=false；"
    "3) 敏感词字面命中但语境正常时，优先判定为不违规；"
    "4) 不确定时 violate=false。"
)


def _parse_model_json(text: str) -> dict[str, Any]:
    text = (text or "").strip()
    if not text:
        return {}
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = _JSON_RE.search(text)
        if not m:
            return {}
        try:
            return json.loads(m.group(0))
        except json.JSONDecodeError:
            return {}


def _normalize_action(raw: Any, default: ActionName = "delete") -> ActionName:
    s = str(raw or default).strip().lower()
    if s in ("warn", "delete", "mute", "kick", "pass"):
        return s  # type: ignore[return-value]
    return default


class ModelJudge:
    def __init__(self, context: Context, config: dict) -> None:
        self.context = context
        self.config = config or {}

    def _model_cfg(self) -> dict:
        return self.config.get("model", {}) or {}

    async def judge(
        self,
        group_id: str,
        text: str,
        *,
        umo: str | None = None,
        default_action: ActionName = "delete",
        local_hint: str | None = None,
    ) -> JudgeResult:
        cfg = self._model_cfg()
        rules = load_group_rules_text(group_id)
        system_prompt = str(cfg.get("system_prompt") or _DEFAULT_SYSTEM)
        hint = f"\n【本地敏感词提示】{local_hint}\n" if local_hint else "\n"
        user_prompt = (
            f"【群号】{group_id}\n"
            f"【群规】\n{rules or '(未配置群规)'}\n"
            f"{hint}"
            f"【待审消息】\n{text}\n"
        )

        backend = str(cfg.get("backend", "astrbot") or "astrbot").lower()
        try:
            if backend == "custom":
                raw = await self._call_custom(system_prompt, user_prompt)
            else:
                raw = await self._call_astrbot(system_prompt, user_prompt, umo=umo)
        except Exception as e:
            logger.error(f"[群聊审核] 模型判定失败: {e}")
            return JudgeResult(
                violate=False,
                reason=f"模型调用失败: {e}",
                source="model",
            )

        data = _parse_model_json(raw)
        if not data:
            logger.warning(f"[群聊审核] 模型返回无法解析: {raw[:300]}")
            return JudgeResult(
                violate=False,
                reason="模型返回无法解析，已放行",
                source="model",
            )
        violate = bool(data.get("violate", False))
        reason = str(data.get("reason") or ("模型判定违规" if violate else "模型判定不违规"))
        action = _normalize_action(data.get("action"), default_action)
        if not violate:
            action = "pass"
        return JudgeResult(
            violate=violate,
            reason=reason,
            action=action,
            source="model",
        )

    async def _resolve_provider_id(self, umo: str | None) -> str:
        cfg = self._model_cfg()
        provider_id = str(cfg.get("provider_id") or "").strip()
        if provider_id:
            return provider_id
        if umo and hasattr(self.context, "get_current_chat_provider_id"):
            try:
                pid = await self.context.get_current_chat_provider_id(umo=umo)
                if pid:
                    return str(pid)
            except Exception as e:
                logger.warning(f"[群聊审核] 获取会话 Provider 失败: {e}")
        if umo and hasattr(self.context, "get_using_provider_async"):
            try:
                prov = await self.context.get_using_provider_async(umo=umo)
                if prov is not None and hasattr(prov, "meta"):
                    return str(prov.meta().id)
            except Exception as e:
                logger.warning(f"[群聊审核] get_using_provider_async 失败: {e}")
        if hasattr(self.context, "get_using_provider"):
            try:
                prov = (
                    self.context.get_using_provider(umo=umo)
                    if umo
                    else self.context.get_using_provider()
                )
                if prov is not None and hasattr(prov, "meta"):
                    return str(prov.meta().id)
            except Exception as e:
                logger.warning(f"[群聊审核] get_using_provider 失败: {e}")
        raise RuntimeError(
            "未找到可用 AstrBot Provider。请在插件配置「模型判定」选择 Provider "
            "（例如 sensenova-6.8），或确保会话已绑定聊天模型。"
        )

    async def _call_astrbot(
        self, system_prompt: str, user_prompt: str, *, umo: str | None
    ) -> str:
        provider_id = await self._resolve_provider_id(umo)
        logger.info(f"[群聊审核] 调用 AstrBot Provider: {provider_id}")

        if hasattr(self.context, "llm_generate"):
            resp = await self.context.llm_generate(
                chat_provider_id=provider_id,
                prompt=user_prompt,
                system_prompt=system_prompt,
            )
            text = getattr(resp, "completion_text", None) or str(resp)
            return text

        prov = None
        if hasattr(self.context, "get_provider_by_id"):
            try:
                prov = self.context.get_provider_by_id(provider_id)
            except TypeError:
                prov = self.context.get_provider_by_id(provider_id=provider_id)
        if prov is None:
            raise RuntimeError(f"Provider 不存在: {provider_id}")
        resp = await prov.text_chat(
            prompt=user_prompt,
            system_prompt=system_prompt,
        )
        return getattr(resp, "completion_text", None) or str(resp)

    async def _call_custom(self, system_prompt: str, user_prompt: str) -> str:
        cfg = self._model_cfg()
        base = str(cfg.get("custom_base_url") or "").strip().rstrip("/")
        key = str(cfg.get("custom_api_key") or "").strip()
        model = str(cfg.get("custom_model") or "gpt-4o-mini").strip()
        timeout = max(5, int(cfg.get("timeout", 30) or 30))
        if not base:
            raise RuntimeError("未配置自定义 API Base URL")
        url = base + "/chat/completions"
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        payload = {
            "model": model,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            r = await client.post(url, headers=headers, json=payload)
            r.raise_for_status()
            data = r.json()
        return (
            data.get("choices", [{}])[0]
            .get("message", {})
            .get("content", "")
        )
